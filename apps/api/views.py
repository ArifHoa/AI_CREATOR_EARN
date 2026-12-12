import uuid
import hashlib
import logging
import os
import smtplib

from allauth.account.models import EmailAddress
from allauth.account.forms import ConfirmEmailVerificationCodeForm
from allauth.account.internal.flows.email_verification_by_code import (
    EMAIL_VERIFICATION_CODE_SESSION_KEY,
    EmailVerificationProcess,
)
from django.contrib.auth import login, logout
from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import transaction
from django.db.models import Q, Sum
from django.utils.text import slugify
from rest_framework import serializers, status, viewsets
from rest_framework.decorators import action
from rest_framework.exceptions import APIException, PermissionDenied
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView

from apps.accounts.permissions import (
    has_organization_permission,
    is_platform_super_admin,
)
from apps.accounts.security import redact_secrets
from apps.ai_engine.models import AIProviderConfig, AIUsageRecord, ProblemAnalysis
from apps.attachments.models import Attachment
from apps.audit.models import AuditLog
from apps.organizations.models import Organization, OrganizationMember
from apps.organizations.invitations import (
    InvitationDeliveryError,
    send_organization_invitation,
)
from apps.problem_catalog.models import ProblemCategory, ProblemTemplate
from apps.problems.models import Problem, ProblemAttachment, ProblemSource
from apps.projects.models import Project
from apps.teams.models import Team
from apps.workspace.models import (
    Comment,
    ExecutionJob,
    Notification,
    PlatformReport,
    Review,
    Solution,
    SolutionFile,
    SolutionVersion,
    Subscription,
    TestCase,
    TestResult,
    TestRun,
    TestSuite,
    UsageRecord,
    CodeWorkspace,
    WorkspaceFile,
)

from .serializers import (
    AIProviderConfigSerializer,
    AIUsageRecordSerializer,
    AttachmentSerializer,
    CodeWorkspaceSerializer,
    CommentSerializer,
    ExecutionJobSerializer,
    LoginSerializer,
    NotificationSerializer,
    OrganizationInvitationRequestSerializer,
    OrganizationMemberSerializer,
    OrganizationSerializer,
    ProblemAnalysisSerializer,
    ProblemAttachmentSerializer,
    ProblemCategorySerializer,
    ProblemSerializer,
    ProblemSourceSerializer,
    ProblemTemplateSerializer,
    ProjectSerializer,
    RegisterSerializer,
    ReportSerializer,
    ReviewSerializer,
    SolutionFileSerializer,
    SolutionSerializer,
    SolutionVersionSerializer,
    SubscriptionSerializer,
    TeamSerializer,
    TestCaseSerializer,
    TestResultSerializer,
    TestRunSerializer,
    TestSuiteSerializer,
    UsageRecordSerializer,
    UserSerializer,
    VerifyRegistrationEmailSerializer,
    WorkspaceFileSerializer,
    LogoutSerializer,
    DataAnalysisRequestSerializer,
    SecurityRequestSerializer,
)


logger = logging.getLogger(__name__)


class RegistrationEmailUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Registration could not send a verification email. Please retry."
    default_code = "registration_email_unavailable"


class InvitationEmailUnavailable(APIException):
    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    default_detail = "Invitation email could not be sent. Please retry."
    default_code = "invitation_email_unavailable"


def audit(request, action_name, object_type, object_id="", organization=None, metadata=None):
    safe_metadata = {}
    for key, value in (metadata or {}).items():
        safe_metadata[str(key)] = (
            redact_secrets(value)
            if isinstance(value, str)
            else value
        )
    AuditLog.objects.create(
        user=request.user if getattr(request, "user", None) and request.user.is_authenticated else None,
        organization=organization,
        action=action_name,
        object_type=object_type,
        object_id=str(object_id),
        metadata=safe_metadata,
        ip_address=request.META.get("REMOTE_ADDR"),
    )


def accessible_organizations(user):
    if is_platform_super_admin(user):
        return Organization.objects.all()
    return Organization.objects.filter(
        memberships__user=user,
        memberships__is_active=True,
        is_active=True,
    ).distinct()


def request_organization(request):
    organization_id = (
        request.headers.get("X-Organization-ID")
        or request.query_params.get("organization")
    )
    if not organization_id:
        return None
    try:
        uuid.UUID(str(organization_id))
    except (ValueError, AttributeError):
        return None
    return accessible_organizations(request.user).filter(id=organization_id).first()


