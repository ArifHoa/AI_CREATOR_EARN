from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.translation import gettext as _
from allauth.account.models import EmailAddress

from apps.audit.models import AuditLog
from apps.accounts.permissions import has_organization_permission, is_platform_super_admin

from .forms import OrganizationForm, OrganizationInvitationForm
from .models import Organization, OrganizationInvitation, OrganizationMember
from .invitations import InvitationDeliveryError, send_organization_invitation
from .security import hash_invitation_token


@login_required
def organization_list(request):
    if is_platform_super_admin(request.user):
        organizations = Organization.objects.all()
    else:
        organizations = Organization.objects.filter(
            memberships__user=request.user,
            memberships__is_active=True,
            is_active=True,
        ).distinct()
    return render(
        request,
        "organizations/list.html",
        {"organizations": organizations},
    )


@login_required
@transaction.atomic
def organization_create(request):
    if request.method == "POST":
        form = OrganizationForm(request.POST, request.FILES)
        if form.is_valid():
            organization = form.save(commit=False)
            organization.created_by = request.user
            organization.save()
            OrganizationMember.objects.create(
                organization=organization,
                user=request.user,
                role=OrganizationMember.Role.OWNER,
            )
            AuditLog.objects.create(
                user=request.user,
                organization_id=organization.id,
                action="organization.created",
                object_type="Organization",
                object_id=str(organization.id),
            )
            messages.success(request, _("Organization created successfully."))
            return redirect("organization_list")
    else:
        form = OrganizationForm()
    return render(request, "organizations/create.html", {"form": form})


@login_required
@transaction.atomic
def organization_detail(request, organization_id):
    organization = get_object_or_404(Organization, id=organization_id)
    if not is_platform_super_admin(request.user):
        if not organization.is_active or not organization.memberships.filter(
            user=request.user,
            is_active=True,
        ).exists():
            raise PermissionDenied

    members = organization.memberships.filter(is_active=True).select_related("user")
    activities = AuditLog.objects.filter(
        organization_id=organization.id
    ).order_by("-created_at")[:25]
    invitations = organization.invitations.select_related("invited_by").order_by("-created_at")
    can_manage_organization = has_organization_permission(
        request.user, organization, "org.manage"
    )
    can_manage_members = has_organization_permission(
        request.user, organization, "org.members.manage"
    )
    can_invite_members = has_organization_permission(
        request.user, organization, "org.members.invite"
    )
    assignable_roles = tuple(
        role for role in OrganizationMember.Role.choices
        if role[0] != OrganizationMember.Role.OWNER
    )
    context = {
        "organization": organization,
        "members": members,
        "activities": activities,
        "invitations": invitations,
        "roles": OrganizationMember.Role.choices,
        "assignable_roles": assignable_roles,
        "organization_form": OrganizationForm(instance=organization),
        "invitation_form": OrganizationInvitationForm(),
        "can_manage_organization": can_manage_organization,
        "can_manage_members": can_manage_members,
        "can_invite_members": can_invite_members,
    }

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "edit":
            if not can_manage_organization:
                raise PermissionDenied
            organization_form = OrganizationForm(
                request.POST,
                request.FILES,
                instance=organization,
            )
            if not organization_form.is_valid():
                context["organization_form"] = organization_form
                return render(request, "organizations/detail.html", context)
            organization = organization_form.save(commit=False)
            organization.is_active = request.POST.get("is_active") == "on"
            organization.save()
            AuditLog.objects.create(
                user=request.user,
                organization_id=organization.id,
                action="organization.updated",
                object_type="Organization",
                object_id=str(organization.id),
            )
            messages.success(request, _("Organization settings updated."))
        elif action == "invite":
            if not can_invite_members:
                raise PermissionDenied
            invitation_form = OrganizationInvitationForm(request.POST)
            if not invitation_form.is_valid():
                context["invitation_form"] = invitation_form
                return render(request, "organizations/detail.html", context)
            try:
                send_organization_invitation(
                    organization=organization,
                    email=invitation_form.cleaned_data["email"],
                    role=invitation_form.cleaned_data["role"],
                    invited_by=request.user,
                    request=request,
                )
            except InvitationDeliveryError:
                messages.error(
                    request,
                    _("The invitation could not be emailed. Check email settings and try again."),
                )
                return redirect(
                    "organization_detail",
                    organization_id=organization.id,
                )
            messages.success(request, _("Invitation email sent."))
        elif action == "remove_member":
            if not can_manage_members:
                raise PermissionDenied
            membership = members.filter(id=request.POST.get("membership")).first()
            if membership and membership.role != OrganizationMember.Role.OWNER:
                membership.is_active = False
                membership.save(update_fields=["is_active"])
                AuditLog.objects.create(
                    user=request.user,
                    organization_id=organization.id,
                    action="organization.member_removed",
                    object_type="OrganizationMember",
                    object_id=str(membership.id),
                    metadata={"role": membership.role},
                )
                messages.success(request, _("Member removed."))
        elif action == "assign_role":
            if not can_manage_members:
                raise PermissionDenied
            membership = members.filter(id=request.POST.get("membership")).first()
            role = request.POST.get("role")
            valid_roles = {
                choice[0]
                for choice in OrganizationMember.Role.choices
                if choice[0] != OrganizationMember.Role.OWNER
            }
            if membership and role in valid_roles and membership.role != OrganizationMember.Role.OWNER:
                membership.role = role
                membership.save(update_fields=["role"])
                AuditLog.objects.create(
                    user=request.user,
                    organization_id=organization.id,
                    action="organization.member_role_changed",
                    object_type="OrganizationMember",
                    object_id=str(membership.id),
                    metadata={"role": role},
                )
                messages.success(request, _("Member role updated."))
        return redirect("organization_detail", organization_id=organization.id)

    return render(request, "organizations/detail.html", context)


