import hashlib
import difflib
import uuid
from pathlib import PurePosixPath

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone

from apps.accounts.permissions import is_platform_super_admin
from apps.accounts.permissions import has_organization_permission
from apps.organizations.models import Organization, OrganizationMember
from apps.projects.models import Project
from apps.problems.models import Problem
from apps.audit.models import AuditLog

from .models import (
    Comment,
    ExecutionJob,
    PlatformReport,
    Review,
    Solution,
    SolutionAccessGrant,
    SolutionArtifact,
    SolutionVersion,
    SolutionFile,
    SolutionReview,
    Notification,
    TestRun,
    TestSuite,
)
from .access import can_edit_solution, can_review_solution, can_view_solution
from .access import can_manage_solution_access
from .editor_services import parse_workspace_files, workspace_files_from_version
from apps.teams.models import Team
from services.execution.services import (
    ExternalWorkerExecutionService,
    InternalSandboxExecutionService,
)
from services.security.code_review import (
    SourceArchiveError,
    scan_source_archive,
    scan_source_text,
    validate_source_path,
)


def accessible_org_ids(user):
    if is_platform_super_admin(user):
        return Organization.objects.values_list("id", flat=True)
    return Organization.objects.filter(
        memberships__user=user,
        memberships__is_active=True,
        is_active=True,
    ).values_list("id", flat=True)


def _uuid_value(value):
    try:
        return uuid.UUID(str(value))
    except (TypeError, ValueError, AttributeError):
        return None


def _proposal_diff(base_version, proposal, max_chars=200000):
    base_files = {
        item["path"]: item["content"]
        for item in workspace_files_from_version(base_version)
    }
    proposal_files = {
        item["path"]: item["content"]
        for item in workspace_files_from_version(proposal)
    }
    if not base_files and base_version and base_version.content:
        base_files["solution-notes.txt"] = base_version.content
    if not proposal_files and proposal.content:
        proposal_files["solution-notes.txt"] = proposal.content
    output = []
    length = 0
    for path in sorted(set(base_files) | set(proposal_files)):
        before = base_files.get(path, "")
        after = proposal_files.get(path, "")
        if before == after:
            continue
        lines = list(difflib.unified_diff(
            before.splitlines(),
            after.splitlines(),
            fromfile=f"a/{path}" if path in base_files else "/dev/null",
            tofile=f"b/{path}" if path in proposal_files else "/dev/null",
            lineterm="",
        ))
        section = "\n".join(lines)
        remaining = max_chars - length
        if len(section) > remaining:
            output.append(section[:remaining])
            output.append("\n... Diff output truncated at the display limit.")
            break
        output.append(section)
        length += len(section)
    return "\n".join(output) if output else "No file differences were found."


@login_required
def solution_list(request):
    solutions = Solution.objects.filter(
        organization_id__in=accessible_org_ids(request.user)
    ).select_related("project", "problem")
    return render(request, "workspace/solutions.html", {"solutions": solutions})


@login_required
def solution_create(request):
    org_ids = accessible_org_ids(request.user)
    projects = Project.objects.filter(organization_id__in=org_ids)
    problems = Problem.objects.filter(organization_id__in=org_ids)
    report = None
    archive_name = ""
    submitted = {
        "title": request.POST.get("title", "").strip(),
        "description": request.POST.get("description", "").strip(),
        "project": request.POST.get("project", ""),
        "problem": request.POST.get("problem", ""),
        "code_name": request.POST.get("code_name", "index.html").strip(),
    }
    if request.method == "POST":
        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip()
        code_name = request.POST.get("code_name", "index.html").strip()
        if request.POST.get("action") == "check_code":
            if not code_name:
                code_name = "index.html"
            if not description:
                messages.error(request, "Paste code before checking it.")
            elif not title:
                messages.error(request, "Add a title before checking the code.")
            else:
                try:
                    report = scan_source_text(code_name, description)
                    archive_name = code_name
                except SourceArchiveError as error:
                    messages.error(request, str(error))
        else:
            project_id = request.POST.get("project", "").strip()
            problem_id = request.POST.get("problem", "").strip()
            project = projects.filter(id=project_id).first() if project_id else None
            problem = problems.filter(id=problem_id).first() if problem_id else None
            if (
            not project
            or not problem
            or problem.project_id != project.id
            or not title
            ):
                messages.error(request, "Select a valid project/problem pair and title.")
            else:
                if not has_organization_permission(
                    request.user,
                    project.organization,
                    "solution.submit",
                ):
                    raise PermissionDenied
                solution = Solution.objects.create(
                    organization=project.organization,
                    project=project,
                    problem=problem,
                    title=title,
                    description=description,
                    created_by=request.user,
                )
                AuditLog.objects.create(
                    user=request.user,
                    organization=solution.organization,
                    action="solution.created",
                    object_type="Solution",
                    object_id=str(solution.id),
                    metadata={"project_id": str(project.id), "problem_id": str(problem.id)},
                )
                messages.success(request, "Solution draft created.")
                return redirect("solution_detail", solution_id=solution.id)
    return render(
        request,
        "workspace/solution_create.html",
        {
            "projects": projects,
            "problems": problems,
            "report": report,
            "archive_name": archive_name,
            "submitted": submitted,
        },
    )


