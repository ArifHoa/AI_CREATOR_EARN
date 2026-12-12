from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.http import FileResponse
from django.shortcuts import get_object_or_404

from apps.accounts.permissions import is_platform_super_admin
from apps.organizations.models import Organization

from .models import Attachment


@login_required
def secure_attachment(request, attachment_id):
    attachment = get_object_or_404(Attachment, id=attachment_id)
    if not is_platform_super_admin(request.user):
        member = Organization.objects.filter(
            id=attachment.organization_id,
            is_active=True,
            memberships__user=request.user,
            memberships__is_active=True,
        ).exists()
        if not member:
            raise PermissionDenied
    if attachment.malware_status == "blocked":
        raise PermissionDenied
    response = FileResponse(
        attachment.file.open("rb"),
        as_attachment=True,
        filename=attachment.original_name,
    )
    response["X-Content-Type-Options"] = "nosniff"
    response["Content-Security-Policy"] = "default-src 'none'"
    return response
