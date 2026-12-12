from django.conf import settings
from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

from allauth.account.models import EmailAddress

from apps.ai_engine.models import AIProviderConfig, AIUsageRecord, ProblemAnalysis
from apps.attachments.models import Attachment
from apps.audit.models import AuditLog
from apps.organizations.models import Organization, OrganizationMember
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


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = get_user_model()
        fields = (
            "id",
            "username",
            "email",
            "first_name",
            "last_name",
            "phone",
            "preferred_language",
            "platform_role",
            "is_suspended",
        )
        read_only_fields = ("id", "email", "platform_role", "is_suspended")


class RegisterSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=150)
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)
    first_name = serializers.CharField(required=False, allow_blank=True)
    last_name = serializers.CharField(required=False, allow_blank=True)
    preferred_language = serializers.ChoiceField(
        choices=(("en", "English"), ("bn", "Bangla")),
        default="en",
    )

    def validate_username(self, value):
        User = get_user_model()
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError("Username is already in use.")
        return value

    def validate_email(self, value):
        User = get_user_model()
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("Email is already in use.")
        return value.lower()

    def validate_password(self, value):
        try:
            validate_password(value)
        except DjangoValidationError as exc:
            raise serializers.ValidationError(list(exc.messages))
        return value

    def create(self, validated_data):
        User = get_user_model()
        return User.objects.create_user(
            username=validated_data["username"],
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data.get("first_name", ""),
            last_name=validated_data.get("last_name", ""),
            preferred_language=validated_data["preferred_language"],
        )


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        user = authenticate(username=attrs["username"], password=attrs["password"])
        if not user:
            raise serializers.ValidationError("Invalid username or password.")
        if getattr(user, "is_suspended", False) or not user.is_active:
            raise serializers.ValidationError("This account is suspended.")
        if settings.ACCOUNT_EMAIL_VERIFICATION == "mandatory" and not EmailAddress.objects.filter(
            user=user,
            email__iexact=user.email,
            verified=True,
        ).exists():
            raise serializers.ValidationError(
                "Verify your email address before logging in."
            )
        attrs["user"] = user
        return attrs


class VerifyRegistrationEmailSerializer(serializers.Serializer):
    code = serializers.RegexField(regex=r"^\d{6}$")


class OrganizationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Organization
        fields = ("id", "name", "slug", "logo", "is_active", "created_by", "created_at", "updated_at")
        read_only_fields = ("id", "created_by", "created_at", "updated_at")

    def validate_slug(self, value):
        return value


class OrganizationMemberSerializer(serializers.ModelSerializer):
    user_detail = UserSerializer(source="user", read_only=True)

    class Meta:
        model = OrganizationMember
        fields = ("id", "organization", "user", "user_detail", "role", "is_active", "joined_at")
        read_only_fields = (
            "id",
            "organization",
            "user",
            "user_detail",
            "role",
            "is_active",
            "joined_at",
        )


class OrganizationInvitationRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role = serializers.ChoiceField(
        choices=tuple(
            choice
            for choice in OrganizationMember.Role.choices
            if choice[0] != OrganizationMember.Role.OWNER
        )
    )


class TeamSerializer(serializers.ModelSerializer):
    class Meta:
        model = Team
        fields = ("id", "organization", "name", "description", "created_at")
        read_only_fields = ("id", "created_at")


class ProjectSerializer(serializers.ModelSerializer):
    class Meta:
        model = Project
        fields = ("id", "organization", "team", "name", "description", "status", "created_by", "created_at", "updated_at")
        read_only_fields = ("id", "created_by", "created_at", "updated_at")


class ProblemCategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = ProblemCategory
        fields = "__all__"


class ProblemTemplateSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProblemTemplate
        fields = "__all__"


class AttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Attachment
        fields = ("id", "organization_id", "file", "original_name", "content_type", "size", "malware_status", "created_at")
        read_only_fields = ("id", "organization_id", "original_name", "content_type", "size", "malware_status", "created_at")


class ProblemSerializer(serializers.ModelSerializer):
    class Meta:
        model = Problem
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_by", "created_at", "updated_at")

    def validate(self, attrs):
        project = attrs.get("project")
        organization = getattr(self.context["request"].user, "_selected_api_organization", None)
        if project and organization and project.organization_id != organization.id:
            raise serializers.ValidationError({"project": "Project belongs to a different organization."})
        return attrs


class ProblemSourceSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProblemSource
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_at")


class ProblemAttachmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProblemAttachment
        fields = "__all__"


class AIProviderConfigSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIProviderConfig
        fields = "__all__"
        read_only_fields = ("id", "created_at", "updated_at")


class ProblemAnalysisSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProblemAnalysis
        fields = "__all__"
        read_only_fields = ("id", "created_by", "created_at", "updated_at")


class AIUsageRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = AIUsageRecord
        fields = "__all__"


class SolutionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Solution
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_by", "created_at", "updated_at")


class SolutionVersionSerializer(serializers.ModelSerializer):
    class Meta:
        model = SolutionVersion
        fields = "__all__"
        read_only_fields = ("id", "created_by", "created_at")


class SolutionFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = SolutionFile
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_by", "created_at", "updated_at")


class CodeWorkspaceSerializer(serializers.ModelSerializer):
    class Meta:
        model = CodeWorkspace
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_by", "created_at", "updated_at")


class WorkspaceFileSerializer(serializers.ModelSerializer):
    class Meta:
        model = WorkspaceFile
        fields = "__all__"
        read_only_fields = ("id", "organization", "updated_by", "created_at", "updated_at")


class ExecutionJobSerializer(serializers.ModelSerializer):
    class Meta:
        model = ExecutionJob
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_by", "created_at", "completed_at")


class TestSuiteSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestSuite
        fields = "__all__"
        read_only_fields = ("id", "created_at")


class TestCaseSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestCase
        fields = "__all__"
        read_only_fields = ("id", "created_at")


class TestRunSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestRun
        fields = "__all__"
        read_only_fields = ("id", "started_at", "completed_at")


class TestResultSerializer(serializers.ModelSerializer):
    class Meta:
        model = TestResult
        fields = "__all__"
        read_only_fields = ("id", "created_at")


class ReviewSerializer(serializers.ModelSerializer):
    class Meta:
        model = Review
        fields = "__all__"
        read_only_fields = ("id", "organization", "reviewer", "created_at")


class CommentSerializer(serializers.ModelSerializer):
    class Meta:
        model = Comment
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_by", "created_at")


class ReportSerializer(serializers.ModelSerializer):
    class Meta:
        model = PlatformReport
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_by", "created_at")


class NotificationSerializer(serializers.ModelSerializer):
    class Meta:
        model = Notification
        fields = "__all__"
        read_only_fields = ("id", "recipient", "organization", "created_at")


class SubscriptionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Subscription
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_at", "updated_at")


class UsageRecordSerializer(serializers.ModelSerializer):
    class Meta:
        model = UsageRecord
        fields = "__all__"
        read_only_fields = ("id", "organization", "created_at")


class LogoutSerializer(serializers.Serializer):
    detail = serializers.CharField(read_only=True, required=False)


class DataAnalysisRequestSerializer(serializers.Serializer):
    dataset_name = serializers.CharField(max_length=255)


class SecurityRequestSerializer(serializers.Serializer):
    target = serializers.CharField(max_length=2048)
    authorized = serializers.BooleanField()