@login_required
def solution_detail(request, solution_id):
    solution = get_object_or_404(
        Solution,
        id=solution_id,
        organization_id__in=accessible_org_ids(request.user),
    )
    if not can_view_solution(request.user, solution):
        raise PermissionDenied
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "add_version":
            if not can_edit_solution(request.user, solution):
                raise PermissionDenied
            with transaction.atomic():
                locked_solution = Solution.objects.select_for_update().get(pk=solution.pk)
                latest = locked_solution.versions.filter(
                    proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
                ).order_by("-version_number").first()
                latest_number = locked_solution.versions.order_by(
                    "-version_number",
                ).values_list("version_number", flat=True).first()
                is_owner = locked_solution.created_by_id == request.user.pk
                version = SolutionVersion.objects.create(
                    solution=locked_solution,
                    version_number=(latest_number or 0) + 1,
                    base_version=latest,
                    summary=request.POST.get("summary", "").strip() or "Unspecified change",
                    content=request.POST.get("content", ""),
                    proposal_status=(
                        SolutionVersion.ProposalStatus.ACCEPTED
                        if is_owner
                        else SolutionVersion.ProposalStatus.PROPOSED
                    ),
                    created_by=request.user,
                )
                for source_file in workspace_files_from_version(latest):
                    source_content = source_file["content"]
                    SolutionFile.objects.create(
                        organization=locked_solution.organization,
                        solution=locked_solution,
                        version=version,
                        path=source_file["path"],
                        content=source_content,
                        language=source_file["language"],
                        sha256=hashlib.sha256(
                            source_content.encode("utf-8")
                        ).hexdigest(),
                        created_by=request.user,
                    )
            if is_owner:
                solution.status = Solution.Status.DRAFT
                solution.save(update_fields=["status", "updated_at"])
                messages.success(request, f"Created solution version {version.version_number}.")
            else:
                messages.success(
                    request,
                    f"Created proposed version {version.version_number} for owner review.",
                )
            AuditLog.objects.create(
                user=request.user,
                organization=solution.organization,
                action=(
                    "solution.version.created"
                    if is_owner
                    else "solution.version.proposed"
                ),
                object_type="SolutionVersion",
                object_id=str(version.id),
                metadata={
                    "solution_id": str(solution.id),
                    "version_number": version.version_number,
                    "base_version_id": str(latest.id) if latest else "",
                },
            )
        elif action in ("accept_proposal", "reject_proposal"):
            if (
                solution.created_by_id != request.user.pk
                and not can_review_solution(request.user, solution)
            ):
                raise PermissionDenied
            with transaction.atomic():
                locked_solution = Solution.objects.select_for_update().get(pk=solution.pk)
                proposal = get_object_or_404(
                    locked_solution.versions.select_for_update(),
                    id=_uuid_value(request.POST.get("version")),
                    proposal_status=SolutionVersion.ProposalStatus.PROPOSED,
                )
                current_version = locked_solution.versions.filter(
                    proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
                ).order_by("-version_number").first()
                current_version_id = current_version.id if current_version else None
                accepted = action == "accept_proposal"
                if proposal.base_version_id != current_version_id:
                    accepted = None
                else:
                    proposal.proposal_status = (
                        SolutionVersion.ProposalStatus.ACCEPTED
                        if accepted
                        else SolutionVersion.ProposalStatus.REJECTED
                    )
                    proposal.save(update_fields=["proposal_status"])
                    if accepted:
                        locked_solution.status = Solution.Status.DRAFT
                        locked_solution.save(update_fields=["status", "updated_at"])
            if accepted is None:
                messages.error(
                    request,
                    "This proposal is based on an older version. Review the current code and create a fresh proposal.",
                )
            else:
                AuditLog.objects.create(
                    user=request.user,
                    organization=solution.organization,
                    action=(
                        "solution.version.accepted"
                        if accepted
                        else "solution.version.rejected"
                    ),
                    object_type="SolutionVersion",
                    object_id=str(proposal.id),
                    metadata={
                        "solution_id": str(solution.id),
                        "version_number": proposal.version_number,
                        "base_version_id": str(proposal.base_version_id or ""),
                    },
                )
                messages.success(
                    request,
                    f"Proposed version {proposal.version_number} "
                    f"{'accepted' if accepted else 'rejected'}.",
                )
        elif action == "submit_review":
            if solution.created_by_id != request.user.pk:
                raise PermissionDenied
            if not solution.description.strip():
                messages.error(request, "Add a solution description before submitting for review.")
                return redirect("solution_detail", solution_id=solution.id)
            current_version = solution.versions.filter(
                proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
            ).order_by("-version_number").first()
            if current_version is None:
                messages.error(request, "Save an accepted solution version before submitting it.")
            elif (
                not current_version.solution_files.exists()
                and not current_version.artifacts.exists()
                and not current_version.content.strip()
            ):
                messages.error(request, "Add source code or a solution description before submitting.")
            else:
                solution.status = Solution.Status.PENDING_REVIEW
                solution.save(update_fields=["status", "updated_at"])
                AuditLog.objects.create(
                    user=request.user,
                    organization=solution.organization,
                    action="solution.submitted_for_review",
                    object_type="Solution",
                    object_id=str(solution.id),
                    metadata={"version_id": str(current_version.id)},
                )
                messages.success(request, "Solution submitted for review.")
        elif action == "update_description":
            if solution.created_by_id != request.user.pk:
                raise PermissionDenied
            description = request.POST.get("description", "").strip()
            if len(description) > 20000:
                messages.error(request, "Solution description must be 20,000 characters or fewer.")
            else:
                solution.description = description
                solution.save(update_fields=["description", "updated_at"])
                AuditLog.objects.create(
                    user=request.user,
                    organization=solution.organization,
                    action="solution.description.updated",
                    object_type="Solution",
                    object_id=str(solution.id),
                    metadata={"solution_id": str(solution.id)},
                )
                messages.success(request, "Solution description updated.")
        elif action == "create_job":
            if not has_organization_permission(
                request.user,
                solution.organization,
                "testing.run",
            ):
                raise PermissionDenied
            mode = request.POST.get("mode")
            if mode not in ("internal", "external"):
                raise PermissionDenied
            job = ExecutionJob.objects.create(
                organization=solution.organization,
                solution=solution,
                mode=mode,
                created_by=request.user,
            )
            if mode == "internal":
                InternalSandboxExecutionService().submit(job)
            else:
                ExternalWorkerExecutionService().submit(job)
            messages.info(request, "Execution job recorded; it is never run inside the web process.")
        elif action == "advance":
            if solution.created_by_id != request.user.pk:
                raise PermissionDenied
            allowed = {
                Solution.Status.DRAFT: Solution.Status.READY_FOR_TESTING,
                Solution.Status.READY_FOR_TESTING: Solution.Status.TESTING,
                Solution.Status.TEST_PASSED: Solution.Status.REVIEW_REQUIRED,
            }
            next_status = allowed.get(solution.status)
            if next_status:
                solution.status = next_status
                solution.save(update_fields=["status", "updated_at"])
        elif action == "review":
            decision = request.POST.get("decision")
            if not can_review_solution(request.user, solution):
                raise PermissionDenied
            if decision not in Review.Decision.values:
                raise PermissionDenied
            if solution.status not in (
                Solution.Status.SUBMITTED,
                Solution.Status.PENDING_REVIEW,
                Solution.Status.IN_REVIEW,
                Solution.Status.REVIEW_REQUIRED,
            ):
                messages.error(request, "Only submitted solutions can receive a final review.")
                return redirect("solution_detail", solution_id=solution.id)
            reviewed_version = solution.versions.filter(
                id=_uuid_value(request.POST.get("version")),
                proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
            ).first()
            if reviewed_version is None:
                reviewed_version = solution.versions.filter(
                    proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
                ).order_by("-version_number").first()
            if reviewed_version is None:
                messages.error(request, "The solution has no accepted version to review.")
                return redirect("solution_detail", solution_id=solution.id)
            review_comments = request.POST.get("comments", "").strip()
            if len(review_comments) > 10000:
                messages.error(request, "Review summaries must be 10,000 characters or fewer.")
                return redirect("solution_detail", solution_id=solution.id)
            review = Review.objects.create(
                organization=solution.organization,
                solution=solution,
                version=reviewed_version,
                reviewer=request.user,
                decision=decision,
                comments=review_comments,
            )
            solution.status = {
                Review.Decision.APPROVED: Solution.Status.APPROVED,
                Review.Decision.REJECTED: Solution.Status.REJECTED,
                Review.Decision.CHANGES_REQUESTED: Solution.Status.CHANGES_REQUESTED,
            }[decision]
            solution.save(update_fields=["status", "updated_at"])
            AuditLog.objects.create(
                user=request.user,
                organization_id=solution.organization_id,
                action="solution.reviewed",
                object_type="Review",
                object_id=str(review.id),
                metadata={
                    "decision": decision,
                    "solution_id": str(solution.id),
                    "version_id": str(reviewed_version.id) if reviewed_version else "",
                },
            )
            messages.success(request, f"Solution {decision}.")
        elif action == "start_review":
            if not can_review_solution(request.user, solution):
                raise PermissionDenied
            if solution.status not in (
                Solution.Status.SUBMITTED,
                Solution.Status.PENDING_REVIEW,
                Solution.Status.REVIEW_REQUIRED,
            ):
                messages.error(request, "This solution is not waiting for review.")
            else:
                solution.status = Solution.Status.IN_REVIEW
                solution.save(update_fields=["status", "updated_at"])
                AuditLog.objects.create(
                    user=request.user,
                    organization=solution.organization,
                    action="solution.review.started",
                    object_type="Solution",
                    object_id=str(solution.id),
                    metadata={"solution_id": str(solution.id)},
                )
                messages.success(request, "Review started.")
        elif action == "add_comment":
            if not can_review_solution(request.user, solution):
                raise PermissionDenied
            body = request.POST.get("body", "").strip()
            version = solution.versions.filter(
                id=_uuid_value(request.POST.get("version")),
            ).first()
            if not body or len(body) > 10000:
                messages.error(request, "Enter a review comment of up to 10,000 characters.")
                return redirect("solution_detail", solution_id=solution.id)
            if version is None:
                messages.error(request, "Select a valid solution version for this comment.")
                return redirect("solution_detail", solution_id=solution.id)
            file_path = request.POST.get("file_path", "").strip()
            try:
                if file_path:
                    file_path = validate_source_path(file_path)
                line_start = request.POST.get("line_start") or None
                line_end = request.POST.get("line_end") or line_start
                line_start = int(line_start) if line_start else None
                line_end = int(line_end) if line_end else None
                if file_path:
                    source_file = version.solution_files.filter(
                        path=file_path,
                    ).values("content").first()
                    if source_file is None:
                        legacy_file = version.artifacts.filter(
                            path=file_path,
                        ).values("content").first()
                        source_file = legacy_file
                    if source_file is None:
                        raise SourceArchiveError(
                            "The selected file is not part of this solution version."
                        )
                    line_count = max(1, len(source_file["content"].splitlines()))
                    if line_start and (
                        line_start > line_count or line_end > line_count
                    ):
                        raise SourceArchiveError(
                            "The code comment range is outside the selected file."
                        )
                comment = Comment.objects.create(
                    organization=solution.organization,
                    solution=solution,
                    version=version,
                    file_path=file_path,
                    line_start=line_start,
                    line_end=line_end,
                    body=body,
                    created_by=request.user,
                )
            except (SourceArchiveError, ValueError, ValidationError) as error:
                messages.error(request, str(error) or "Enter a valid comment location.")
                return redirect("solution_detail", solution_id=solution.id)
            AuditLog.objects.create(
                user=request.user,
                organization=solution.organization,
                action="solution.comment.created",
                object_type="Comment",
                object_id=str(comment.id),
                metadata={
                    "solution_id": str(solution.id),
                    "version_id": str(version.id),
                    "file_path": file_path,
                    "line_start": line_start,
                    "line_end": line_end,
                },
            )
            messages.success(request, "Review comment added.")
        elif action == "reply_comment":
            if (
                solution.created_by_id != request.user.pk
                and not can_review_solution(request.user, solution)
            ):
                raise PermissionDenied
            parent = get_object_or_404(
                solution.canonical_comments,
                id=_uuid_value(request.POST.get("parent")),
                parent__isnull=True,
            )
            body = request.POST.get("body", "").strip()
            if not body or len(body) > 10000:
                messages.error(request, "Enter a reply of up to 10,000 characters.")
                return redirect("solution_detail", solution_id=solution.id)
            reply = Comment.objects.create(
                organization=solution.organization,
                solution=solution,
                version=parent.version,
                parent=parent,
                body=body,
                created_by=request.user,
            )
            AuditLog.objects.create(
                user=request.user,
                organization=solution.organization,
                action="solution.comment.replied",
                object_type="Comment",
                object_id=str(reply.id),
                metadata={
                    "solution_id": str(solution.id),
                    "parent_comment_id": str(parent.id),
                    "version_id": str(parent.version_id or ""),
                },
            )
            messages.success(request, "Reply added.")
        elif action in ("resolve_comment", "reopen_comment"):
            if (
                solution.created_by_id != request.user.pk
                and not can_review_solution(request.user, solution)
            ):
                raise PermissionDenied
            comment = get_object_or_404(
                solution.canonical_comments,
                id=_uuid_value(request.POST.get("comment")),
                parent__isnull=True,
            )
            resolved = action == "resolve_comment"
            comment.is_resolved = resolved
            comment.resolved_by = request.user if resolved else None
            comment.resolved_at = timezone.now() if resolved else None
            comment.save(update_fields=["is_resolved", "resolved_by", "resolved_at"])
            AuditLog.objects.create(
                user=request.user,
                organization=solution.organization,
                action=(
                    "solution.comment.resolved"
                    if resolved
                    else "solution.comment.reopened"
                ),
                object_type="Comment",
                object_id=str(comment.id),
                metadata={"solution_id": str(solution.id)},
            )
            messages.success(request, "Comment status updated.")
        elif action == "grant_access":
            permission = request.POST.get("permission")
            if permission not in SolutionAccessGrant.Permission.values:
                raise PermissionDenied
            team_id = request.POST.get("team", "").strip()
            team = None
            user = None
            if team_id:
                team = Team.objects.filter(
                    id=team_id,
                    organization=solution.organization,
                ).first()
                if (
                    not team
                    or solution.project.team_id != team.id
                    or not can_manage_solution_access(request.user, solution, team)
                ):
                    raise PermissionDenied
            else:
                if not can_manage_solution_access(request.user, solution):
                    raise PermissionDenied
                membership = OrganizationMember.objects.filter(
                    organization=solution.organization,
                    user_id=request.POST.get("user"),
                    is_active=True,
                ).select_related("user").first()
                if membership is None:
                    messages.error(request, "Choose an active member of this organization.")
                    return redirect("solution_detail", solution_id=solution.id)
                user = membership.user
            grant, created = SolutionAccessGrant.objects.get_or_create(
                solution=solution,
                user=user,
                team=team,
                permission=permission,
                is_active=True,
                defaults={"granted_by": request.user},
            )
            if created:
                AuditLog.objects.create(
                    user=request.user,
                    organization=solution.organization,
                    action="solution.access.granted",
                    object_type="SolutionAccessGrant",
                    object_id=str(grant.id),
                    metadata={
                        "solution_id": str(solution.id),
                        "permission": permission,
                        "user_id": str(user.pk) if user else "",
                        "team_id": str(team.pk) if team else "",
                    },
                )
                messages.success(request, "Solution access granted.")
            else:
                messages.info(request, "That access grant is already active.")
        elif action == "revoke_access":
            grant = get_object_or_404(
                SolutionAccessGrant,
                id=request.POST.get("grant"),
                solution=solution,
                is_active=True,
            )
            team = grant.team if grant.team_id else None
            if not can_manage_solution_access(request.user, solution, team):
                raise PermissionDenied
            grant.is_active = False
            grant.revoked_at = timezone.now()
            grant.revoked_by = request.user
            grant.save(update_fields=["is_active", "revoked_at", "revoked_by"])
            AuditLog.objects.create(
                user=request.user,
                organization=solution.organization,
                action="solution.access.revoked",
                object_type="SolutionAccessGrant",
                object_id=str(grant.id),
                metadata={
                    "solution_id": str(solution.id),
                    "permission": grant.permission,
                    "user_id": str(grant.user_id or ""),
                    "team_id": str(grant.team_id or ""),
                },
            )
            messages.success(request, "Solution access revoked.")
        return redirect("solution_detail", solution_id=solution.id)
    access_grants = solution.access_grants.filter(is_active=True).select_related(
        "user",
        "team",
        "granted_by",
    )
    active_members = OrganizationMember.objects.filter(
        organization=solution.organization,
        is_active=True,
    ).exclude(user_id=solution.created_by_id).select_related("user")
    assigned_team = solution.project.team
    latest_accepted_version = solution.versions.filter(
        proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
    ).order_by("-version_number").first()
    can_manage_direct_access = can_manage_solution_access(request.user, solution)
    can_review = can_review_solution(request.user, solution)
    can_manage_proposals = solution.created_by_id == request.user.pk or can_review
    comparison_version = None
    proposal_diff = ""
    compare_id = request.GET.get("compare")
    if compare_id:
        if not can_manage_proposals:
            raise PermissionDenied
        try:
            compare_id = uuid.UUID(compare_id)
        except (TypeError, ValueError, AttributeError):
            raise PermissionDenied
        comparison_version = get_object_or_404(
            solution.versions.select_related("base_version"),
            id=compare_id,
        )
        proposal_diff = _proposal_diff(
            comparison_version.base_version,
            comparison_version,
        )
    can_manage_team_access = bool(
        assigned_team
        and can_manage_solution_access(request.user, solution, assigned_team)
    )
    return render(
        request,
        "workspace/solution_detail.html",
        {
            "solution": solution,
            "is_solution_owner": solution.created_by_id == request.user.pk,
            "access_grants": access_grants,
            "active_members": active_members,
            "assigned_team": assigned_team,
            "can_manage_direct_access": can_manage_direct_access,
            "can_manage_team_access": can_manage_team_access,
            "can_edit_solution": can_edit_solution(request.user, solution),
            "can_review_solution": can_review_solution(request.user, solution),
            "can_accept_proposals": (
                solution.created_by_id == request.user.pk
                or can_review_solution(request.user, solution)
            ),
            "can_reply_comments": (
                solution.created_by_id == request.user.pk
                or can_review_solution(request.user, solution)
            ),
            "can_submit_solution": (
                solution.created_by_id == request.user.pk
                and latest_accepted_version is not None
                and bool(solution.description.strip())
                and solution.status not in (
                    Solution.Status.SUBMITTED,
                    Solution.Status.PENDING_REVIEW,
                    Solution.Status.IN_REVIEW,
                    Solution.Status.REVIEW_REQUIRED,
                )
            ),
            "can_run_tests": has_organization_permission(
                request.user,
                solution.organization,
                "testing.run",
            ),
            "latest_accepted_version": latest_accepted_version,
            "can_manage_proposals": can_manage_proposals,
            "versions": (
                solution.versions.all()
                if can_manage_proposals
                else solution.versions.filter(
                    proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
                )
            ).select_related("created_by", "base_version").order_by("-version_number"),
            "proposals": (
                solution.versions.filter(
                    proposal_status=SolutionVersion.ProposalStatus.PROPOSED,
                ).select_related("created_by", "base_version").order_by("-version_number")
                if can_manage_proposals
                else SolutionVersion.objects.none()
            ),
            "reviews": solution.canonical_reviews.select_related(
                "reviewer", "version",
            ).order_by("-created_at"),
            "legacy_reviews": solution.reviews.select_related(
                "reviewer",
            ).order_by("-created_at"),
            "comparison_version": comparison_version,
            "proposal_diff": proposal_diff,
            "comments": solution.canonical_comments.filter(
                parent__isnull=True,
            ).select_related(
                "created_by", "version", "resolved_by",
            ).prefetch_related(
                "replies__created_by",
            ).order_by("-created_at"),
        },
    )


