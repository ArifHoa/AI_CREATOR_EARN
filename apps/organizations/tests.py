from datetime import timedelta
import re
from unittest.mock import patch

from django.core import mail
from allauth.account.models import EmailAddress
from django.test import TestCase
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.permissions import (
    has_organization_permission,
    is_platform_super_admin,
)
from apps.audit.models import AuditLog

from .models import Organization, OrganizationInvitation, OrganizationMember
from .security import hash_invitation_token


class OrganizationTenantIsolationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="owner",
            email="owner@example.com",
            password="Strong-Test-Password-123",
        )
        self.other = User.objects.create_user(
            username="other",
            email="other@example.com",
            password="Strong-Test-Password-123",
        )
        self.organization = Organization.objects.create(
            name="Alpha Org",
            slug="alpha-org",
            created_by=self.owner,
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=self.owner,
            role=OrganizationMember.Role.OWNER,
        )
        self.other_organization = Organization.objects.create(
            name="Beta Org",
            slug="beta-org",
            created_by=self.other,
        )
        OrganizationMember.objects.create(
            organization=self.other_organization,
            user=self.other,
            role=OrganizationMember.Role.OWNER,
        )

    def test_owner_can_list_only_own_organization(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("organization_list"))
        self.assertContains(response, "Alpha Org")
        self.assertNotContains(response, "Beta Org")

    def test_owner_can_create_organization_and_become_its_owner(self):
        self.client.force_login(self.other)
        response = self.client.post(
            reverse("organization_create"),
            {"name": "New Workspace"},
        )
        self.assertRedirects(response, reverse("organization_list"))
        organization = Organization.objects.get(slug="new-workspace")
        self.assertTrue(
            OrganizationMember.objects.filter(
                organization=organization,
                user=self.other,
                role=OrganizationMember.Role.OWNER,
                is_active=True,
            ).exists()
        )

    def test_viewer_cannot_create_project(self):
        OrganizationMember.objects.filter(
            organization=self.organization,
            user=self.owner,
        ).update(role=OrganizationMember.Role.VIEWER)
        self.client.force_login(self.owner)
        response = self.client.get(reverse("project_create"))
        self.assertRedirects(response, reverse("project_list"))

    def test_role_permissions_are_enforced(self):
        membership = OrganizationMember.objects.get(
            organization=self.organization,
            user=self.owner,
        )
        for role, can_create_project in (
            (OrganizationMember.Role.OWNER, True),
            (OrganizationMember.Role.ADMIN, True),
            (OrganizationMember.Role.MANAGER, True),
            (OrganizationMember.Role.ENGINEER, False),
            (OrganizationMember.Role.REVIEWER, False),
            (OrganizationMember.Role.VIEWER, False),
        ):
            membership.role = role
            membership.save()
            self.assertEqual(
                has_organization_permission(
                    self.owner,
                    self.organization,
                    "project.create",
                ),
                can_create_project,
            )

    def test_platform_super_admin_bypasses_organization_membership(self):
        super_admin = User.objects.create_superuser(
            username="super-admin",
            email="super-admin@example.com",
            password="Strong-Test-Password-123",
        )
        self.assertTrue(is_platform_super_admin(super_admin))
        self.assertTrue(
            has_organization_permission(
                super_admin,
                self.organization,
                "org.manage",
            )
        )

    def test_viewer_sees_read_only_organization_detail_and_cannot_invite(self):
        OrganizationMember.objects.filter(
            organization=self.organization,
            user=self.owner,
        ).update(role=OrganizationMember.Role.VIEWER)
        self.client.force_login(self.owner)

        response = self.client.get(
            reverse("organization_detail", args=[self.organization.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "Organization Settings")
        self.assertNotContains(response, "Send Invitation")

        response = self.client.post(
            reverse("organization_detail", args=[self.organization.id]),
            {
                "action": "invite",
                "email": "new-member@example.com",
                "role": OrganizationMember.Role.VIEWER,
            },
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            OrganizationInvitation.objects.filter(
                organization=self.organization
            ).exists()
        )

    def test_administrator_cannot_change_owner_only_organization_settings(self):
        administrator = User.objects.create_user(
            username="organization-admin",
            email="organization-admin@example.com",
            password="Strong-Test-Password-123",
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=administrator,
            role=OrganizationMember.Role.ADMIN,
        )
        self.client.force_login(administrator)
        response = self.client.post(
            reverse("organization_detail", args=[self.organization.id]),
            {
                "action": "edit",
                "name": "Changed Name",
                "is_active": "on",
            },
        )
        self.assertEqual(response.status_code, 403)
        self.organization.refresh_from_db()
        self.assertEqual(self.organization.name, "Alpha Org")

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    def test_owner_can_send_email_invitation_without_granting_owner_role(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("organization_detail", args=[self.organization.id]),
            {
                "action": "invite",
                "email": "new-member@example.com",
                "role": OrganizationMember.Role.ENGINEER,
            },
        )
        self.assertRedirects(
            response,
            reverse("organization_detail", args=[self.organization.id]),
        )
        invitation = OrganizationInvitation.objects.get(
            organization=self.organization,
            email="new-member@example.com",
        )
        self.assertEqual(invitation.role, OrganizationMember.Role.ENGINEER)
        self.assertEqual(len(mail.outbox), 1)
        raw_token = re.search(
            r"/invitations/([^/]+)/accept/",
            mail.outbox[0].body,
        ).group(1)
        self.assertEqual(invitation.token, hash_invitation_token(raw_token))
        response = self.client.post(
            reverse("organization_detail", args=[self.organization.id]),
            {
                "action": "invite",
                "email": "owner-invite@example.com",
                "role": OrganizationMember.Role.OWNER,
            },
        )
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Select a valid choice")
        self.assertEqual(len(mail.outbox), 1)
        self.assertFalse(
            OrganizationInvitation.objects.filter(
                organization=self.organization,
                role=OrganizationMember.Role.OWNER,
            ).exists()
        )

    def test_failed_invitation_email_does_not_leave_pending_invitation(self):
        self.client.force_login(self.owner)
        url = reverse("organization_detail", args=[self.organization.id])
        with self.assertLogs("apps.organizations.invitations", level="ERROR"):
            with patch(
                "apps.organizations.invitations.send_mail",
                side_effect=OSError("mail service unavailable"),
            ):
                response = self.client.post(
                    url,
                    {
                        "action": "invite",
                        "email": "new-member@example.com",
                        "role": OrganizationMember.Role.VIEWER,
                    },
                    follow=True,
                )
        self.assertContains(response, "The invitation could not be emailed.")
        self.assertFalse(
            OrganizationInvitation.objects.filter(
                organization=self.organization,
                email="new-member@example.com",
            ).exists()
        )

    def test_invitation_acceptance_requires_matching_account_email(self):
        invitation = OrganizationInvitation.objects.create(
            organization=self.organization,
            email="invited@example.com",
            role=OrganizationMember.Role.ENGINEER,
            invited_by=self.owner,
            token=hash_invitation_token("one-time-token"),
            expires_at=timezone.now() + timedelta(days=1),
        )
        self.client.force_login(self.other)
        response = self.client.post(
            reverse("organization_invitation_accept", args=["one-time-token"])
        )
        self.assertEqual(response.status_code, 403)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, OrganizationInvitation.Status.PENDING)
        self.assertFalse(
            OrganizationMember.objects.filter(
                organization=self.organization,
                user=self.other,
            ).exists()
        )

    def test_invitation_acceptance_creates_membership_and_audit_event(self):
        invitee = User.objects.create_user(
            username="invited",
            email="invited@example.com",
            password="Strong-Test-Password-123",
        )
        EmailAddress.objects.create(
            user=invitee,
            email=invitee.email,
            verified=True,
            primary=True,
        )
        invitation = OrganizationInvitation.objects.create(
            organization=self.organization,
            email=invitee.email,
            role=OrganizationMember.Role.ENGINEER,
            invited_by=self.owner,
            token=hash_invitation_token("accept-this-token"),
            expires_at=timezone.now() + timedelta(days=1),
        )
        self.client.force_login(invitee)
        url = reverse("organization_invitation_accept", args=["accept-this-token"])
        self.assertEqual(self.client.get(url).status_code, 200)

        response = self.client.post(url)
        self.assertRedirects(
            response,
            reverse("organization_detail", args=[self.organization.id]),
        )
        membership = OrganizationMember.objects.get(
            organization=self.organization,
            user=invitee,
        )
        self.assertEqual(membership.role, OrganizationMember.Role.ENGINEER)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, OrganizationInvitation.Status.ACCEPTED)
        self.assertTrue(
            AuditLog.objects.filter(
                action="organization.invitation_accepted",
                organization=self.organization,
            ).exists()
        )

    def test_unverified_invitee_cannot_accept_membership(self):
        invitee = User.objects.create_user(
            username="unverified-invitee",
            email="unverified@example.com",
            password="Strong-Test-Password-123",
        )
        invitation = OrganizationInvitation.objects.create(
            organization=self.organization,
            email=invitee.email,
            role=OrganizationMember.Role.VIEWER,
            invited_by=self.owner,
            token=hash_invitation_token("unverified-token"),
            expires_at=timezone.now() + timedelta(days=1),
        )
        self.client.force_login(invitee)
        response = self.client.post(
            reverse("organization_invitation_accept", args=["unverified-token"])
        )
        self.assertEqual(response.status_code, 403)
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, OrganizationInvitation.Status.PENDING)
        self.assertFalse(
            OrganizationMember.objects.filter(
                organization=self.organization,
                user=invitee,
            ).exists()
        )

    def test_expired_invitation_is_not_accepted(self):
        invitation = OrganizationInvitation.objects.create(
            organization=self.organization,
            email=self.owner.email,
            role=OrganizationMember.Role.VIEWER,
            invited_by=self.owner,
            token=hash_invitation_token("expired-token"),
            expires_at=timezone.now() - timedelta(seconds=1),
        )
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("organization_invitation_accept", args=["expired-token"])
        )
        self.assertRedirects(response, reverse("organization_list"))
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, OrganizationInvitation.Status.EXPIRED)

    def test_owner_role_invitation_cannot_grant_owner_privileges(self):
        invitee = User.objects.create_user(
            username="unsafe-invitee",
            email="unsafe-invitee@example.com",
            password="Strong-Test-Password-123",
        )
        EmailAddress.objects.create(
            user=invitee,
            email=invitee.email,
            verified=True,
            primary=True,
        )
        invitation = OrganizationInvitation.objects.create(
            organization=self.organization,
            email=invitee.email,
            role=OrganizationMember.Role.OWNER,
            invited_by=self.owner,
            token=hash_invitation_token("unsafe-owner-token"),
            expires_at=timezone.now() + timedelta(days=1),
        )
        self.client.force_login(invitee)
        response = self.client.post(
            reverse(
                "organization_invitation_accept",
                args=["unsafe-owner-token"],
            )
        )
        self.assertRedirects(response, reverse("organization_list"))
        invitation.refresh_from_db()
        self.assertEqual(invitation.status, OrganizationInvitation.Status.REVOKED)
        self.assertFalse(
            OrganizationMember.objects.filter(
                organization=self.organization,
                user=invitee,
            ).exists()
        )

    def test_duplicate_organization_slug_is_a_form_error(self):
        from .forms import OrganizationForm

        form = OrganizationForm(data={"name": "Alpha Org"})
        self.assertFalse(form.is_valid())
        self.assertIn("name", form.errors)

    def test_bengali_preference_translates_organization_detail(self):
        self.owner.preferred_language = "bn"
        self.owner.save(update_fields=("preferred_language",))
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("organization_detail", args=[self.organization.id])
        )
        self.assertContains(response, "সদস্য")

    def test_inactive_organization_is_not_accessible_to_members(self):
        self.organization.is_active = False
        self.organization.save(update_fields=("is_active",))
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("organization_detail", args=[self.organization.id])
        )
        self.assertEqual(response.status_code, 403)

    def test_member_manager_cannot_assign_another_owner(self):
        member = User.objects.create_user(
            username="engineer",
            email="engineer@example.com",
            password="Strong-Test-Password-123",
        )
        membership = OrganizationMember.objects.create(
            organization=self.organization,
            user=member,
            role=OrganizationMember.Role.ENGINEER,
        )
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("organization_detail", args=[self.organization.id]),
            {
                "action": "assign_role",
                "membership": str(membership.id),
                "role": OrganizationMember.Role.OWNER,
            },
        )
        self.assertRedirects(
            response,
            reverse("organization_detail", args=[self.organization.id]),
        )
        membership.refresh_from_db()
        self.assertEqual(membership.role, OrganizationMember.Role.ENGINEER)

# Create your tests here.
