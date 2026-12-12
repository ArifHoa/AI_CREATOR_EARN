from functools import wraps

from django.core.exceptions import PermissionDenied
from rest_framework.permissions import BasePermission


ORGANIZATION_OWNER = "owner"
ORGANIZATION_ADMIN = "admin"
PROJECT_MANAGER = "manager"
ENGINEER = "engineer"
REVIEWER = "reviewer"
VIEWER = "viewer"
SUPER_ADMIN = "super_admin"

ROLE_OWNER = ORGANIZATION_OWNER
ROLE_ADMIN = ORGANIZATION_ADMIN
ROLE_MANAGER = PROJECT_MANAGER
ROLE_ENGINEER = ENGINEER
ROLE_REVIEWER = REVIEWER
ROLE_VIEWER = VIEWER

PERMISSIONS = {
    "org.manage": {ORGANIZATION_OWNER},
    "org.members.manage": {ORGANIZATION_OWNER, ORGANIZATION_ADMIN},
    "org.members.invite": {ORGANIZATION_OWNER, ORGANIZATION_ADMIN},
    "org.settings.manage": {ORGANIZATION_OWNER},
    "org.resources.manage": {ORGANIZATION_OWNER, ORGANIZATION_ADMIN},
    "org.activity.view": {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
        ENGINEER,
        REVIEWER,
        VIEWER,
    },
    "org.reports.view": {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
        REVIEWER,
        VIEWER,
    },
    "project.create": {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
    },
    "project.manage": {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
    },
    "project.permissions.manage": {ORGANIZATION_OWNER, ORGANIZATION_ADMIN},
    "project.view": {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
        ENGINEER,
        REVIEWER,
        VIEWER,
    },
    "problem.submit": {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
        ENGINEER,
    },
    "problem.assign": {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
    },
    "problem.analyze": {
        ORGANIZATION_OWNER,
        PROJECT_MANAGER,
        ENGINEER,
    },
    "solution.submit": {
        ORGANIZATION_OWNER,
        PROJECT_MANAGER,
        ENGINEER,
    },
    "solution.review": {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
        REVIEWER,
    },
    "testing.run": {
        ORGANIZATION_OWNER,
        PROJECT_MANAGER,
        ENGINEER,
    },
    "testing.view": {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
        ENGINEER,
        REVIEWER,
        VIEWER,
    },
}


def is_platform_super_admin(user):
    if not getattr(user, "is_authenticated", False):
        return False
    return bool(
        getattr(user, "is_superuser", False)
        or getattr(user, "platform_role", "") == "super_admin"
    )


def get_organization_role(user, organization):
    if is_platform_super_admin(user):
        return "super_admin"
    if (
        not organization
        or not organization.is_active
        or not getattr(user, "is_authenticated", False)
    ):
        return None
    membership = organization.memberships.filter(
        user=user,
        is_active=True,
    ).only("role").first()
    return membership.role if membership else None


def has_organization_permission(user, organization, permission):
    if is_platform_super_admin(user):
        return True
    role = get_organization_role(user, organization)
    return role in PERMISSIONS.get(permission, set())


def require_organization_permission(permission, organization_getter):
    def decorator(view_func):
        @wraps(view_func)
        def wrapped(request, *args, **kwargs):
            organization = organization_getter(request, *args, **kwargs)
            if organization is None or not has_organization_permission(
                request.user, organization, permission
            ):
                raise PermissionDenied
            return view_func(request, *args, **kwargs)
        return wrapped
    return decorator


class _OrganizationRolePermission(BasePermission):
    roles = set()

    def has_permission(self, request, view):
        if not request.user or not request.user.is_authenticated:
            return False
        if is_platform_super_admin(request.user):
            return True
        organization_id = getattr(view, "organization_id", None)
        if organization_id is None:
            organization_id = getattr(view, "kwargs", {}).get("organization_id")
        if organization_id is None:
            organization_id = getattr(view, "kwargs", {}).get("org_id")
        if organization_id is not None:
            from apps.organizations.models import Organization
            organization = Organization.objects.filter(id=organization_id).first()
            role = get_organization_role(request.user, organization)
            return role in self.roles
        return False


class IsPlatformSuperAdmin(BasePermission):
    def has_permission(self, request, view):
        return is_platform_super_admin(getattr(request, "user", None))


class IsOrganizationOwner(_OrganizationRolePermission):
    roles = {ORGANIZATION_OWNER}


class IsOrganizationAdministrator(_OrganizationRolePermission):
    roles = {ORGANIZATION_OWNER, ORGANIZATION_ADMIN}


class IsProjectManager(_OrganizationRolePermission):
    roles = {ORGANIZATION_OWNER, ORGANIZATION_ADMIN, PROJECT_MANAGER}


class IsEngineer(_OrganizationRolePermission):
    roles = {ORGANIZATION_OWNER, PROJECT_MANAGER, ENGINEER}


class IsReviewer(_OrganizationRolePermission):
    roles = {ORGANIZATION_OWNER, ORGANIZATION_ADMIN, PROJECT_MANAGER, REVIEWER}


class IsViewer(_OrganizationRolePermission):
    roles = {
        ORGANIZATION_OWNER,
        ORGANIZATION_ADMIN,
        PROJECT_MANAGER,
        ENGINEER,
        REVIEWER,
        VIEWER,
    }