class TenantAuditMixin:
    def get_queryset(self):
        return self._tenant_queryset(super().get_queryset())

    def _tenant_queryset(self, queryset):
        organization = request_organization(self.request)
        field_names = {field.name for field in queryset.model._meta.get_fields()}
        has_direct_org = "organization" in field_names
        if not has_direct_org and "organization_id" in field_names:
            if organization is not None:
                return queryset.filter(organization_id=organization.id)
            if not is_platform_super_admin(self.request.user):
                return queryset.filter(
                    organization_id__in=accessible_organizations(
                        self.request.user
                    ).values_list("id", flat=True)
                )
            return queryset
        if not has_direct_org:
            if queryset.model is SolutionVersion:
                relation = "solution__organization"
            elif queryset.model is TestSuite:
                relation = "solution__organization"
            elif queryset.model is TestCase:
                relation = "suite__solution__organization"
            elif queryset.model is TestRun:
                relation = "suite__solution__organization"
            elif queryset.model is TestResult:
                relation = "run__suite__solution__organization"
            else:
                relation = None
            if relation:
                if organization is not None:
                    return queryset.filter(**{f"{relation}": organization})
                if not is_platform_super_admin(self.request.user):
                    return queryset.filter(
                        **{f"{relation}__in": accessible_organizations(self.request.user)}
                    )
                return queryset
        if organization is not None:
            queryset = queryset.filter(organization=organization)
        elif not is_platform_super_admin(self.request.user):
            queryset = queryset.filter(
                organization__in=accessible_organizations(self.request.user)
            )
        return queryset

    def perform_create(self, serializer):
        organization = request_organization(self.request)
        if organization is None:
            raise serializers.ValidationError({
                "organization": "Select an accessible organization using X-Organization-ID or organization query parameter."
            })
        model_fields = {field.name for field in serializer.Meta.model._meta.get_fields()}
        extra = {}
        if "organization" in model_fields:
            extra["organization"] = organization
        if "created_by" in model_fields:
            extra["created_by"] = self.request.user
        if "reviewer" in model_fields:
            extra["reviewer"] = self.request.user
        if "updated_by" in model_fields:
            extra["updated_by"] = self.request.user
        instance = serializer.save(**extra)
        audit(
            self.request,
            f"{self.basename}.created",
            instance.__class__.__name__,
            instance.id,
            organization,
        )

    def perform_update(self, serializer):
        organization = getattr(serializer.instance, "organization", None)
        instance = serializer.save()
        audit(
            self.request,
            f"{self.basename}.updated",
            instance.__class__.__name__,
            instance.id,
            organization,
        )

    def perform_destroy(self, instance):
        organization = getattr(instance, "organization", None)
        audit(
            self.request,
            f"{self.basename}.deleted",
            instance.__class__.__name__,
            instance.id,
            organization,
        )
        instance.delete()


class AuthAPIView(APIView):
    permission_classes = (AllowAny,)


class RegisterAPIView(AuthAPIView):
    serializer_class = RegisterSerializer

    def post(self, request):
        serializer = RegisterSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            with transaction.atomic():
                user = serializer.save()
                email_address = EmailAddress.objects.create(
                    user=user,
                    email=user.email,
                    primary=True,
                    verified=False,
                )
                verification = EmailVerificationProcess.initiate(
                    request=request,
                    user=user,
                    email=user.email,
                )
                if not verification.did_send:
                    raise RegistrationEmailUnavailable()
                audit(request, "auth.registered", "User", user.id)
        except (OSError, smtplib.SMTPException) as exc:
            logger.exception("Could not send API account verification email")
            raise RegistrationEmailUnavailable() from exc
        return Response(
            {
                "detail": "Registration created. Submit the email verification code before logging in.",
                "user": UserSerializer(user).data,
            },
            status=status.HTTP_202_ACCEPTED,
        )


