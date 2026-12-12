from django.test import TestCase
from django.urls import reverse

from apps.accounts.models import User
from apps.organizations.models import Organization, OrganizationMember
from apps.projects.models import Project
from apps.problem_catalog.models import ProblemCategory

from .models import Problem


class ProblemSubmissionIsolationTests(TestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="phase2owner",
            email="phase2@example.com",
            password="Strong-Test-Password-123",
        )
        self.organization = Organization.objects.create(
            name="Phase 2 Org",
            slug="phase-2-org",
            created_by=self.owner,
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=self.owner,
            role=OrganizationMember.Role.OWNER,
        )
        self.project = Project.objects.create(
            organization=self.organization,
            name="Phase 2 Project",
            created_by=self.owner,
        )
        self.category = ProblemCategory.objects.create(
            name="Test Category",
            slug="test-category",
        )

    def test_member_can_submit_problem(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("problem_submit"),
            {
                "organization": str(self.organization.id),
                "category": str(self.category.id),
                "project": str(self.project.id),
                "title": "Test problem",
                "description": "Test description",
                "priority": "high",
            },
        )
        self.assertRedirects(response, reverse("problem_list"))
        problem = Problem.objects.get(title="Test problem")
        self.assertEqual(problem.organization, self.organization)
        self.assertEqual(problem.status, Problem.Status.SUBMITTED)

    def test_member_cannot_submit_problem_to_another_organizations_project(self):
        other_owner = User.objects.create_user(
            username="foreign-owner",
            email="foreign-owner@example.com",
            password="Strong-Test-Password-123",
        )
        other_organization = Organization.objects.create(
            name="Foreign Org",
            slug="foreign-org",
            created_by=other_owner,
        )
        foreign_project = Project.objects.create(
            organization=other_organization,
            name="Foreign Project",
            created_by=other_owner,
        )
        self.client.force_login(self.owner)

        response = self.client.post(
            reverse("problem_submit"),
            {
                "organization": str(self.organization.id),
                "category": str(self.category.id),
                "project": str(foreign_project.id),
                "title": "Cross-tenant submission",
                "description": "Must remain isolated.",
                "priority": "high",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertFalse(Problem.objects.filter(title="Cross-tenant submission").exists())
