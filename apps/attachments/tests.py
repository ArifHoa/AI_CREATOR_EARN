import hashlib
import tempfile
from pathlib import Path

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.organizations.models import Organization, OrganizationMember
from apps.attachments.models import Attachment


class AttachmentSecurityTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="attachment-owner",
            email="attachment-owner@example.com",
            password="Strong-Test-Password-123",
        )
        self.organization = Organization.objects.create(
            name="Attachment Org",
            slug="attachment-org",
            created_by=self.owner,
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=self.owner,
            role=OrganizationMember.Role.OWNER,
        )
        self.outsider = User.objects.create_user(
            username="attachment-outsider",
            email="attachment-outsider@example.com",
            password="Strong-Test-Password-123",
        )

    def test_valid_upload_is_hashed_and_private_download_is_tenant_scoped(self):
        content = b'{"authorized": true}'
        with tempfile.TemporaryDirectory() as media_root:
            with override_settings(MEDIA_ROOT=media_root):
                self.client.force_authenticate(self.owner)
                response = self.client.post(
                    reverse("attachment-list"),
                    {
                        "file": SimpleUploadedFile(
                            "evidence.json",
                            content,
                            content_type="application/json",
                        )
                    },
                    format="multipart",
                    HTTP_X_ORGANIZATION_ID=str(self.organization.id),
                )

                self.assertEqual(response.status_code, 201, response.data)
                attachment = Attachment.objects.get(id=response.data["id"])
                self.assertEqual(attachment.sha256, hashlib.sha256(content).hexdigest())
                self.assertTrue(Path(media_root, attachment.file.name).is_file())

                self.client.force_authenticate(self.outsider)
                list_response = self.client.get(reverse("attachment-list"))
                self.assertEqual(list_response.data["count"], 0)
                self.client.force_authenticate(user=None)
                self.client.force_login(self.outsider)
                denied = self.client.get(
                    reverse("secure_attachment", args=[attachment.id])
                )
                self.assertEqual(denied.status_code, 403)

                self.client.logout()
                self.client.force_login(self.owner)
                downloaded = self.client.get(
                    reverse("secure_attachment", args=[attachment.id])
                )
                self.assertEqual(downloaded.status_code, 200)
                self.assertEqual(b"".join(downloaded.streaming_content), content)
                self.assertEqual(downloaded["X-Content-Type-Options"], "nosniff")

    def test_upload_rejects_unsupported_file_types(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("attachment-list"),
            {
                "file": SimpleUploadedFile(
                    "payload.exe",
                    b"not an allowed attachment",
                    content_type="application/octet-stream",
                )
            },
            format="multipart",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Attachment.objects.exists())

    def test_upload_rejects_files_over_the_size_limit(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("attachment-list"),
            {
                "file": SimpleUploadedFile(
                    "large.txt",
                    b"x" * (25 * 1024 * 1024 + 1),
                    content_type="text/plain",
                )
            },
            format="multipart",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Attachment.objects.exists())