class VerifyRegistrationEmailAPIView(AuthAPIView):
    serializer_class = VerifyRegistrationEmailSerializer

    def post(self, request):
        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        process = EmailVerificationProcess.resume(request)
        if not process or not process.user:
            raise serializers.ValidationError(
                {"code": "No pending email verification was found."}
            )

        form = ConfirmEmailVerificationCodeForm(
            data={"code": serializer.validated_data["code"]},
            code=process.code,
            user=process.user,
            email=process.email,
        )
        if not form.is_valid():
            attempts_left = process.record_invalid_attempt()
            if not attempts_left:
                request.session.pop(EMAIL_VERIFICATION_CODE_SESSION_KEY, None)
            raise serializers.ValidationError(form.errors)

        process.finish()
        return Response(
            {"detail": "Email verified. You can now log in."},
            status=status.HTTP_200_OK,
        )


class OrganizationInvitationAPIView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = OrganizationInvitationRequestSerializer

    def post(self, request):
        organization = request_organization(request)
        if organization is None:
            raise serializers.ValidationError(
                {"organization": "Select an accessible organization."}
            )
        if not has_organization_permission(
            request.user,
            organization,
            "org.members.invite",
        ):
            raise PermissionDenied("You cannot invite members to this organization.")

        serializer = self.serializer_class(data=request.data)
        serializer.is_valid(raise_exception=True)
        try:
            invitation = send_organization_invitation(
                organization=organization,
                email=serializer.validated_data["email"],
                role=serializer.validated_data["role"],
                invited_by=request.user,
                request=request,
            )
        except InvitationDeliveryError as exc:
            raise InvitationEmailUnavailable() from exc
        return Response(
            {
                "detail": "Invitation email sent.",
                "invitation": {
                    "id": invitation.id,
                    "email": invitation.email,
                    "role": invitation.role,
                    "expires_at": invitation.expires_at,
                },
            },
            status=status.HTTP_202_ACCEPTED,
        )


class LoginAPIView(AuthAPIView):
    serializer_class = LoginSerializer

    def post(self, request):
        serializer = LoginSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.validated_data["user"]
        login(request, user)
        audit(request, "auth.login", "User", user.id)
        return Response({"detail": "Login successful.", "user": UserSerializer(user).data})


class LogoutAPIView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = LogoutSerializer

    def post(self, request):
        audit(request, "auth.logout", "User", request.user.id)
        logout(request)
        return Response(status=status.HTTP_204_NO_CONTENT)


