import uuid

from django.conf import settings
from django.db import models

from apps.organizations.models import Organization
from apps.problem_catalog.models import ProblemCategory, ProblemTemplate
from apps.projects.models import Project
class Problem(models.Model):
    class Priority(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        SUBMITTED = "submitted", "Submitted"
        ANALYSIS = "analysis", "Under Analysis"
        CLOSED = "closed", "Closed"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="problems",
    )
    project = models.ForeignKey(
        Project,
        on_delete=models.PROTECT,
        related_name="problems",
    )
    template = models.ForeignKey(
        ProblemTemplate,
        on_delete=models.SET_NULL,
        related_name="submitted_problems",
        null=True,
        blank=True,
    )
    category = models.ForeignKey(
        ProblemCategory,
        on_delete=models.PROTECT,
        related_name="submitted_problems",
    )
    title = models.CharField(max_length=220)
    description = models.TextField()
    symptoms = models.TextField(blank=True)
    expected_result = models.TextField(blank=True)
    repository_url = models.URLField(blank=True)
    api_endpoint = models.URLField(blank=True)
    priority = models.CharField(
        max_length=16,
        choices=Priority.choices,
        default=Priority.MEDIUM,
    )
    status = models.CharField(
        max_length=16,
        choices=Status.choices,
        default=Status.DRAFT,
    )
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="submitted_problems",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-created_at",)
        indexes = [
            models.Index(fields=("organization", "status")),
            models.Index(fields=("project", "-created_at")),
        ]

    def __str__(self):
        return self.title

    def clean(self):
        super().clean()
        if self.project_id and self.project.organization_id != self.organization_id:
            from django.core.exceptions import ValidationError
            raise ValidationError({
                "project": "Project must belong to the same organization as the problem.",
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)


class ProblemAttachment(models.Model):
    problem = models.ForeignKey(
        Problem,
        on_delete=models.CASCADE,
        related_name="attachments",
    )
    attachment = models.ForeignKey(
        "attachments.Attachment",
        on_delete=models.PROTECT,
        related_name="problem_links",
    )

    class Meta:
        indexes = [
            models.Index(
                fields=("problem", "attachment"),
                name="problem_attach_lookup",
            ),
        ]
        constraints = [
            models.UniqueConstraint(
                fields=("problem", "attachment"),
                name="unique_problem_attachment",
            )
        ]


class ProblemSource(models.Model):
    class SourceType(models.TextChoices):
        SOURCE_CODE = "source_code", "Source Code"
        LOG = "log", "Log"
        DATASET = "dataset", "Dataset"
        REPOSITORY = "repository", "Repository"
        API = "api", "API"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="problem_sources",
    )
    problem = models.ForeignKey(
        Problem,
        on_delete=models.CASCADE,
        related_name="sources",
    )
    source_type = models.CharField(
        max_length=32,
        choices=SourceType.choices,
    )
    name = models.CharField(max_length=255)
    reference = models.CharField(max_length=2048)
    authorization_confirmed = models.BooleanField(default=False)
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("organization", "problem", "name"),
                name="unique_organization_problem_source",
            ),
        ]
        indexes = [
            models.Index(
                fields=("organization", "problem", "source_type"),
                name="problem_source_lookup",
            ),
        ]

    def clean(self):
        super().clean()
        if self.problem_id and self.organization_id != self.problem.organization_id:
            from django.core.exceptions import ValidationError
            raise ValidationError({
                "organization": "Problem source must belong to the problem organization.",
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)

# Create your models here.