@login_required
def editor(request, solution_id=None):
    if solution_id is None:
        solution = (
            Solution.objects.filter(
                organization_id__in=accessible_org_ids(request.user),
            )
            .select_related("organization")
            .order_by("-updated_at")
            .first()
        )
        if solution is None:
            messages.info(request, "Create a solution first, then open its code editor.")
            return redirect("solution_create")
        return redirect("workspace_editor", solution_id=solution.id)

    solution = get_object_or_404(
        Solution,
        id=solution_id,
        organization_id__in=accessible_org_ids(request.user),
    )
    if not can_view_solution(request.user, solution):
        raise PermissionDenied
    accepted_version = solution.versions.filter(
        proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
    ).order_by("-version_number").first()
    user_proposal = None
    has_edit_permission = can_edit_solution(request.user, solution)
    if has_edit_permission and solution.created_by_id != request.user.pk:
        user_proposal = solution.versions.filter(
            created_by=request.user,
            proposal_status=SolutionVersion.ProposalStatus.PROPOSED,
        ).order_by("-version_number").first()
    requested_version = None
    requested_version_id = request.GET.get("version", "")
    if requested_version_id:
        try:
            requested_version_id = uuid.UUID(requested_version_id)
        except (TypeError, ValueError, AttributeError):
            requested_version_id = None
        if requested_version_id:
            requested_version = solution.versions.filter(
                id=requested_version_id,
            ).first()
            if (
                requested_version
                and requested_version.proposal_status
                != SolutionVersion.ProposalStatus.ACCEPTED
                and requested_version.created_by_id != request.user.pk
                and solution.created_by_id != request.user.pk
                and not can_review_solution(request.user, solution)
            ):
                requested_version = None
    latest = requested_version or user_proposal or accepted_version
    proposal_is_stale = bool(
        user_proposal
        and latest
        and latest.id == user_proposal.id
        and user_proposal.base_version_id
        != (accepted_version.id if accepted_version else None)
    )
    latest_is_editable = (
        latest is None
        and accepted_version is None
        and user_proposal is None
    ) or bool(
        latest
        and (
            latest.id == (accepted_version.id if accepted_version else None)
            or latest.id == (user_proposal.id if user_proposal else None)
        )
    )
    can_edit_this_version = bool(
        has_edit_permission and not proposal_is_stale and latest_is_editable
    )
    artifacts = SolutionArtifact.objects.filter(version=latest) if latest else SolutionArtifact.objects.none()
    context = {
        "solution": solution,
        "latest": latest,
        "artifacts": artifacts,
        "workspace_files": workspace_files_from_version(latest),
        "can_edit_solution": can_edit_this_version,
        "can_review_solution": can_review_solution(request.user, solution),
        "proposal_is_stale": proposal_is_stale,
        "comments": solution.canonical_comments.filter(
            version=latest,
            parent__isnull=True,
        ).select_related(
            "created_by", "resolved_by",
        ).prefetch_related("replies__created_by").order_by("-created_at"),
    }
    if request.method == "POST":
        if not can_edit_this_version:
            raise PermissionDenied
        if request.POST.get("authorized") != "on":
            messages.error(request, "Confirm that you own or are authorized to edit this code.")
            return render(request, "workspace/editor.html", context)
        try:
            name = validate_source_path(request.POST.get("name", ""))
        except SourceArchiveError as error:
            messages.error(request, str(error))
            return render(request, "workspace/editor.html", context)
        content = request.POST.get("content", "")
        if request.POST.get("action") == "analyze":
            if not content.strip():
                messages.error(request, "Paste code before starting the analysis.")
            else:
                try:
                    context["report"] = scan_source_text(name, content)
                    context["archive_name"] = name
                    context["analyzed_content"] = content
                    context["analyzed_name"] = name
                except SourceArchiveError as error:
                    messages.error(request, str(error))
        elif request.POST.get("action") == "save_workspace":
            try:
                files = parse_workspace_files(request.POST.get("workspace_files", ""))
            except SourceArchiveError as error:
                messages.error(request, str(error))
                context["workspace_files"] = []
                return render(request, "workspace/editor.html", context)
            with transaction.atomic():
                locked_solution = Solution.objects.select_for_update().get(pk=solution.pk)
                latest_accepted = locked_solution.versions.filter(
                    proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
                ).order_by("-version_number").first()
                selected_proposal_is_stale = bool(
                    user_proposal
                    and latest
                    and latest.id == user_proposal.id
                    and user_proposal.base_version_id
                    != (latest_accepted.id if latest_accepted else None)
                )
                selected_accepted_is_stale = bool(
                    latest
                    and latest.proposal_status
                    == SolutionVersion.ProposalStatus.ACCEPTED
                    and latest.id
                    != (latest_accepted.id if latest_accepted else None)
                )
                if proposal_is_stale or selected_proposal_is_stale or selected_accepted_is_stale:
                    messages.error(
                        request,
                        "This proposal is based on an outdated version. Reload the latest accepted source before editing.",
                    )
                    return redirect("workspace_editor", solution_id=solution.id)
                latest_number = locked_solution.versions.order_by(
                    "-version_number"
                ).values_list("version_number", flat=True).first()
                is_owner = locked_solution.created_by_id == request.user.pk
                version = SolutionVersion.objects.create(
                    solution=locked_solution,
                    version_number=(latest_number or 0) + 1,
                    base_version=latest_accepted,
                    summary=f"Workspace update ({len(files)} files)",
                    proposal_status=(
                        SolutionVersion.ProposalStatus.ACCEPTED
                        if is_owner
                        else SolutionVersion.ProposalStatus.PROPOSED
                    ),
                    created_by=request.user,
                )
                for source_file in files:
                    SolutionFile.objects.create(
                        organization=solution.organization,
                        solution=solution,
                        version=version,
                        path=source_file["path"],
                        content=source_file["content"],
                        language=source_file["language"],
                        sha256=hashlib.sha256(
                            source_file["content"].encode("utf-8")
                        ).hexdigest(),
                        created_by=request.user,
                    )
                if is_owner and locked_solution.status != Solution.Status.DRAFT:
                    locked_solution.status = Solution.Status.DRAFT
                    locked_solution.save(update_fields=["status", "updated_at"])
                AuditLog.objects.create(
                    user=request.user,
                    organization=solution.organization,
                    action=(
                        "solution.version.created"
                        if is_owner
                        else "solution.version.proposed"
                    ),
                    object_type="SolutionVersion",
                    object_id=str(version.id),
                    metadata={
                        "solution_id": str(solution.id),
                        "version_number": version.version_number,
                        "file_count": len(files),
                        "base_version_id": str(latest_accepted.id) if latest_accepted else "",
                    },
                )
            messages.success(
                request,
                "All workspace files were saved as a new version."
                if is_owner
                else "Your code changes were submitted to the solution owner for review.",
            )
            return redirect("workspace_editor", solution_id=solution.id)
        else:
            with transaction.atomic():
                locked_solution = Solution.objects.select_for_update().get(pk=solution.pk)
                latest_accepted = locked_solution.versions.filter(
                    proposal_status=SolutionVersion.ProposalStatus.ACCEPTED,
                ).order_by("-version_number").first()
                latest_number = locked_solution.versions.order_by("-version_number").values_list(
                    "version_number",
                    flat=True,
                ).first()
                latest = SolutionVersion.objects.create(
                    solution=solution,
                    version_number=(latest_number or 0) + 1,
                    base_version=latest_accepted,
                    summary=f"Editor update for {name}",
                    proposal_status=(
                        SolutionVersion.ProposalStatus.ACCEPTED
                        if solution.created_by_id == request.user.pk
                        else SolutionVersion.ProposalStatus.PROPOSED
                    ),
                    created_by=request.user,
                )
                source_file = SolutionFile.objects.create(
                    organization=solution.organization,
                    solution=solution,
                    version=latest,
                    path=name,
                    content=content,
                    language=request.POST.get("language", ""),
                    sha256=hashlib.sha256(content.encode("utf-8")).hexdigest(),
                    created_by=request.user,
                )
                AuditLog.objects.create(
                    user=request.user,
                    organization=solution.organization,
                    action=(
                        "solution.version.created"
                        if solution.created_by_id == request.user.pk
                        else "solution.version.proposed"
                    ),
                    object_type="SolutionVersion",
                    object_id=str(latest.id),
                    metadata={
                        "solution_id": str(solution.id),
                        "version_number": latest.version_number,
                        "file_id": str(source_file.id),
                        "path": source_file.path,
                        "base_version_id": str(latest_accepted.id) if latest_accepted else "",
                    },
                )
            messages.success(
                request,
                "File saved as a new immutable version."
                if solution.created_by_id == request.user.pk
                else "Your file change was submitted to the solution owner for review.",
            )
            return redirect("workspace_editor", solution_id=solution.id)
    return render(request, "workspace/editor.html", context)


