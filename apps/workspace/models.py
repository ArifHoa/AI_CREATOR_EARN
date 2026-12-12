import uuid

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models

from apps.organizations.models import Organization
from apps.problems.models import Problem
from apps.projects.models import Project
from services.security.code_review import SourceArchiveError, validate_source_path


class Solution(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        READY_FOR_TESTING = "ready_for_testing", "Ready for Testing"
        TESTING = "testing", "Testing"
        TEST_FAILED = "test_failed", "Test Failed"
        TEST_PASSED = "test_passed", "Test Passed"
        REVIEW_REQUIRED = "review_required", "Review Required"
        SUBMITTED = "submitted", "Submitted"
        PENDING_REVIEW = "pending_review", "Pending Review"
        IN_REVIEW = "in_review", "In Review"
        CHANGES_REQUESTED = "changes_requested", "Changes Requested"
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        DELIVERED = "delivered", "Delivered"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="solutions")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="solutions")
    problem = models.ForeignKey(Problem, on_delete=models.CASCADE, related_name="solutions")
    title = models.CharField(max_length=220)
    description = models.TextField(blank=True)
    status = models.CharField(max_length=32, choices=Status.choices, default=Status.DRAFT)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class SolutionAccessGrant(models.Model):
    class Permission(models.TextChoices):
        VIEW = "view", "View source"
        EDIT = "edit", "Propose code changes"
        REVIEW = "review", "Review solution"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    solution = models.ForeignKey(
        Solution,
        on_delete=models.CASCADE,
        related_name="access_grants",
    )
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="solution_access_grants",
        null=True,
        blank=True,
    )
    team = models.ForeignKey(
        "teams.Team",
        on_delete=models.CASCADE,
        related_name="solution_access_grants",
        null=True,
        blank=True,
    )
    permission = models.CharField(max_length=16, choices=Permission.choices)
    is_active = models.BooleanField(default=True)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="issued_solution_access_grants",
    )
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="revoked_solution_access_grants",
        null=True,
        blank=True,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(user__isnull=False, team__isnull=True)
                    | models.Q(user__isnull=True, team__isnull=False)
                ),
                name="one_solution_grantee",
            ),
            models.UniqueConstraint(
                fields=("solution", "user", "permission"),
                condition=models.Q(is_active=True, user__isnull=False),
                name="uniq_sol_user_access",
            ),
            models.UniqueConstraint(
                fields=("solution", "team", "permission"),
                condition=models.Q(is_active=True, team__isnull=False),
                name="uniq_sol_team_access",
            ),
        ]
        indexes = [
            models.Index(
                fields=("solution", "permission", "is_active"),
                name="sol_access_lookup",
            ),
        ]

    def clean(self):
        super().clean()
        if not self.solution_id:
            return
        if bool(self.user_id) == bool(self.team_id):
            raise ValidationError("Grant access to exactly one user or team.")
        if self.user_id:
            from apps.organizations.models import OrganizationMember

            if self.user_id == self.solution.created_by_id:
                raise ValidationError("The solution owner already has full access.")
            if not OrganizationMember.objects.filter(
                organization_id=self.solution.organization_id,
                user_id=self.user_id,
                is_active=True,
            ).exists():
                raise ValidationError(
                    "Direct collaborators must be active members of the solution organization."
                )
        if self.team_id:
            if self.team.organization_id != self.solution.organization_id:
                raise ValidationError("The team must belong to the solution organization.")
            if self.solution.project.team_id != self.team_id:
                raise ValidationError(
                    "Team access is only available to the solution project's assigned team."
                )
        if not self.is_active and self.revoked_at is None:
            raise ValidationError("Revoked access must record when it was revoked.")
        if self.is_active and self.revoked_at is not None:
            raise ValidationError("Active access cannot have a revocation timestamp.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class SolutionVersion(models.Model):
    class ProposalStatus(models.TextChoices):
        ACCEPTED = "accepted", "Accepted"
        PROPOSED = "proposed", "Proposed"
        REJECTED = "rejected", "Rejected"
        CHANGES_REQUESTED = "changes_requested", "Changes Requested"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    solution = models.ForeignKey(Solution, on_delete=models.CASCADE, related_name="versions")
    base_version = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        related_name="proposals",
        null=True,
        blank=True,
    )
    version_number = models.PositiveIntegerField(default=1)
    summary = models.CharField(max_length=500)
    content = models.TextField(blank=True)
    proposal_status = models.CharField(
        max_length=24,
        choices=ProposalStatus.choices,
        default=ProposalStatus.ACCEPTED,
    )
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("solution", "version_number"),
                name="unique_solution_version",
            )
        ]

    def clean(self):
        super().clean()
        if self.base_version_id and self.solution_id:
            if self.base_version.solution_id != self.solution_id:
                raise ValidationError({
                    "base_version": "A proposal must be based on a version of the same solution.",
                })
            if self.base_version_id == self.pk:
                raise ValidationError({"base_version": "A version cannot be based on itself."})

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class SolutionArtifact(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    version = models.ForeignKey(SolutionVersion, on_delete=models.CASCADE, related_name="artifacts")
    name = models.CharField(max_length=255)
    path = models.CharField(max_length=1024)
    content = models.TextField(blank=True)
    language = models.CharField(max_length=64, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def clean(self):
        super().clean()
        try:
            self.path = validate_source_path(self.path)
        except SourceArchiveError as error:
            raise ValidationError({"path": str(error)}) from error

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class SolutionFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="solution_files",
    )
    solution = models.ForeignKey(
        Solution,
        on_delete=models.CASCADE,
        related_name="files",
    )
    version = models.ForeignKey(
        "SolutionVersion",
        on_delete=models.CASCADE,
        related_name="solution_files",
        null=True,
        blank=True,
    )
    path = models.CharField(max_length=1024)
    content = models.TextField(blank=True)
    language = models.CharField(max_length=64, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="created_solution_files",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("solution", "version", "path"),
                name="unique_solution_file_version_path",
            ),
        ]
        indexes = [
            models.Index(fields=("organization", "solution"), name="solution_file_lookup"),
        ]

    def clean(self):
        super().clean()
        if self.solution_id and self.organization_id != self.solution.organization_id:
            raise ValidationError({
                "organization": "Solution file must belong to the solution organization.",
            })
        if self.version_id and self.solution_id and self.version.solution_id != self.solution_id:
            raise ValidationError({
                "version": "Solution file version must belong to the same solution.",
            })
        try:
            self.path = validate_source_path(self.path)
        except SourceArchiveError as error:
            raise ValidationError({"path": str(error)}) from error

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class CodeWorkspace(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="code_workspaces",
    )
    solution = models.ForeignKey(
        Solution,
        on_delete=models.CASCADE,
        related_name="code_workspaces",
    )
    name = models.CharField(max_length=180)
    status = models.CharField(max_length=16, default="active")
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("organization", "solution", "name"),
                name="unique_workspace_solution_name",
            ),
        ]
        indexes = [
            models.Index(fields=("organization", "solution"), name="code_workspace_lookup"),
        ]

    def clean(self):
        super().clean()
        if self.solution_id and self.organization_id != self.solution.organization_id:
            from django.core.exceptions import ValidationError
            raise ValidationError({
                "organization": "Code workspace must belong to the solution organization.",
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class WorkspaceFile(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="workspace_files",
    )
    workspace = models.ForeignKey(
        CodeWorkspace,
        on_delete=models.CASCADE,
        related_name="files",
    )
    path = models.CharField(max_length=1024)
    content = models.TextField(blank=True)
    language = models.CharField(max_length=64, blank=True)
    sha256 = models.CharField(max_length=64, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("workspace", "path"),
                name="unique_workspace_file_path",
            ),
        ]
        indexes = [
            models.Index(fields=("organization", "workspace"), name="workspace_file_lookup"),
        ]

    def clean(self):
        super().clean()
        if self.workspace_id and self.organization_id != self.workspace.organization_id:
            raise ValidationError({
                "organization": "Workspace file must belong to the workspace organization.",
            })
        try:
            self.path = validate_source_path(self.path)
        except SourceArchiveError as error:
            raise ValidationError({"path": str(error)}) from error

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class TestSuite(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    solution = models.ForeignKey(Solution, on_delete=models.CASCADE, related_name="test_suites")
    name = models.CharField(max_length=220)
    kind = models.CharField(max_length=32, default="unit")
    created_at = models.DateTimeField(auto_now_add=True)


class TestCase(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    suite = models.ForeignKey(TestSuite, on_delete=models.CASCADE, related_name="cases")
    name = models.CharField(max_length=220)
    command = models.CharField(max_length=2048, blank=True)
    expected = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class ExecutionJob(models.Model):
    class Status(models.TextChoices):
        QUEUE = "queued", "Queued"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="execution_jobs")
    solution = models.ForeignKey(Solution, on_delete=models.CASCADE, related_name="execution_jobs")
    mode = models.CharField(max_length=16, choices=(("internal", "Internal"), ("external", "External")))
    status = models.CharField(max_length=16, choices=Status.choices, default=Status.QUEUE)
    signed_request = models.TextField(blank=True)
    logs = models.TextField(blank=True)
    result = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    def clean(self):
        super().clean()
        if self.solution_id and self.organization_id != self.solution.organization_id:
            from django.core.exceptions import ValidationError
            raise ValidationError({
                "organization": "Execution job must belong to the solution organization.",
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ExecutionBackend(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="execution_backends",
    )
    name = models.CharField(max_length=100)
    mode = models.CharField(
        max_length=16,
        choices=(("internal", "Internal Secure Sandbox"), ("external", "External Worker")),
    )
    configuration = models.JSONField(default=dict, blank=True)
    is_active = models.BooleanField(default=True)
    health_status = models.CharField(max_length=16, default="unknown")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    worker_id = models.CharField(max_length=128, blank=True)
    secret_hash = models.CharField(max_length=64, blank=True)
    registered_at = models.DateTimeField(null=True, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    last_seen_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("organization", "name"),
                name="unique_execution_backend_name",
            ),
        ]
        indexes = [
            models.Index(fields=("organization", "is_active"), name="execution_backend_lookup"),
        ]


class ExecutionLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="execution_logs",
    )
    job = models.ForeignKey(
        ExecutionJob,
        on_delete=models.CASCADE,
        related_name="structured_logs",
    )
    sequence = models.PositiveIntegerField(default=0)
    stream = models.CharField(max_length=16, default="stdout")
    message = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("job", "sequence"),
                name="unique_execution_log_sequence",
            ),
        ]
        indexes = [
            models.Index(fields=("organization", "job"), name="execution_log_lookup"),
        ]

    def clean(self):
        super().clean()
        if self.job_id and self.organization_id != self.job.organization_id:
            from django.core.exceptions import ValidationError
            raise ValidationError({
                "organization": "Execution log must belong to the job organization.",
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class TestRun(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    suite = models.ForeignKey(TestSuite, on_delete=models.CASCADE, related_name="runs")
    job = models.ForeignKey(ExecutionJob, on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=16, default="running")
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)


class TestResult(models.Model):
    class Status(models.TextChoices):
        PASSED = "passed", "Passed"
        FAILED = "failed", "Failed"
        WARNING = "warning", "Warning"
        NEEDS_REVIEW = "needs_review", "Needs Review"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.ForeignKey(TestRun, on_delete=models.CASCADE, related_name="results")
    case = models.ForeignKey(TestCase, on_delete=models.PROTECT)
    status = models.CharField(max_length=16, choices=Status.choices)
    output = models.TextField(blank=True)
    explanation = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class TestReport(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    run = models.OneToOneField(TestRun, on_delete=models.CASCADE, related_name="report")
    summary = models.JSONField(default=dict)
    created_at = models.DateTimeField(auto_now_add=True)


class Discussion(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="discussions")
    body = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    created_at = models.DateTimeField(auto_now_add=True)


class Task(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    project = models.ForeignKey(Project, on_delete=models.CASCADE, related_name="tasks")
    title = models.CharField(max_length=220)
    assignee = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True)
    status = models.CharField(max_length=16, default="open")
    due_at = models.DateTimeField(null=True, blank=True)


class Notification(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    recipient = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="workspace_notifications")
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE)
    title = models.CharField(max_length=220)
    body = models.TextField(blank=True)
    is_read = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)


class PlatformReport(models.Model):
    class Kind(models.TextChoices):
        ANALYSIS = "analysis", "Problem Analysis Report"
        ROOT_CAUSE = "root_cause", "Root Cause Report"
        SOLUTION = "solution", "Solution Report"
        TEST = "test", "Test Report"
        SECURITY = "security", "Security Report"
        PERFORMANCE = "performance", "Performance Report"
        PROJECT = "project", "Project Summary"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="reports")
    project = models.ForeignKey(Project, on_delete=models.CASCADE, null=True, blank=True)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    title = models.CharField(max_length=220)
    content = models.TextField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)


