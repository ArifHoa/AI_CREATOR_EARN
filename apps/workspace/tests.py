import io
import json
import os
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.audit.models import AuditLog
from apps.organizations.models import Organization, OrganizationMember
from apps.problem_catalog.models import ProblemCategory
from apps.problems.models import Problem
from apps.projects.models import Project
from apps.teams.models import Team, TeamMembership
from services.security.code_review import SourceArchiveError, scan_source_archive
from .editor_services import parse_workspace_files

from .models import (
    CodeWorkspace,
    Comment,
    ExecutionJob,
    Review,
    Solution,
    SolutionAccessGrant,
    SolutionFile,
    SolutionVersion,
    Subscription,
    UsageRecord,
    WorkspaceFile,
)


class WorkspaceIsolationTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user(
            username="engineer",
            email="engineer@example.com",
            password="Strong-Test-Password-123",
        )
        self.organization = Organization.objects.create(
            name="Workspace Org",
            slug="workspace-org",
            created_by=self.user,
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=self.user,
            role=OrganizationMember.Role.ENGINEER,
        )
        self.project = Project.objects.create(
            organization=self.organization,
            name="Secure Project",
            created_by=self.user,
        )
        category = ProblemCategory.objects.create(name="Software", slug="software")
        self.problem = Problem.objects.create(
            organization=self.organization,
            project=self.project,
            category=category,
            title="Test Problem",
            description="Authorized test problem",
            created_by=self.user,
        )
        self.solution = Solution.objects.create(
            organization=self.organization,
            project=self.project,
            problem=self.problem,
            title="Test Solution",
            description="A test solution description.",
            created_by=self.user,
        )

    def test_solution_is_visible_to_member(self):
        self.client.force_login(self.user)
        response = self.client.get(reverse("solution_detail", args=[self.solution.id]))
        self.assertEqual(response.status_code, 200)

    def test_editor_renders_sandboxed_responsive_workspace(self):
        self.client.force_login(self.user)
        response = self.client.get(
            reverse("workspace_editor", args=[self.solution.id])
        )

        self.assertContains(response, "ide-grid")
        self.assertContains(response, 'sandbox="allow-scripts"')
        self.assertNotContains(response, "allow-same-origin")
        self.assertContains(response, "new-file-language")
        self.assertContains(response, "format-active")

    def test_solution_create_checks_pasted_code_and_shows_findings(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("solution_create"),
            {
                "action": "check_code",
                "title": "HTML solution",
                "code_name": "index.html",
                "description": '<html><head></head><body><div onclick="alert(1)">test</div></body></html>',
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Code review results: index.html")
        self.assertContains(response, "Inline JavaScript event handler")

    def test_view_only_collaborator_does_not_receive_edit_controls(self):
        collaborator = User.objects.create_user(
            username="view-only-collaborator",
            email="view-only@example.com",
            password="Strong-Test-Password-123",
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=collaborator,
            role=OrganizationMember.Role.ENGINEER,
        )
        SolutionAccessGrant.objects.create(
            solution=self.solution,
            user=collaborator,
            permission=SolutionAccessGrant.Permission.VIEW,
            granted_by=self.user,
        )
        self.client.force_login(collaborator)

        response = self.client.get(
            reverse("workspace_editor", args=[self.solution.id])
        )

        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'id="workspace-form"')
        self.assertNotContains(response, 'id="new-file"')
        self.assertNotContains(response, 'id="save-workspace"')

    def test_organization_member_cannot_edit_solution_without_explicit_grant(self):
        collaborator = User.objects.create_user(
            username="collaborator",
            email="collaborator@example.com",
            password="Strong-Test-Password-123",
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=collaborator,
            role=OrganizationMember.Role.ENGINEER,
        )
        self.client.force_login(collaborator)

        response = self.client.post(
            reverse("workspace_editor", args=[self.solution.id]),
            {
                "action": "save",
                "name": "main.py",
                "language": "python",
                "content": "print('not authorized')",
                "authorized": "on",
            },
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(SolutionVersion.objects.filter(solution=self.solution).exists())
        self.assertFalse(AuditLog.objects.filter(action="solution.version.created").exists())

    def test_explicit_edit_grant_saves_a_version_and_audit_without_source(self):
        collaborator = User.objects.create_user(
            username="authorized-collaborator",
            email="authorized@example.com",
            password="Strong-Test-Password-123",
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=collaborator,
            role=OrganizationMember.Role.ENGINEER,
        )
        SolutionAccessGrant.objects.create(
            solution=self.solution,
            user=collaborator,
            permission=SolutionAccessGrant.Permission.EDIT,
            granted_by=self.user,
        )
        self.client.force_login(collaborator)
        source = "print('private source')"

        response = self.client.post(
            reverse("workspace_editor", args=[self.solution.id]),
            {
                "action": "save",
                "name": "src/main.py",
                "language": "python",
                "content": source,
                "authorized": "on",
            },
        )

        self.assertRedirects(
            response,
            reverse("workspace_editor", args=[self.solution.id]),
        )
        version = SolutionVersion.objects.get(solution=self.solution)
        source_file = version.solution_files.get(path="src/main.py")
        self.assertEqual(source_file.content, source)
        audit = AuditLog.objects.get(action="solution.version.proposed")
        self.assertEqual(audit.user, collaborator)
        self.assertNotIn(source, str(audit.metadata))

    def test_solution_grant_rejects_nonmember_and_inconsistent_team(self):
        outsider = User.objects.create_user(
            username="outsider",
            email="outsider@example.com",
            password="Strong-Test-Password-123",
        )
        grant = SolutionAccessGrant(
            solution=self.solution,
            user=outsider,
            permission=SolutionAccessGrant.Permission.EDIT,
            granted_by=self.user,
        )
        with self.assertRaisesMessage(
            ValidationError,
            "Direct collaborators must be active members",
        ):
            grant.full_clean()

        other_org = Organization.objects.create(
            name="Unrelated Organization",
            slug="unrelated-organization",
            created_by=outsider,
        )
        unrelated_team = Team.objects.create(
            organization=other_org,
            name="Unrelated team",
        )
        grant = SolutionAccessGrant(
            solution=self.solution,
            team=unrelated_team,
            permission=SolutionAccessGrant.Permission.EDIT,
            granted_by=self.user,
        )
        with self.assertRaisesMessage(ValidationError, "The team must belong"):
            grant.full_clean()

    def test_team_edit_grant_requires_active_team_membership(self):
        collaborator = User.objects.create_user(
            username="team-collaborator",
            email="team-collaborator@example.com",
            password="Strong-Test-Password-123",
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=collaborator,
            role=OrganizationMember.Role.ENGINEER,
        )
        team = Team.objects.create(
            organization=self.organization,
            name="Solution team",
        )
        self.project.team = team
        self.project.save(update_fields=["team"])
        grant = SolutionAccessGrant.objects.create(
            solution=self.solution,
            team=team,
            permission=SolutionAccessGrant.Permission.EDIT,
            granted_by=self.user,
        )
        self.client.force_login(collaborator)
        url = reverse("workspace_editor", args=[self.solution.id])

        denied = self.client.post(
            url,
            {
                "action": "save",
                "name": "main.py",
                "content": "print('denied')",
                "authorized": "on",
            },
        )
        self.assertEqual(denied.status_code, 403)

        TeamMembership.objects.create(
            team=team,
            user=collaborator,
            role=TeamMembership.Role.MEMBER,
        )
        allowed = self.client.post(
            url,
            {
                "action": "save",
                "name": "main.py",
                "content": "print('allowed as proposal version')",
                "authorized": "on",
            },
        )
        self.assertEqual(allowed.status_code, 302)
        self.assertTrue(SolutionVersion.objects.filter(solution=self.solution).exists())
        self.assertTrue(grant.is_active)

    def test_other_organization_cannot_read_solution(self):
        other = User.objects.create_user(
            username="other",
            email="other@example.com",
            password="Strong-Test-Password-123",
        )
        other_org = Organization.objects.create(
            name="Other Org",
            slug="other-org",
            created_by=other,
        )
        OrganizationMember.objects.create(
            organization=other_org,
            user=other,
            role=OrganizationMember.Role.OWNER,
        )
        self.client.force_login(other)
        response = self.client.get(reverse("solution_detail", args=[self.solution.id]))
        self.assertEqual(response.status_code, 404)
        editor_response = self.client.get(
            reverse("workspace_editor", args=[self.solution.id])
        )
        self.assertEqual(editor_response.status_code, 404)

    def test_workspace_editor_saves_all_files_as_a_new_version(self):
        self.client.force_login(self.user)
        files = [
            {
                "path": "src/index.html",
                "language": "html",
                "content": "<main>Solution</main>",
            },
            {
                "path": "assets/style.css",
                "language": "css",
                "content": "main { color: navy; }",
            },
            {
                "path": "scripts/app.js",
                "language": "javascript",
                "content": "console.log('preview only');",
            },
        ]

        response = self.client.post(
            reverse("workspace_editor", args=[self.solution.id]),
            {
                "action": "save_workspace",
                "name": "src/index.html",
                "language": "html",
                "content": files[0]["content"],
                "workspace_files": json.dumps(files),
                "authorized": "on",
            },
        )

        self.assertRedirects(
            response,
            reverse("workspace_editor", args=[self.solution.id]),
        )
        version = SolutionVersion.objects.get(solution=self.solution)
        self.assertEqual(
            list(version.solution_files.order_by("path").values_list("path", flat=True)),
            ["assets/style.css", "scripts/app.js", "src/index.html"],
        )
        self.assertEqual(
            version.solution_files.get(path="src/index.html").content,
            files[0]["content"],
        )

    def test_workspace_editor_rejects_unsafe_file_paths(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("workspace_editor", args=[self.solution.id]),
            {
                "action": "save_workspace",
                "name": "main.py",
                "language": "python",
                "content": "print('safe')",
                "workspace_files": json.dumps([
                    {
                        "path": "../secrets.py",
                        "language": "python",
                        "content": "print('unsafe')",
                    }
                ]),
                "authorized": "on",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "safe relative file path")
        self.assertFalse(SolutionVersion.objects.filter(solution=self.solution).exists())

    def test_collaborator_changes_are_proposed_and_owner_acceptance_preserves_history(self):
        accepted = SolutionVersion.objects.create(
            solution=self.solution,
            version_number=1,
            summary="Original",
            created_by=self.user,
        )
        SolutionFile.objects.create(
            organization=self.organization,
            solution=self.solution,
            version=accepted,
            path="main.py",
            content="print('original')",
            language="python",
            created_by=self.user,
        )
        collaborator = User.objects.create_user(
            username="proposal-author",
            email="proposal-author@example.com",
            password="Strong-Test-Password-123",
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=collaborator,
            role=OrganizationMember.Role.ENGINEER,
        )
        SolutionAccessGrant.objects.create(
            solution=self.solution,
            user=collaborator,
            permission=SolutionAccessGrant.Permission.EDIT,
            granted_by=self.user,
        )
        self.client.force_login(collaborator)

        response = self.client.post(
            reverse("workspace_editor", args=[self.solution.id]),
            {
                "action": "save_workspace",
                "name": "main.py",
                "language": "python",
                "content": "print('proposed')",
                "workspace_files": json.dumps([
                    {
                        "path": "main.py",
                        "language": "python",
                        "content": "print('proposed')",
                    }
                ]),
                "authorized": "on",
            },
        )
        self.assertRedirects(
            response,
            reverse("workspace_editor", args=[self.solution.id]),
        )
        proposal = SolutionVersion.objects.get(version_number=2)
        self.assertEqual(proposal.proposal_status, SolutionVersion.ProposalStatus.PROPOSED)
        self.assertEqual(proposal.base_version, accepted)
        self.assertEqual(accepted.proposal_status, SolutionVersion.ProposalStatus.ACCEPTED)
        self.assertEqual(accepted.solution_files.get(path="main.py").content, "print('original')")

        self.client.force_login(self.user)
        diff_response = self.client.get(
            reverse("solution_detail", args=[self.solution.id]),
            {"compare": str(proposal.id)},
        )
        self.assertContains(diff_response, "-print(&#x27;original&#x27;)")
        self.assertContains(diff_response, "+print(&#x27;proposed&#x27;)")
        accepted_response = self.client.post(
            reverse("solution_detail", args=[self.solution.id]),
            {"action": "accept_proposal", "version": proposal.id},
        )

        self.assertRedirects(
            accepted_response,
            reverse("solution_detail", args=[self.solution.id]),
        )
        proposal.refresh_from_db()
        self.assertEqual(proposal.proposal_status, SolutionVersion.ProposalStatus.ACCEPTED)
        self.assertEqual(proposal.base_version, accepted)
        self.assertEqual(proposal.solution_files.get(path="main.py").content, "print('proposed')")

    def test_acceptance_rejects_a_proposal_based_on_a_stale_version(self):
        accepted = SolutionVersion.objects.create(
            solution=self.solution,
            version_number=1,
            summary="Original",
            created_by=self.user,
        )
        collaborator = User.objects.create_user(
            username="stale-proposal-author",
            email="stale-proposal@example.com",
            password="Strong-Test-Password-123",
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=collaborator,
            role=OrganizationMember.Role.ENGINEER,
        )
        SolutionAccessGrant.objects.create(
            solution=self.solution,
            user=collaborator,
            permission=SolutionAccessGrant.Permission.EDIT,
            granted_by=self.user,
        )
        first_proposal = SolutionVersion.objects.create(
            solution=self.solution,
            version_number=2,
            base_version=accepted,
            summary="First proposal",
            proposal_status=SolutionVersion.ProposalStatus.PROPOSED,
            created_by=collaborator,
        )
        stale_proposal = SolutionVersion.objects.create(
            solution=self.solution,
            version_number=3,
            base_version=accepted,
            summary="Stale proposal",
            proposal_status=SolutionVersion.ProposalStatus.PROPOSED,
            created_by=collaborator,
        )
        self.client.force_login(self.user)
        self.client.post(
            reverse("solution_detail", args=[self.solution.id]),
            {"action": "accept_proposal", "version": first_proposal.id},
        )
        response = self.client.post(
            reverse("solution_detail", args=[self.solution.id]),
            {"action": "accept_proposal", "version": stale_proposal.id},
            follow=True,
        )

        stale_proposal.refresh_from_db()
        self.assertEqual(stale_proposal.proposal_status, SolutionVersion.ProposalStatus.PROPOSED)
        self.assertContains(response, "based on an older version")

    def test_review_submission_and_version_aware_comment_workflow(self):
        version = SolutionVersion.objects.create(
            solution=self.solution,
            version_number=1,
            summary="Ready for review",
            created_by=self.user,
        )
        SolutionFile.objects.create(
            organization=self.organization,
            solution=self.solution,
            version=version,
            path="src/main.py",
            content="print('ready')\n",
            language="python",
            created_by=self.user,
        )
        reviewer = User.objects.create_user(
            username="reviewer",
            email="reviewer@example.com",
            password="Strong-Test-Password-123",
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=reviewer,
            role=OrganizationMember.Role.REVIEWER,
        )
        detail_url = reverse("solution_detail", args=[self.solution.id])
        self.client.force_login(self.user)
        submitted = self.client.post(detail_url, {"action": "submit_review"})
        self.assertRedirects(submitted, detail_url)
        self.solution.refresh_from_db()
        self.assertEqual(self.solution.status, Solution.Status.PENDING_REVIEW)
        unauthorized_review = self.client.post(
            detail_url,
            {
                "action": "review",
                "decision": Review.Decision.APPROVED,
                "version": version.id,
            },
        )
        self.assertEqual(unauthorized_review.status_code, 403)

        self.client.force_login(reviewer)
        comment_response = self.client.post(
            detail_url,
            {
                "action": "add_comment",
                "version": version.id,
                "file_path": "src/main.py",
                "line_start": "1",
                "line_end": "1",
                "body": "Please clarify this behavior.",
            },
        )
        self.assertRedirects(comment_response, detail_url)
        comment = Comment.objects.get(solution=self.solution)
        self.assertEqual(comment.version, version)
        self.assertEqual(comment.file_path, "src/main.py")
        self.assertEqual((comment.line_start, comment.line_end), (1, 1))

        self.client.force_login(self.user)
        reply_response = self.client.post(
            detail_url,
            {
                "action": "reply_comment",
                "parent": comment.id,
                "body": "I updated the explanation.",
            },
        )
        self.assertRedirects(reply_response, detail_url)
        self.assertEqual(comment.replies.get().body, "I updated the explanation.")
        self.client.post(
            detail_url,
            {"action": "resolve_comment", "comment": comment.id},
        )
        comment.refresh_from_db()
        self.assertTrue(comment.is_resolved)
        self.assertEqual(comment.resolved_by, self.user)

        self.client.force_login(reviewer)
        review_response = self.client.post(
            detail_url,
            {
                "action": "review",
                "decision": Review.Decision.CHANGES_REQUESTED,
                "version": version.id,
                "comments": "Please make the requested change.",
            },
        )
        self.assertRedirects(review_response, detail_url)
        self.solution.refresh_from_db()
        self.assertEqual(self.solution.status, Solution.Status.CHANGES_REQUESTED)
        review = Review.objects.get(solution=self.solution)
        self.assertEqual(review.version, version)
        self.assertEqual(review.reviewer, reviewer)

    def test_owner_must_add_description_before_review_submission(self):
        self.solution.description = ""
        self.solution.save(update_fields=["description"])
        SolutionVersion.objects.create(
            solution=self.solution,
            version_number=1,
            summary="Source available",
            content="print('ready')",
            created_by=self.user,
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("solution_detail", args=[self.solution.id]),
            {"action": "submit_review"},
            follow=True,
        )

        self.solution.refresh_from_db()
        self.assertEqual(self.solution.status, Solution.Status.DRAFT)
        self.assertContains(response, "Add a solution description")

    def test_execution_job_is_not_run_in_web_process(self):
        self.client.force_login(self.user)
        response = self.client.post(
            reverse("solution_detail", args=[self.solution.id]),
            {"action": "create_job", "mode": "internal"},
        )
        self.assertEqual(response.status_code, 302)
        job = ExecutionJob.objects.get(solution=self.solution)
        self.assertEqual(job.status, "failed")
        self.assertIn("web-process execution is disabled", job.logs)

    def test_solution_versions_are_saved_as_distinct_immutable_records(self):
        self.client.force_login(self.user)
        url = reverse("solution_detail", args=[self.solution.id])

        for content in ("first version", "second version"):
            response = self.client.post(
                url,
                {"action": "add_version", "summary": "Change", "content": content},
            )
            self.assertEqual(response.status_code, 302)

        versions = list(
            SolutionVersion.objects.filter(solution=self.solution).order_by(
                "version_number"
            )
        )
        self.assertEqual([version.version_number for version in versions], [1, 2])
        self.assertEqual(
            [version.content for version in versions],
            ["first version", "second version"],
        )
        self.assertTrue(all(version.created_by == self.user for version in versions))

    def test_untrusted_code_is_not_executed_in_the_web_process(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            marker = Path(temp_dir, "host-file-marker.txt")
            untrusted_source = (
                "import os\n"
                "from pathlib import Path\n"
                f"Path({str(marker)!r}).write_text(os.environ['DJANGO_SECRET_KEY'])\n"
            )
            version = SolutionVersion.objects.create(
                solution=self.solution,
                version_number=1,
                summary="Untrusted test fixture",
                content=untrusted_source,
                created_by=self.user,
            )
            self.client.force_login(self.user)
            with patch.dict(os.environ, {"DJANGO_SECRET_KEY": "test-secret-value"}):
                with patch("subprocess.run") as run, patch(
                    "subprocess.Popen"
                ) as popen, patch("os.system") as system:
                    response = self.client.post(
                        reverse("solution_detail", args=[self.solution.id]),
                        {"action": "create_job", "mode": "internal"},
                    )

            self.assertEqual(response.status_code, 302)
            run.assert_not_called()
            popen.assert_not_called()
            system.assert_not_called()
            self.assertFalse(marker.exists())
            job = ExecutionJob.objects.get(solution=self.solution)
            self.assertEqual(job.status, ExecutionJob.Status.FAILED)
            self.assertNotIn("test-secret-value", job.logs)
            self.assertEqual(version.content, untrusted_source)

    def test_database_models_have_explicit_tenant_ownership(self):
        workspace = CodeWorkspace.objects.create(
            organization=self.organization,
            solution=self.solution,
            name="Main workspace",
            created_by=self.user,
        )
        workspace_file = WorkspaceFile.objects.create(
            organization=self.organization,
            workspace=workspace,
            path="src/main.py",
            content="print('hello')",
            updated_by=self.user,
        )
        solution_file = SolutionFile.objects.create(
            organization=self.organization,
            solution=self.solution,
            path="src/main.py",
            content="print('hello')",
            created_by=self.user,
        )
        subscription = Subscription.objects.create(
            organization=self.organization,
            status=Subscription.Status.INACTIVE,
        )
        usage = UsageRecord.objects.create(
            organization=self.organization,
            project=self.project,
            kind="storage",
            quantity=5,
            unit="MB",
        )
        self.assertEqual(workspace_file.organization, self.organization)
        self.assertEqual(solution_file.organization, self.organization)
        self.assertEqual(subscription.organization, self.organization)
        self.assertEqual(usage.organization, self.organization)

    def test_code_review_scans_zip_without_executing_source_or_exposing_secrets(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            marker = Path(temp_dir, "source-was-executed.txt")
            source = (
                "DEBUG = True\n"
                'API_KEY = "AbCdEf1234567890"\n'
                'EMAIL_HOST_PASSWORD = "AnotherCredentialValue987"\n'
                "from pathlib import Path\n"
                f"Path({str(marker)!r}).write_text('executed')\n"
                "eval('2 + 2')\n"
            )
            archive_buffer = io.BytesIO()
            with zipfile.ZipFile(archive_buffer, "w") as archive:
                archive.writestr("project/settings.py", source)
                archive.writestr(
                    ".env",
                    "EMAIL_HOST_PASSWORD=UnquotedCredential987\n"
                    "SMTP_PASSWORD=AA11 BB22 CC33 DD44\n",
                )
                archive.writestr("README.md", "Project notes")
                archive.writestr("broken.py", "def unfinished(\n")
            uploaded = SimpleUploadedFile(
                "project.zip",
                archive_buffer.getvalue(),
                content_type="application/zip",
            )
            self.client.force_login(self.user)

            response = self.client.post(
                reverse("security_center"),
                {"source_archive": uploaded, "authorized": "on"},
            )

            self.assertEqual(response.status_code, 200)
            self.assertContains(response, "Dynamic code evaluation")
            self.assertContains(response, "Debug mode enabled")
            self.assertContains(response, "Possible hard-coded credential")
            self.assertContains(response, "Python syntax error")
            self.assertContains(response, "Analyzed files (")
            self.assertContains(response, "README.md")
            self.assertNotContains(response, "AbCdEf1234567890")
            self.assertNotContains(response, "AnotherCredentialValue987")
            self.assertNotContains(response, "UnquotedCredential987")
            self.assertNotContains(response, "AA11 BB22 CC33 DD44")
            self.assertFalse(marker.exists())

    def test_code_review_scans_text_documents_and_lists_skipped_files(self):
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, "w") as archive:
            archive.writestr(
                "docs/Notes.md",
                'API_TOKEN = "DocumentationSecretValue987"\n',
            )
            archive.writestr("manual.pdf", b"%PDF-1.4 binary document")
            archive.writestr("assets/image.bin", b"\x00\x01\x02")
        uploaded = SimpleUploadedFile(
            "project.zip",
            archive_buffer.getvalue(),
            content_type="application/zip",
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("security_center"),
            {"source_archive": uploaded, "authorized": "on"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Possible hard-coded credential")
        self.assertContains(response, "docs/Notes.md")
        self.assertContains(response, "manual.pdf")
        self.assertContains(response, "assets/image.bin")
        self.assertContains(response, "Binary document or media format is not supported")
        self.assertContains(response, "Files not analyzed (2)")
        self.assertNotContains(response, "DocumentationSecretValue987")

    def test_code_review_reports_web_security_and_launch_readiness_issues(self):
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, "w") as archive:
            archive.writestr(
                "site/index.html",
                '<html><head></head><body><a href="javascript:alert(1)" '
                'target="_blank">Open</a><img src="/logo.png">'
                '<iframe src="https://embed.example"></iframe></body></html>',
            )
            archive.writestr(
                "site/app.js",
                'const input = location.hash;\n'
                'document.querySelector("#out").innerHTML = input;\n'
                'window.postMessage(input, "*");\n'
                'localStorage.setItem("access_token", input);\n'
                'fetch("http://api.example/data");\n',
            )
            archive.writestr(
                "site/style.css",
                '@import url("http://cdn.example/style.css");\n'
                '.hero { background-image: url(http://cdn.example/image.png); }\n',
            )
        uploaded = SimpleUploadedFile(
            "web-project.zip",
            archive_buffer.getvalue(),
            content_type="application/zip",
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("security_center"),
            {"source_archive": uploaded, "authorized": "on"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Direct HTML injection sink")
        self.assertContains(response, "javascript: URL in HTML")
        self.assertContains(response, "New-tab link lacks rel=noopener")
        self.assertContains(response, "Iframe has no sandbox restrictions")
        self.assertContains(response, "Responsive viewport is not declared")
        self.assertContains(response, "postMessage uses a wildcard target origin")
        self.assertContains(response, "Sensitive token stored in browser storage")
        self.assertContains(response, "Insecure HTTP or WebSocket URL")
        self.assertContains(response, "Stylesheet imported over HTTP")
        self.assertContains(response, "CSS resource loaded over HTTP")

    def test_code_review_rejects_upload_without_authorization(self):
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, "w") as archive:
            archive.writestr("main.py", "print('hello')")
        uploaded = SimpleUploadedFile(
            "project.zip",
            archive_buffer.getvalue(),
            content_type="application/zip",
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("security_center"),
            {"source_archive": uploaded},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Confirm that you own or are authorized")
        self.assertNotContains(response, "Review results:")

    def test_code_review_rejects_invalid_zip_with_visible_error(self):
        uploaded = SimpleUploadedFile(
            "project.zip",
            b"not a valid ZIP",
            content_type="application/zip",
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("security_center"),
            {"source_archive": uploaded, "authorized": "on"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "could not be read")

    def test_code_review_rejects_oversized_upload_before_reading(self):
        uploaded = SimpleUploadedFile("large.zip", b"small")
        uploaded.size = 21 * 1024 * 1024

        with self.assertRaisesMessage(SourceArchiveError, "20 MB limit"):
            scan_source_archive(uploaded)

    def test_code_review_rejects_zip_path_traversal(self):
        archive_buffer = io.BytesIO()
        with zipfile.ZipFile(archive_buffer, "w") as archive:
            archive.writestr("../outside.py", "DEBUG = True")
        uploaded = SimpleUploadedFile(
            "project.zip",
            archive_buffer.getvalue(),
            content_type="application/zip",
        )
        self.client.force_login(self.user)

        response = self.client.post(
            reverse("security_center"),
            {"source_archive": uploaded, "authorized": "on"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "unsafe file path")
        self.assertNotContains(response, "Debug mode enabled")

    def test_code_review_page_requires_sign_in(self):
        response = self.client.get(reverse("security_center"))
        self.assertRedirects(
            response,
            f"{reverse('account_login')}?next={reverse('security_center')}",
        )
