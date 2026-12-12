import uuid

from django.db import models


class ProblemCategory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=160)
    slug = models.SlugField(max_length=160, unique=True)
    description = models.TextField(blank=True)
    sort_order = models.PositiveSmallIntegerField(default=0)

    class Meta:
        ordering = ("sort_order", "name")
        verbose_name_plural = "problem categories"

    def __str__(self):
        return self.name


class ProblemTemplate(models.Model):
    class SolutionType(models.TextChoices):
        SOFTWARE = "software", "Software Only"
        WEB = "web", "Web Application"
        SOFTWARE_WEB = "software_web", "Software + Web Application"
        INFRA_RESEARCH = "infra_research", "Software + Hardware / Infrastructure / Research"

    class Risk(models.TextChoices):
        LOW = "low", "Low"
        MEDIUM = "medium", "Medium"
        HIGH = "high", "High"
        CRITICAL = "critical", "Critical"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    problem_id = models.PositiveSmallIntegerField(unique=True)
    category = models.ForeignKey(
        ProblemCategory,
        on_delete=models.PROTECT,
        related_name="templates",
    )
    title = models.CharField(max_length=220)
    slug = models.SlugField(max_length=220)
    explanation = models.TextField()
    symptoms = models.TextField(blank=True)
    root_causes = models.TextField(blank=True)
    required_data = models.TextField(blank=True)
    required_technologies = models.TextField(blank=True)
    required_tools = models.TextField(blank=True)
    analysis_workflow = models.TextField(blank=True)
    solution_approaches = models.TextField(blank=True)
    testing_methods = models.TextField(blank=True)
    expected_deliverables = models.TextField(blank=True)
    limitations = models.TextField(blank=True)
    risk_level = models.CharField(max_length=16, choices=Risk.choices, default=Risk.MEDIUM)
    complexity = models.CharField(max_length=16, default="medium")
    solution_type = models.CharField(
        max_length=24,
        choices=SolutionType.choices,
        default=SolutionType.SOFTWARE,
    )
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("problem_id",)
        constraints = [
            models.UniqueConstraint(
                fields=("category", "slug"),
                name="unique_template_slug_per_category",
            )
        ]

    def __str__(self):
        return f"{self.problem_id}. {self.title}"

# Create your models here.