class SolutionReview(models.Model):
    class Decision(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    solution = models.ForeignKey(Solution, on_delete=models.CASCADE, related_name="reviews")
    reviewer = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    decision = models.CharField(max_length=16, choices=Decision.choices)
    comments = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)


class Review(models.Model):
    class Decision(models.TextChoices):
        APPROVED = "approved", "Approved"
        REJECTED = "rejected", "Rejected"
        CHANGES_REQUESTED = "changes_requested", "Changes Requested"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="reviews",
    )
    solution = models.ForeignKey(
        Solution,
        on_delete=models.CASCADE,
        related_name="canonical_reviews",
    )
    version = models.ForeignKey(
        SolutionVersion,
        on_delete=models.CASCADE,
        related_name="reviews",
        null=True,
        blank=True,
    )
    reviewer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="solution_reviews",
    )
    decision = models.CharField(max_length=24, choices=Decision.choices)
    comments = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        indexes = [
            models.Index(fields=("organization", "solution"), name="review_solution_lookup"),
            models.Index(fields=("solution", "-created_at"), name="review_history_lookup"),
        ]

    def clean(self):
        super().clean()
        if self.solution_id and self.organization_id != self.solution.organization_id:
            raise ValidationError({
                "organization": "Review must belong to the solution organization.",
            })
        if self.version_id and self.solution_id and self.version.solution_id != self.solution_id:
            raise ValidationError({
                "version": "Review version must belong to the reviewed solution.",
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Deployment(models.Model):
    class Status(models.TextChoices):
        PLANNED = "planned", "Planned"
        APPROVED = "approved", "Approved"
        RUNNING = "running", "Running"
        SUCCEEDED = "succeeded", "Succeeded"
        FAILED = "failed", "Failed"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="deployments",
    )
    solution = models.ForeignKey(
        Solution,
        on_delete=models.PROTECT,
        related_name="deployments",
    )
    version = models.ForeignKey(
        SolutionVersion,
        on_delete=models.PROTECT,
        related_name="deployments",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.PLANNED,
    )
    authorized = models.BooleanField(default=False)
    target = models.CharField(max_length=255, blank=True)
    result = models.JSONField(default=dict, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
    )
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [
            models.Index(fields=("organization", "status"), name="deployment_status_lookup"),
        ]
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(status="planned")
                    | models.Q(status="approved")
                    | models.Q(status="running")
                    | models.Q(status="succeeded")
                    | models.Q(status="failed")
                    | models.Q(status="cancelled")
                ),
                name="deployment_valid_status",
            ),
        ]

    def clean(self):
        super().clean()
        if self.solution_id and self.organization_id != self.solution.organization_id:
            from django.core.exceptions import ValidationError
            raise ValidationError({
                "organization": "Deployment must belong to the solution organization.",
            })
        if self.version_id and self.solution_id and self.version.solution_id != self.solution_id:
            from django.core.exceptions import ValidationError
            raise ValidationError({
                "version": "Deployment version must belong to the deployment solution.",
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class Comment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="comments",
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.CASCADE,
        related_name="canonical_comments",
        null=True,
        blank=True,
    )
    solution = models.ForeignKey(
        Solution,
        on_delete=models.CASCADE,
        related_name="canonical_comments",
        null=True,
        blank=True,
    )
    version = models.ForeignKey(
        SolutionVersion,
        on_delete=models.CASCADE,
        related_name="comments",
        null=True,
        blank=True,
    )
    file_path = models.CharField(max_length=1024, blank=True)
    line_start = models.PositiveIntegerField(null=True, blank=True)
    line_end = models.PositiveIntegerField(null=True, blank=True)
    parent = models.ForeignKey(
        "self",
        on_delete=models.CASCADE,
        related_name="replies",
        null=True,
        blank=True,
    )
    is_resolved = models.BooleanField(default=False)
    resolved_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="resolved_solution_comments",
        null=True,
        blank=True,
    )
    resolved_at = models.DateTimeField(null=True, blank=True)
    problem = models.ForeignKey(
        "problems.Problem",
        on_delete=models.CASCADE,
        related_name="canonical_comments",
        null=True,
        blank=True,
    )
    body = models.TextField()
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=(
                    models.Q(project__isnull=False)
                    | models.Q(solution__isnull=False)
                    | models.Q(problem__isnull=False)
                ),
                name="comment_has_one_parent",
            ),
        ]
        indexes = [
            models.Index(fields=("organization", "-created_at"), name="comment_org_timeline"),
            models.Index(fields=("solution", "version", "created_at"), name="sol_comment_version"),
        ]

    def clean(self):
        super().clean()
        if self.solution_id and self.organization_id != self.solution.organization_id:
            raise ValidationError({
                "organization": "Comment must belong to the solution organization.",
            })
        if self.version_id and self.solution_id and self.version.solution_id != self.solution_id:
            raise ValidationError({
                "version": "Comment version must belong to the commented solution.",
            })
        if self.parent_id and (
            not self.solution_id or self.parent.solution_id != self.solution_id
        ):
            raise ValidationError({
                "parent": "A reply must belong to the same solution as its parent comment.",
            })
        if self.file_path:
            try:
                self.file_path = validate_source_path(self.file_path)
            except SourceArchiveError as error:
                raise ValidationError({"file_path": str(error)}) from error
        if (self.line_start is None) != (self.line_end is None):
            raise ValidationError("Provide both a start and end line for a code range.")
        if self.line_start is not None:
            if not self.file_path:
                raise ValidationError({"file_path": "Line comments must identify a file."})
            if self.line_start < 1 or self.line_end < self.line_start:
                raise ValidationError("Code comment line ranges must be positive and ordered.")
        if self.is_resolved and (self.resolved_by_id is None or self.resolved_at is None):
            raise ValidationError("Resolved comments must record who resolved them and when.")
        if not self.is_resolved and (self.resolved_by_id or self.resolved_at):
            raise ValidationError("Open comments cannot retain resolution metadata.")

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