@login_required
@transaction.atomic
def accept_organization_invitation(request, token):
    invitation = get_object_or_404(
        OrganizationInvitation.objects.select_for_update().select_related("organization"),
        token=hash_invitation_token(token),
    )
    if invitation.status != OrganizationInvitation.Status.PENDING:
        messages.error(request, _("This invitation is no longer available."))
        return redirect("organization_list")
    if (
        invitation.role == OrganizationMember.Role.OWNER
        or not invitation.organization.is_active
    ):
        invitation.status = OrganizationInvitation.Status.REVOKED
        invitation.save(update_fields=("status",))
        messages.error(request, _("This invitation is no longer available."))
        return redirect("organization_list")
    if invitation.expires_at <= timezone.now():
        invitation.status = OrganizationInvitation.Status.EXPIRED
        invitation.save(update_fields=("status",))
        messages.error(request, _("This invitation has expired."))
        return redirect("organization_list")
    if request.user.email.casefold() != invitation.email.casefold():
        raise PermissionDenied
    if not EmailAddress.objects.filter(
        user=request.user,
        email__iexact=invitation.email,
        verified=True,
    ).exists():
        raise PermissionDenied

    if request.method == "POST":
        membership, created = OrganizationMember.objects.get_or_create(
            organization=invitation.organization,
            user=request.user,
            defaults={"role": invitation.role},
        )
        if not created and not membership.is_active:
            membership.role = invitation.role
            membership.is_active = True
            membership.save(update_fields=("role", "is_active"))
        invitation.status = OrganizationInvitation.Status.ACCEPTED
        invitation.save(update_fields=("status",))
        AuditLog.objects.create(
            user=request.user,
            organization=invitation.organization,
            action="organization.invitation_accepted",
            object_type="OrganizationInvitation",
            object_id=str(invitation.id),
        )
        messages.success(
            request,
            _("You joined %(organization)s.") % {
                "organization": invitation.organization.name,
            },
        )
        return redirect(
            "organization_detail",
            organization_id=invitation.organization_id,
        )

    return render(
        request,
        "organizations/accept_invitation.html",
        {"invitation": invitation},
    )
