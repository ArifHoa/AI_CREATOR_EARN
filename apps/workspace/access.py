from django.db.models import Q

from apps.accounts.permissions import (
    has_organization_permission,
    is_platform_super_admin,
)
from apps.organizations.models import OrganizationMember
from apps.teams.models import TeamMembership

from .models import SolutionAccessGrant


def _user_has_grant(user, solution, permission=None):
    if not OrganizationMember.objects.filter(
        organization_id=solution.organization_id,
        user=user,
        is_active=True,
    ).exists():
        return False
    grants = SolutionAccessGrant.objects.filter(
        solution=solution,
        is_active=True,
    )
    if permission:
        grants = grants.filter(permission=permission)
    return grants.filter(
        Q(user=user)
        | Q(
            team__memberships__user=user,
            team__memberships__is_active=True,
        )
    ).exists()


def can_view_solution(user, solution):
    if not getattr(user, "is_authenticated", False):
        return False
    if is_platform_super_admin(user) or solution.created_by_id == user.pk:
        return True
    return (
        has_organization_permission(user, solution.organization, "project.view")
        or _user_has_grant(user, solution)
    )


def can_edit_solution(user, solution):
    if not getattr(user, "is_authenticated", False):
        return False
    if solution.created_by_id == user.pk:
        return True
    return _user_has_grant(
        user,
        solution,
        SolutionAccessGrant.Permission.EDIT,
    )


def can_review_solution(user, solution):
    if not getattr(user, "is_authenticated", False):
        return False
    if not has_organization_permission(
        user,
        solution.organization,
        "solution.review",
    ):
        return False

    assigned_reviewers = SolutionAccessGrant.objects.filter(
        solution=solution,
        permission=SolutionAccessGrant.Permission.REVIEW,
        is_active=True,
    )
    if not assigned_reviewers.exists():
        return True
    if solution.created_by_id == user.pk:
        return True
    return _user_has_grant(
        user,
        solution,
        SolutionAccessGrant.Permission.REVIEW,
    )


def can_manage_solution_access(user, solution, team=None):
    if not getattr(user, "is_authenticated", False):
        return False
    if solution.created_by_id == user.pk:
        return True
    if has_organization_permission(
        user,
        solution.organization,
        "project.permissions.manage",
    ):
        return True
    if team is None or solution.project.team_id != team.pk:
        return False
    return OrganizationMember.objects.filter(
        organization=solution.organization,
        user=user,
        is_active=True,
    ).exists() and TeamMembership.objects.filter(
        team=team,
        user=user,
        role=TeamMembership.Role.LEADER,
        is_active=True,
    ).exists()