Report = PlatformReport


class Subscription(models.Model):
    class Status(models.TextChoices):
        INACTIVE = "inactive", "Inactive"
        ACTIVE = "active", "Active"
        PAUSED = "paused", "Paused"
        CANCELLED = "cancelled", "Cancelled"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.OneToOneField(
        Organization,
        on_delete=models.CASCADE,
        related_name="subscription",
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.INACTIVE,
    )
    plan_code = models.CharField(max_length=100, blank=True)
    provider_subscription_id = models.CharField(max_length=255, blank=True)
    current_period_start = models.DateTimeField(null=True, blank=True)
    current_period_end = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)


class UsageRecord(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="usage_records",
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="usage_records",
    )
    kind = models.CharField(max_length=32)
    quantity = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    unit = models.CharField(max_length=32, blank=True)
    metadata = models.JSONField(default=dict, blank=True)
    period_start = models.DateTimeField(null=True, blank=True)
    period_end = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(quantity__gte=0),
                name="usage_record_quantity_nonnegative",
            ),
        ]
        indexes = [
            models.Index(fields=("organization", "kind", "-created_at"), name="usage_record_lookup"),
            models.Index(fields=("project", "-created_at"), name="project_usage_lookup"),
        ]


class UsageLedger(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(Organization, on_delete=models.CASCADE, related_name="usage_ledger")
    kind = models.CharField(max_length=32)
    quantity = models.DecimalField(max_digits=18, decimal_places=6, default=0)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