@login_required
def reports(request):
    reports = PlatformReport.objects.filter(
        organization_id__in=accessible_org_ids(request.user)
    ).select_related("organization", "project")
    return render(request, "workspace/reports.html", {"reports": reports})


@login_required
def execution_monitor(request):
    jobs = ExecutionJob.objects.filter(
        organization_id__in=accessible_org_ids(request.user)
    ).select_related("organization", "solution").order_by("-created_at")
    status = request.GET.get("status", "")
    if status:
        jobs = jobs.filter(status=status)
    if request.method == "POST":
        job = jobs.filter(id=request.POST.get("job")).first()
        if job:
            job.status = "cancelled"
            job.completed_at = timezone.now()
            job.save(update_fields=["status", "completed_at"])
            messages.success(request, "Execution job cancellation requested.")
        return redirect("execution_monitor")
    return render(request, "workspace/execution_monitor.html", {"jobs": jobs, "status": status})


@login_required
def test_reports(request):
    runs = TestRun.objects.filter(
        suite__solution__organization_id__in=accessible_org_ids(request.user)
    ).select_related("suite", "suite__solution").prefetch_related("results").order_by("-started_at")
    return render(request, "workspace/test_reports.html", {"runs": runs})


@login_required
def review_center(request):
    candidates = Solution.objects.filter(
        organization_id__in=accessible_org_ids(request.user),
        status__in=(
            Solution.Status.REVIEW_REQUIRED,
            Solution.Status.SUBMITTED,
            Solution.Status.PENDING_REVIEW,
            Solution.Status.IN_REVIEW,
        ),
    ).select_related("project", "problem", "organization")
    solutions = [
        solution for solution in candidates
        if can_review_solution(request.user, solution)
    ]
    return render(request, "workspace/review_center.html", {"solutions": solutions})


