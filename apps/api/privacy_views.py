import json
import hashlib
import hmac

from django.contrib.auth import logout
from django.http import JsonResponse
from django.utils import timezone
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework import serializers
from rest_framework.response import Response

from apps.accounts.permissions import has_organization_permission
from apps.organizations.models import Organization
from apps.workspace.models import ExecutionBackend, ExecutionJob
from apps.audit.models import AuditLog


class EmptySerializer(serializers.Serializer):
    pass


class AccountDeletionRequestSerializer(serializers.Serializer):
    password = serializers.CharField(write_only=True)


class WorkerHeartbeatRequestSerializer(serializers.Serializer):
    job_id = serializers.UUIDField()
    status = serializers.ChoiceField(
        choices=("running", "succeeded", "failed", "cancelled")
    )
    logs = serializers.CharField(required=False, allow_blank=True)
    result = serializers.JSONField(required=False)


class AccountExportAPIView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = EmptySerializer

    def get(self, request):
        user = request.user
        payload = {
            "exported_at": timezone.now().isoformat(),
            "account": {
                "id": str(user.id),
                "username": user.username,
                "email": user.email,
                "preferred_language": user.preferred_language,
                "phone": user.phone,
            },
            "organizations": [
                {
                    "id": str(member.organization_id),
                    "name": member.organization.name,
                    "role": member.role,
                }
                for member in user.organization_memberships.select_related("organization").all()
            ],
            "login_history": [
                {
                    "ip_address": item.ip_address,
                    "created_at": item.created_at.isoformat(),
                }
                for item in user.login_history.all()[:100]
            ],
        }
        response = JsonResponse(payload)
        response["Content-Disposition"] = 'attachment; filename="gtpsp-account-export.json"'
        return response


class AccountDeletionAPIView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = AccountDeletionRequestSerializer

    def post(self, request):
        password = request.data.get("password", "")
        if not password or not request.user.check_password(password):
            return Response(
                {"error": {"code": "invalid_password", "message": "Password confirmation is required.", "details": {}}},
                status=400,
            )
        request.user.deletion_requested_at = timezone.now()
        request.user.is_suspended = True
        request.user.save(update_fields=["deletion_requested_at", "is_suspended", "is_active"])
        logout(request)
        return Response(
            {"detail": "Account deletion request recorded. A super administrator must complete policy deletion."},
            status=202,
        )


class OrganizationExportAPIView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = EmptySerializer

    def get(self, request, organization_id):
        organization = Organization.objects.filter(id=organization_id).first()
        if organization is None:
            return Response(
                {"error": {"code": "not_found", "message": "Organization not found.", "details": {}}},
                status=404,
            )
        if not has_organization_permission(request.user, organization, "org.manage"):
            return Response(
                {"error": {"code": "permission_denied", "message": "Only organization owners or platform administrators can export organization data.", "details": {}}},
                status=403,
            )
        payload = {
            "exported_at": timezone.now().isoformat(),
            "organization": {
                "id": str(organization.id),
                "name": organization.name,
                "slug": organization.slug,
                "is_active": organization.is_active,
            },
            "members": [
                {
                    "user_id": str(member.user_id),
                    "role": member.role,
                    "is_active": member.is_active,
                    "joined_at": member.joined_at.isoformat(),
                }
                for member in organization.memberships.select_related("user").all()
            ],
            "projects": [
                {"id": str(project.id), "name": project.name, "status": project.status}
                for project in organization.projects.all()
            ],
            "problems": [
                {"id": str(problem.id), "title": problem.title, "status": problem.status}
                for problem in organization.problems.all()
            ],
        }
        return JsonResponse(payload)


class WorkerHeartbeatAPIView(APIView):
    permission_classes = ()
    serializer_class = WorkerHeartbeatRequestSerializer

    def post(self, request):
        worker_id = request.headers.get("X-Worker-ID", "")
        secret = request.headers.get("X-Worker-Secret", "")
        job_id = request.data.get("job_id")
        status_value = request.data.get("status")
        if not worker_id or not secret or status_value not in (
            "running",
            "succeeded",
            "failed",
            "cancelled",
        ):
            return Response(
                {"error": {"code": "invalid_worker_request", "message": "Worker authentication or status is invalid.", "details": {}}},
                status=401,
            )
        backend = ExecutionBackend.objects.filter(
            worker_id=worker_id,
            is_active=True,
            revoked_at__isnull=True,
            organization__is_active=True,
        ).first()
        if backend is None:
            return Response(
                {"error": {"code": "worker_not_registered", "message": "Worker is not registered or has been revoked.", "details": {}}},
                status=401,
            )
        supplied_hash = hashlib.sha256(secret.encode("utf-8")).hexdigest()
        if not hmac.compare_digest(supplied_hash, backend.secret_hash):
            return Response(
                {"error": {"code": "invalid_worker_secret", "message": "Worker secret does not match.", "details": {}}},
                status=401,
            )
        job = ExecutionJob.objects.filter(id=job_id, organization=backend.organization).first()
        if job is None:
            return Response(
                {"error": {"code": "job_not_found", "message": "Execution job was not found for this worker.", "details": {}}},
                status=404,
            )
        job.status = status_value
        if status_value in ("succeeded", "failed", "cancelled"):
            job.completed_at = timezone.now()
        job.logs = request.data.get("logs", job.logs)
        job.result = request.data.get("result", job.result)
        job.save(update_fields=["status", "completed_at", "logs", "result"])
        backend.last_seen_at = timezone.now()
        backend.health_status = "healthy"
        backend.save(update_fields=["last_seen_at", "health_status"])
        AuditLog.objects.create(
            organization=backend.organization,
            action="execution.worker.status",
            object_type="ExecutionJob",
            object_id=str(job.id),
            metadata={"worker_id": worker_id, "status": status_value},
        )
        return Response({"detail": "Worker status recorded.", "status": job.status})
