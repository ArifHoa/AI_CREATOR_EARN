from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import redirect, render

from apps.accounts.permissions import has_organization_permission, is_platform_super_admin
from apps.organizations.models import Organization

from .models import Team


def accessible_org_ids(user):
    if is_platform_super_admin(user):
        return Organization.objects.values_list("id", flat=True)
    return Organization.objects.filter(
        memberships__user=user,
        memberships__is_active=True,
        is_active=True,
    ).values_list("id", flat=True)


@login_required
def team_list(request):
    organizations = Organization.objects.filter(id__in=accessible_org_ids(request.user))
    organization_id = request.GET.get("organization")
    organization = organizations.filter(id=organization_id).first() if organization_id else organizations.first()
    teams = Team.objects.filter(organization_id__in=accessible_org_ids(request.user))
    if organization:
        teams = teams.filter(organization=organization)
    if request.method == "POST":
        if not organization or not has_organization_permission(request.user, organization, "org.resources.manage"):
            raise PermissionDenied
        name = request.POST.get("name", "").strip()
        description = request.POST.get("description", "").strip()
        if name:
            Team.objects.get_or_create(
                organization=organization,
                name=name,
                defaults={"description": description},
            )
            messages.success(request, "Team saved.")
        else:
            messages.error(request, "Team name is required.")
        return redirect(f"{request.path}?organization={organization.id}")
    return render(
        request,
        "teams/list.html",
        {"organizations": organizations, "organization": organization, "teams": teams},
    )