class MeAPIView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = UserSerializer

    def get(self, request):
        return Response(UserSerializer(request.user).data)

    def patch(self, request):
        serializer = UserSerializer(request.user, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        audit(request, "auth.profile.updated", "User", user.id)
        return Response(UserSerializer(user).data)


class OrganizationViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    serializer_class = OrganizationSerializer
    permission_classes = (IsAuthenticated,)
    queryset = Organization.objects.all()

    def get_queryset(self):
        if getattr(self, "swagger_fake_view", False):
            return Organization.objects.none()
        return accessible_organizations(self.request.user)

    def perform_create(self, serializer):
        organization = serializer.save(created_by=self.request.user)
        OrganizationMember.objects.create(
            organization=organization,
            user=self.request.user,
            role=OrganizationMember.Role.OWNER,
        )
        audit(
            self.request,
            "organization.created",
            "Organization",
            organization.id,
            organization,
        )

    def perform_update(self, serializer):
        organization = serializer.instance
        if not has_organization_permission(
            self.request.user,
            organization,
            "org.manage",
        ):
            raise PermissionDenied("You cannot manage this organization.")
        instance = serializer.save()
        audit(
            self.request,
            "organization.updated",
            "Organization",
            instance.id,
            organization,
        )

    def perform_destroy(self, instance):
        if not has_organization_permission(
            self.request.user,
            instance,
            "org.manage",
        ):
            raise PermissionDenied("You cannot manage this organization.")
        instance.is_active = False
        instance.save(update_fields=("is_active", "updated_at"))
        audit(
            self.request,
            "organization.deactivated",
            "Organization",
            instance.id,
            instance,
        )


class OrganizationMemberViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = OrganizationMember.objects.select_related("organization", "user")
    serializer_class = OrganizationMemberSerializer
    permission_classes = (IsAuthenticated,)

    def perform_create(self, serializer):
        raise PermissionDenied(
            "Memberships are created by accepting an organization invitation."
        )


class TeamViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = Team.objects.select_related("organization")
    serializer_class = TeamSerializer
    permission_classes = (IsAuthenticated,)
    filterset_fields = ("organization", "name")
    search_fields = ("name", "description")


class ProjectViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = Project.objects.select_related("organization", "team")
    serializer_class = ProjectSerializer
    permission_classes = (IsAuthenticated,)
    filterset_fields = ("organization", "team", "status")
    search_fields = ("name", "description")

    def perform_create(self, serializer):
        organization = request_organization(self.request)
        if organization is None:
            raise serializers.ValidationError({"organization": "Organization is required."})
        if not has_organization_permission(
            self.request.user,
            organization,
            "project.create",
        ):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You cannot create projects.")
        project = serializer.save(organization=organization, created_by=self.request.user)
        audit(
            self.request,
            "project.created",
            "Project",
            project.id,
            organization,
        )


class ReadOnlyTenantViewSet(TenantAuditMixin, viewsets.ReadOnlyModelViewSet):
    permission_classes = (IsAuthenticated,)


class ProblemCategoryViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ProblemCategory.objects.all()
    serializer_class = ProblemCategorySerializer
    permission_classes = (IsAuthenticated,)
    search_fields = ("name", "description")


class ProblemTemplateViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = ProblemTemplate.objects.filter(is_active=True).select_related("category")
    serializer_class = ProblemTemplateSerializer
    permission_classes = (IsAuthenticated,)
    filterset_fields = ("category", "solution_type", "complexity", "risk_level")
    search_fields = ("title", "explanation", "required_technologies")


class ProblemViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = Problem.objects.select_related("organization", "project", "category", "template")
    serializer_class = ProblemSerializer
    permission_classes = (IsAuthenticated,)
    filterset_fields = ("organization", "project", "category", "priority", "status")
    search_fields = ("title", "description", "symptoms")

    def perform_create(self, serializer):
        organization = request_organization(self.request)
        if organization is None:
            raise serializers.ValidationError({"organization": "Organization is required."})
        project = serializer.validated_data.get("project")
        if project and project.organization_id != organization.id:
            raise serializers.ValidationError({
                "project": "Project belongs to a different organization."
            })
        if not has_organization_permission(
            self.request.user,
            organization,
            "problem.submit",
        ):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You cannot submit problems.")
        problem = serializer.save(
            organization=organization,
            created_by=self.request.user,
            status=Problem.Status.SUBMITTED,
        )
        audit(
            self.request,
            "problem.submitted",
            "Problem",
            problem.id,
            organization,
        )


class AttachmentViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = Attachment.objects.order_by("created_at", "id")
    serializer_class = AttachmentSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        ids = [str(value) for value in accessible_organizations(self.request.user).values_list("id", flat=True)]
        return super().get_queryset().filter(organization_id__in=ids)

    def perform_create(self, serializer):
        organization = request_organization(self.request)
        if organization is None:
            raise serializers.ValidationError({"organization": "Organization is required."})
        upload = serializer.validated_data.get("file")
        if upload and upload.size > 25 * 1024 * 1024:
            raise serializers.ValidationError({"file": "Maximum file size is 25 MB."})
        allowed_types = {
            "text/plain",
            "application/json",
            "text/csv",
            "application/zip",
            "application/x-zip-compressed",
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        }
        allowed_extensions = {".txt", ".csv", ".json", ".zip", ".xlsx"}
        content_type = getattr(upload, "content_type", "")
        extension = os.path.splitext(getattr(upload, "name", ""))[1].lower()
        if content_type not in allowed_types or extension not in allowed_extensions:
            raise serializers.ValidationError({
                "file": "Unsupported file type or extension.",
            })
        digest = hashlib.sha256(upload.read()).hexdigest()
        upload.seek(0)
        instance = serializer.save(
            organization_id=organization.id,
            uploaded_by=self.request.user,
            original_name=getattr(upload, "name", ""),
            content_type=getattr(upload, "content_type", ""),
            size=getattr(upload, "size", 0),
            sha256=digest,
            malware_status="pending",
        )
        audit(
            self.request,
            "attachment.uploaded",
            "Attachment",
            instance.id,
            organization,
        )


class AIProviderViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = AIProviderConfig.objects.all()
    serializer_class = AIProviderConfigSerializer
    permission_classes = (IsAuthenticated,)


class AIAnalysisViewSet(TenantAuditMixin, viewsets.ReadOnlyModelViewSet):
    queryset = ProblemAnalysis.objects.select_related("organization", "problem", "provider_config")
    serializer_class = ProblemAnalysisSerializer
    permission_classes = (IsAuthenticated,)

    @action(detail=False, methods=["post"], url_path="submit")
    def submit(self, request):
        organization = request_organization(request)
        if organization is None:
            raise serializers.ValidationError({"organization": "Organization is required."})
        problem_id = request.data.get("problem")
        problem = Problem.objects.filter(
            id=problem_id,
            organization=organization,
        ).first()
        if problem is None:
            return Response(
                {"detail": "Problem was not found in this organization."},
                status=status.HTTP_404_NOT_FOUND,
            )
        if not has_organization_permission(request.user, organization, "problem.analyze"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You cannot start problem analysis.")
        analysis = ProblemAnalysis.objects.create(
            organization=organization,
            problem=problem,
            status=ProblemAnalysis.Status.PENDING,
            created_by=request.user,
        )
        from .tasks import submit_ai_analysis
        try:
            submit_ai_analysis.delay(str(analysis.id))
        except Exception:
            pass
        audit(request, "ai.analysis.submitted", "ProblemAnalysis", analysis.id, organization)
        return Response(
            ProblemAnalysisSerializer(analysis).data,
            status=status.HTTP_202_ACCEPTED,
        )


class AIUsageViewSet(TenantAuditMixin, viewsets.ReadOnlyModelViewSet):
    queryset = AIUsageRecord.objects.select_related("organization", "provider_config")
    serializer_class = AIUsageRecordSerializer
    permission_classes = (IsAuthenticated,)


class SolutionViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = Solution.objects.select_related("organization", "project", "problem")
    serializer_class = SolutionSerializer
    permission_classes = (IsAuthenticated,)


class SolutionVersionViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = SolutionVersion.objects.select_related("solution").order_by(
        "solution_id",
        "version_number",
    )
    serializer_class = SolutionVersionSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return super().get_queryset().filter(
            solution__organization__in=accessible_organizations(self.request.user)
        )


class SolutionFileViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = SolutionFile.objects.select_related("organization", "solution", "version")
    serializer_class = SolutionFileSerializer
    permission_classes = (IsAuthenticated,)


class CodeWorkspaceViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = CodeWorkspace.objects.select_related("organization", "solution")
    serializer_class = CodeWorkspaceSerializer
    permission_classes = (IsAuthenticated,)


class WorkspaceFileViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = WorkspaceFile.objects.select_related("organization", "workspace")
    serializer_class = WorkspaceFileSerializer
    permission_classes = (IsAuthenticated,)


class ExecutionViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = ExecutionJob.objects.select_related("organization", "solution")
    serializer_class = ExecutionJobSerializer
    permission_classes = (IsAuthenticated,)

    def perform_create(self, serializer):
        organization = request_organization(self.request)
        if organization is None:
            raise serializers.ValidationError({"organization": "Organization is required."})
        if not has_organization_permission(
            self.request.user,
            organization,
            "testing.run",
        ):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You cannot submit execution jobs.")
        job = serializer.save(
            organization=organization,
            created_by=self.request.user,
        )
        try:
            from .tasks import submit_execution_job
            submit_execution_job.delay(str(job.id))
        except Exception:
            job.status = "queued"
            job.save(update_fields=["status"])
        audit(self.request, "execution.submitted", "ExecutionJob", job.id, organization)

    @action(detail=True, methods=["post"])
    def cancel(self, request, pk=None):
        job = self.get_object()
        if job.status in ("succeeded", "failed", "cancelled"):
            raise serializers.ValidationError({"status": "A terminal execution job cannot be cancelled."})
        job.status = "cancelled"
        job.save(update_fields=["status", "completed_at"])
        audit(request, "execution.cancelled", "ExecutionJob", job.id, job.organization)
        return Response(ExecutionJobSerializer(job).data)


class TestSuiteViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = TestSuite.objects.select_related("solution")
    serializer_class = TestSuiteSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return super().get_queryset().filter(
            solution__organization__in=accessible_organizations(self.request.user)
        )


class TestCaseViewSet(viewsets.ModelViewSet):
    queryset = TestCase.objects.select_related("suite")
    serializer_class = TestCaseSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return self.queryset.filter(
            suite__solution__organization__in=accessible_organizations(self.request.user)
        )


class TestRunViewSet(viewsets.ModelViewSet):
    queryset = TestRun.objects.select_related("suite", "job")
    serializer_class = TestRunSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return self.queryset.filter(
            suite__solution__organization__in=accessible_organizations(self.request.user)
        )


class TestResultViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = TestResult.objects.select_related("run", "case").order_by(
        "created_at",
        "id",
    )
    serializer_class = TestResultSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return self.queryset.filter(
            run__suite__solution__organization__in=accessible_organizations(self.request.user)
        )


class ReviewViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = Review.objects.select_related("organization", "solution", "reviewer")
    serializer_class = ReviewSerializer
    permission_classes = (IsAuthenticated,)

    def perform_create(self, serializer):
        organization = request_organization(self.request)
        if organization is None:
            raise serializers.ValidationError({"organization": "Organization is required."})
        if not has_organization_permission(self.request.user, organization, "solution.review"):
            from rest_framework.exceptions import PermissionDenied
            raise PermissionDenied("You cannot review solutions.")
        review = serializer.save(
            organization=organization,
            reviewer=self.request.user,
        )
        audit(
            self.request,
            "solution.reviewed",
            "Review",
            review.id,
            organization,
            {"decision": review.decision},
        )


class ReportViewSet(TenantAuditMixin, viewsets.ModelViewSet):
    queryset = PlatformReport.objects.select_related("organization", "project")
    serializer_class = ReportSerializer
    permission_classes = (IsAuthenticated,)


class NotificationViewSet(TenantAuditMixin, viewsets.ReadOnlyModelViewSet):
    queryset = Notification.objects.select_related("organization")
    serializer_class = NotificationSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return super().get_queryset().filter(recipient=self.request.user)

    @action(detail=True, methods=["post"])
    def read(self, request, pk=None):
        notification = self.get_object()
        notification.is_read = True
        notification.save(update_fields=["is_read"])
        return Response(NotificationSerializer(notification).data)


class BillingViewSet(viewsets.ReadOnlyModelViewSet):
    queryset = Subscription.objects.select_related("organization")
    serializer_class = SubscriptionSerializer
    permission_classes = (IsAuthenticated,)

    def get_queryset(self):
        return self.queryset.filter(
            organization__in=accessible_organizations(self.request.user)
        )


class UsageAPIView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = UsageRecordSerializer

    def get(self, request):
        organization = request_organization(request)
        if organization is None:
            return Response(
                UsageRecord.objects.filter(
                    organization__in=accessible_organizations(request.user)
                ).values("kind").annotate(quantity_total=Sum("quantity")),
            )
        return Response(
            UsageRecord.objects.filter(organization=organization).values("kind").annotate(
                quantity_total=Sum("quantity")
            )
        )


class DataAnalysisAPIView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = DataAnalysisRequestSerializer
    throttle_scope = "user"

    def post(self, request):
        organization = request_organization(request)
        if organization is None:
            return Response(
                {"error": {"code": "organization_required", "message": "Organization is required.", "details": {}}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        dataset_name = request.data.get("dataset_name", "").strip()
        if not dataset_name:
            return Response(
                {"error": {"code": "validation_error", "message": "dataset_name is required.", "details": {}}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        try:
            from .tasks import submit_data_analysis
            submit_data_analysis.delay(
                str(organization.id),
                dataset_name,
                str(request.user.id),
            )
        except Exception:
            pass
        audit(
            request,
            "data_analysis.submitted",
            "DataAnalysisJob",
            dataset_name,
            organization,
        )
        return Response(
            {"detail": "Data analysis job submitted asynchronously.", "status": "queued"},
            status=status.HTTP_202_ACCEPTED,
        )


class SecurityAPIView(APIView):
    permission_classes = (IsAuthenticated,)
    serializer_class = SecurityRequestSerializer

    def post(self, request):
        organization = request_organization(request)
        target = request.data.get("target", "").strip()
        authorized = request.data.get("authorized") is True
        if organization is None:
            return Response(
                {"error": {"code": "organization_required", "message": "Organization is required.", "details": {}}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if not target or not authorized:
            return Response(
                {"error": {"code": "validation_error", "message": "target and explicit authorized confirmation are required.", "details": {}}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        audit(
            request,
            "security.review.submitted",
            "SecurityReview",
            target,
            organization,
            {"authorized": True},
        )
        return Response(
            {"detail": "Authorized security review queued.", "status": "queued"},
            status=status.HTTP_202_ACCEPTED,
        )