@login_required
def data_analysis(request):
    if request.method == "POST":
        file = request.FILES.get("dataset")
        if not file:
            messages.error(request, "Select an authorized CSV, Excel or JSON file.")
        elif file.size > 50 * 1024 * 1024:
            messages.error(request, "Dataset exceeds the 50 MB limit.")
        else:
            messages.success(request, "Dataset submitted for background data analysis.")
        return redirect("data_analysis")
    return render(request, "workspace/data_analysis.html")


@login_required
def security_center(request):
    context = {}
    if request.method == "POST":
        source_archive = request.FILES.get("source_archive")
        authorized = request.POST.get("authorized") == "on"
        if not source_archive:
            messages.error(request, "Select a ZIP archive containing your source code.")
        elif not authorized:
            messages.error(request, "Confirm that you own or are authorized to review this code.")
        else:
            try:
                context["report"] = scan_source_archive(source_archive)
                context["archive_name"] = PurePosixPath(
                    source_archive.name.replace("\\", "/")
                ).name
            except SourceArchiveError as error:
                messages.error(request, str(error))
        return render(request, "workspace/security_center.html", context)
    return render(request, "workspace/security_center.html", context)


@login_required
def notifications(request):
    items = Notification.objects.filter(recipient=request.user).order_by("-created_at")
    if request.method == "POST":
        item = items.filter(id=request.POST.get("notification")).first()
        if item:
            item.is_read = True
            item.save(update_fields=["is_read"])
        return redirect("notifications")
    return render(request, "workspace/notifications.html", {"items": items})
