from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from apps.audit.models import AuditLog
from apps.organizations.models import Organization, OrganizationMember
from apps.accounts.permissions import is_platform_super_admin

from .forms import ProjectForm
from .models import Project


def accessible_organization_ids(user):
    if is_platform_super_admin(user):
        return Organization.objects.values_list("id", flat=True)
    return Organization.objects.filter(
        memberships__user=user,
        memberships__is_active=True,
        is_active=True,
    ).values_list("id", flat=True)


@login_required
def project_list(request):
    projects = Project.objects.filter(
        organization_id__in=accessible_organization_ids(request.user)
    ).select_related("organization", "team")
    return render(request, "projects/list.html", {"projects": projects})


@login_required
def project_create(request):
    if is_platform_super_admin(request.user):
        organizations = Organization.objects.all()
    else:
        memberships = OrganizationMember.objects.filter(
            user=request.user,
            is_active=True,
            role__in=[
                OrganizationMember.Role.OWNER,
                OrganizationMember.Role.ADMIN,
                OrganizationMember.Role.MANAGER,
            ],
        )
        organizations = Organization.objects.filter(
            id__in=memberships.values_list("organization_id", flat=True),
            is_active=True,
        )
    if not organizations.exists():
        messages.error(request, "You do not have permission to create projects.")
        return redirect("project_list")

    organization_id = request.GET.get("organization")
    organization = organizations.filter(id=organization_id).first() if organization_id else organizations.first()
    if organization is None:
        messages.error(request, "The selected organization is not accessible.")
        return redirect("project_list")

    if request.method == "POST":
        form = ProjectForm(request.POST, organization=organization)
        if form.is_valid():
            project = form.save(commit=False)
            project.organization = organization
            project.created_by = request.user
            project.save()
            AuditLog.objects.create(
                user=request.user,
                organization_id=organization.id,
                action="project.created",
                object_type="Project",
                object_id=str(project.id),
            )
            messages.success(request, "Project created successfully.")
            return redirect("project_list")
    else:
        form = ProjectForm(organization=organization)
    return render(
        request,
        "projects/create.html",
        {"form": form, "organizations": organizations, "organization": organization},
    )

# Create your views here.
