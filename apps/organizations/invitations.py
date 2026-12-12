import logging
import secrets
import smtplib
from datetime import timedelta

from django.conf import settings
from django.core.mail import send_mail
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.translation import gettext as _

from apps.audit.models import AuditLog

from .models import Organization, OrganizationInvitation, OrganizationMember
from .security import hash_invitation_token


logger = logging.getLogger(__name__)


class InvitationDeliveryError(Exception):
    pass


def send_organization_invitation(
    *,
    organization: Organization,
    email: str,
    role: str,
    invited_by,
    request,
) -> OrganizationInvitation:
    raw_token = secrets.token_urlsafe(48)
    invitation_url = request.build_absolute_uri(
        reverse("organization_invitation_accept", args=[raw_token])
    )

    try:
        with transaction.atomic():
            invitation = OrganizationInvitation.objects.create(
                organization=organization,
                email=email,
                role=role,
                invited_by=invited_by,
                token=hash_invitation_token(raw_token),
                expires_at=timezone.now() + timedelta(days=7),
            )
            sent_count = send_mail(
                _("Invitation to join %(organization)s") % {
                    "organization": organization.name,
                },
                _("You have been invited to join %(organization)s. Accept the invitation within seven days: %(url)s") % {
                    "organization": organization.name,
                    "url": invitation_url,
                },
                settings.DEFAULT_FROM_EMAIL,
                [email],
                fail_silently=False,
            )
            if sent_count != 1:
                raise InvitationDeliveryError
            AuditLog.objects.create(
                user=invited_by,
                organization=organization,
                action="organization.member_invited",
                object_type="OrganizationInvitation",
                object_id=str(invitation.id),
                metadata={"email": email, "role": role},
            )
    except (InvitationDeliveryError, OSError, smtplib.SMTPException) as exc:
        logger.exception(
            "Failed to deliver organization invitation",
            extra={"organization_id": str(organization.id)},
        )
        raise InvitationDeliveryError from exc
    return invitation
