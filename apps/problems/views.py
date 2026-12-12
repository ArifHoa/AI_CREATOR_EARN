from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from apps.organizations.models import Organization, OrganizationMember
from apps.projects.models import Project
from apps.problem_catalog.models import ProblemCategory, ProblemTemplate

from .models import Problem
from apps.attachments.models import Attachment
from .models import ProblemAttachment
from apps.accounts.permissions import is_platform_super_admin


@login_required
def problem_list(request):
    if is_platform_super_admin(request.user):
        problems = Problem.objects.all()
    else:
        organization_ids = Organization.objects.filter(
            memberships__user=request.user,
            memberships__is_active=True,
            is_active=True,
        ).values_list("id", flat=True)
        problems = Problem.objects.filter(organization_id__in=organization_ids)
    return render(request, "problems/list.html", {"problems": problems})


@login_required
def problem_submit(request):
    if is_platform_super_admin(request.user):
        memberships = OrganizationMember.objects.none()
        organization_ids = Organization.objects.values_list("id", flat=True)
        organizations = Organization.objects.all()
    else:
        memberships = OrganizationMember.objects.filter(
            user=request.user,
            is_active=True,
            organization__is_active=True,
            role__in=[
                OrganizationMember.Role.OWNER,
                OrganizationMember.Role.ADMIN,
                OrganizationMember.Role.MANAGER,
                OrganizationMember.Role.ENGINEER,
            ],
        ).select_related("organization")
        organization_ids = memberships.values_list("organization_id", flat=True)
        organizations = Organization.objects.filter(id__in=organization_ids)
    projects = Project.objects.filter(
        organization_id__in=organization_ids,
    ).select_related("organization")
    categories = ProblemCategory.objects.all()
    templates = ProblemTemplate.objects.filter(is_active=True).select_related("category")

    if request.method == "POST":
        selected_template_id = request.POST.get("template")
        template = templates.filter(id=selected_template_id).first() if selected_template_id else None
        organization = organizations.filter(id=request.POST.get("organization")).first()
        project = projects.filter(id=request.POST.get("project")).first()
        category = categories.filter(id=request.POST.get("category")).first()
        title = request.POST.get("title", "").strip()
        description = request.POST.get("description", "").strip()
        if not all((organization, project, category, title, description)):
            messages.error(request, "Please complete all required submission fields.")
        elif project.organization_id != organization.id:
            raise PermissionDenied
        else:
            problem = Problem.objects.create(
                organization=organization,
                project=project,
                template=template,
                category=category,
                title=title,
                description=description,
                symptoms=request.POST.get("symptoms", "").strip(),
                expected_result=request.POST.get("expected_result", "").strip(),
                repository_url=request.POST.get("repository_url", "").strip(),
                api_endpoint=request.POST.get("api_endpoint", "").strip(),
                priority=request.POST.get("priority", Problem.Priority.MEDIUM),
                status=Problem.Status.SUBMITTED,
                created_by=request.user,
            )
            for uploaded in request.FILES.getlist("files"):
                if uploaded.size > 25 * 1024 * 1024:
                    messages.warning(request, f"{uploaded.name} exceeds the 25 MB upload limit.")
                    continue
                allowed_types = {
                    "text/plain", "application/json", "text/csv",
                    "application/zip", "application/x-zip-compressed",
                    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                }
                content_type = getattr(uploaded, "content_type", "")
                if content_type and content_type not in allowed_types:
                    messages.warning(request, f"{uploaded.name} has an unsupported file type.")
                    continue
                allowed_extensions = {".txt", ".csv", ".json", ".zip", ".xlsx"}
                extension = "." + uploaded.name.rsplit(".", 1)[-1].lower() if "." in uploaded.name else ""
                if extension not in allowed_extensions:
                    messages.warning(request, f"{uploaded.name} has an unsupported file extension.")
                    continue
                attachment = Attachment.objects.create(
                    organization_id=organization.id,
                    uploaded_by=request.user,
                    file=uploaded,
                    original_name=uploaded.name,
                    content_type=content_type,
                    size=uploaded.size,
                    malware_status="pending",
                )
                ProblemAttachment.objects.create(
                    problem=problem,
                    attachment=attachment,
                )
            messages.success(request, "Problem submitted successfully.")
            return redirect("problem_list")
    return render(
        request,
        "problems/submit.html",
        {
            "organizations": organizations,
            "projects": projects,
            "categories": categories,
            "templates": templates,
        },
    )


@login_required
def problem_detail(request, problem_id):
    if is_platform_super_admin(request.user):
        organization_ids = Organization.objects.values_list("id", flat=True)
    else:
        organization_ids = Organization.objects.filter(
            memberships__user=request.user,
            memberships__is_active=True,
            is_active=True,
        ).values_list("id", flat=True)
    problem = get_object_or_404(
        Problem,
        id=problem_id,
        organization_id__in=organization_ids,
    )
    return render(request, "problems/detail.html", {"problem": problem})

# Create your views here.
