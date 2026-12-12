import django.db.models.deletion
import uuid
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    initial = True
    dependencies = [
        ("accounts", "0003_user_platform_role"),
        ("organizations", "0001_initial"),
        ("projects", "0001_initial"),
        ("problems", "0001_initial"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Solution",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("title", models.CharField(max_length=220)),
                ("status", models.CharField(choices=[("draft", "Draft"), ("ready_for_testing", "Ready for Testing"), ("testing", "Testing"), ("test_failed", "Test Failed"), ("test_passed", "Test Passed"), ("review_required", "Review Required"), ("approved", "Approved"), ("rejected", "Rejected"), ("delivered", "Delivered")], default="draft", max_length=32)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="solutions", to="organizations.organization")),
                ("problem", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="solutions", to="problems.problem")),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="solutions", to="projects.project")),
            ],
        ),
        migrations.CreateModel(
            name="SolutionVersion",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("version_number", models.PositiveIntegerField(default=1)),
                ("summary", models.CharField(max_length=500)),
                ("content", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("solution", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="versions", to="workspace.solution")),
            ],
        ),
        migrations.CreateModel(
            name="SolutionArtifact",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=255)),
                ("path", models.CharField(max_length=1024)),
                ("content", models.TextField(blank=True)),
                ("language", models.CharField(blank=True, max_length=64)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("version", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="artifacts", to="workspace.solutionversion")),
            ],
        ),
        migrations.CreateModel(
            name="TestSuite",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=220)),
                ("kind", models.CharField(default="unit", max_length=32)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("solution", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="test_suites", to="workspace.solution")),
            ],
        ),
        migrations.CreateModel(
            name="TestCase",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("name", models.CharField(max_length=220)),
                ("command", models.CharField(blank=True, max_length=2048)),
                ("expected", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("suite", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="cases", to="workspace.testsuite")),
            ],
        ),
        migrations.CreateModel(
            name="ExecutionJob",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("mode", models.CharField(choices=[("internal", "Internal"), ("external", "External")], max_length=16)),
                ("status", models.CharField(choices=[("queued", "Queued"), ("running", "Running"), ("succeeded", "Succeeded"), ("failed", "Failed"), ("cancelled", "Cancelled")], default="queued", max_length=16)),
                ("signed_request", models.TextField(blank=True)),
                ("logs", models.TextField(blank=True)),
                ("result", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="execution_jobs", to="organizations.organization")),
                ("solution", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="execution_jobs", to="workspace.solution")),
            ],
        ),
        migrations.CreateModel(
            name="TestRun",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("status", models.CharField(default="running", max_length=16)),
                ("started_at", models.DateTimeField(auto_now_add=True)),
                ("completed_at", models.DateTimeField(blank=True, null=True)),
                ("job", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to="workspace.executionjob")),
                ("suite", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="runs", to="workspace.testsuite")),
            ],
        ),
        migrations.CreateModel(
            name="TestResult",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("status", models.CharField(choices=[("passed", "Passed"), ("failed", "Failed"), ("warning", "Warning"), ("needs_review", "Needs Review")], max_length=16)),
                ("output", models.TextField(blank=True)),
                ("explanation", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("case", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to="workspace.testcase")),
                ("run", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="results", to="workspace.testrun")),
            ],
        ),
        migrations.CreateModel(
            name="TestReport",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("summary", models.JSONField(default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("run", models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name="report", to="workspace.testrun")),
            ],
        ),
        migrations.CreateModel(
            name="Discussion",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("body", models.TextField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to=settings.AUTH_USER_MODEL)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="discussions", to="projects.project")),
            ],
        ),
        migrations.CreateModel(
            name="Task",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("title", models.CharField(max_length=220)),
                ("status", models.CharField(default="open", max_length=16)),
                ("due_at", models.DateTimeField(blank=True, null=True)),
                ("assignee", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, to=settings.AUTH_USER_MODEL)),
                ("project", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="tasks", to="projects.project")),
            ],
        ),
        migrations.CreateModel(
            name="Notification",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("title", models.CharField(max_length=220)),
                ("body", models.TextField(blank=True)),
                ("is_read", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, to="organizations.organization")),
                ("recipient", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="workspace_notifications", to=settings.AUTH_USER_MODEL)),
            ],
        ),
        migrations.CreateModel(
            name="PlatformReport",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("kind", models.CharField(choices=[("analysis", "Problem Analysis Report"), ("root_cause", "Root Cause Report"), ("solution", "Solution Report"), ("test", "Test Report"), ("security", "Security Report"), ("performance", "Performance Report"), ("project", "Project Summary")], max_length=16)),
                ("title", models.CharField(max_length=220)),
                ("content", models.TextField()),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("created_by", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reports", to="organizations.organization")),
                ("project", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, to="projects.project")),
            ],
        ),
        migrations.CreateModel(
            name="SolutionReview",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("decision", models.CharField(choices=[("approved", "Approved"), ("rejected", "Rejected")], max_length=16)),
                ("comments", models.TextField(blank=True)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("reviewer", models.ForeignKey(on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL)),
                ("solution", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="reviews", to="workspace.solution")),
            ],
        ),
        migrations.CreateModel(
            name="UsageLedger",
            fields=[
                ("id", models.UUIDField(default=uuid.uuid4, editable=False, primary_key=True, serialize=False)),
                ("kind", models.CharField(max_length=32)),
                ("quantity", models.DecimalField(decimal_places=6, default=0, max_digits=18)),
                ("metadata", models.JSONField(blank=True, default=dict)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("organization", models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name="usage_ledger", to="organizations.organization")),
            ],
        ),
        migrations.AddConstraint(
            model_name="solutionversion",
            constraint=models.UniqueConstraint(fields=("solution", "version_number"), name="unique_solution_version"),
        ),
    ]
