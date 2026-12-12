import hashlib
import re
from unittest.mock import patch

from allauth.account.models import EmailAddress
from django.core import mail
from django.test import override_settings
from django.urls import reverse
from rest_framework.test import APITestCase

from apps.accounts.models import User
from apps.organizations.models import (
    Organization,
    OrganizationInvitation,
    OrganizationMember,
)
from apps.organizations.security import hash_invitation_token
from apps.problem_catalog.models import ProblemCategory
from apps.problems.models import Problem
from apps.projects.models import Project
from apps.workspace.models import (
    ExecutionBackend,
    ExecutionJob,
    PlatformReport,
    Solution,
    SolutionVersion,
    TestCase,
    TestReport,
    TestResult,
    TestRun,
    TestSuite,
)


class APITenantAndAuthTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="api-owner",
            email="api-owner@example.com",
            password="Strong-Test-Password-123",
        )
        EmailAddress.objects.create(
            user=self.owner,
            email=self.owner.email,
            verified=True,
            primary=True,
        )
        self.organization = Organization.objects.create(
            name="API Alpha",
            slug="api-alpha",
            created_by=self.owner,
        )
        OrganizationMember.objects.create(
            organization=self.organization,
            user=self.owner,
            role=OrganizationMember.Role.OWNER,
        )
        self.other_owner = User.objects.create_user(
            username="api-other",
            email="api-other@example.com",
            password="Strong-Test-Password-123",
        )
        self.other_org = Organization.objects.create(
            name="API Beta",
            slug="api-beta",
            created_by=self.other_owner,
        )
        OrganizationMember.objects.create(
            organization=self.other_org,
            user=self.other_owner,
            role=OrganizationMember.Role.OWNER,
        )

    def test_login_me_and_logout_api(self):
        login = self.client.post(
            reverse("api-auth-login"),
            {"username": "api-owner", "password": "Strong-Test-Password-123"},
            format="json",
        )
        self.assertEqual(login.status_code, 200)
        me = self.client.get(reverse("api-auth-me"))
        self.assertEqual(me.status_code, 200)
        self.assertEqual(me.data["username"], "api-owner")
        logout = self.client.post(reverse("api-auth-logout"))
        self.assertEqual(logout.status_code, 204)

    def test_organization_list_is_tenant_isolated(self):
        self.client.force_login(self.owner)
        response = self.client.get(reverse("organization-list"))
        self.assertEqual(response.status_code, 200)
        names = [item["name"] for item in response.data["results"]]
        self.assertIn("API Alpha", names)
        self.assertNotIn("API Beta", names)

    def test_organization_header_cannot_access_other_tenant(self):
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("project-list"),
            HTTP_X_ORGANIZATION_ID=str(self.other_org.id),
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_viewer_cannot_update_or_delete_organization(self):
        OrganizationMember.objects.filter(
            organization=self.organization,
            user=self.owner,
        ).update(role=OrganizationMember.Role.VIEWER)
        self.client.force_authenticate(self.owner)
        url = reverse("organization-detail", args=[self.organization.id])

        update_response = self.client.patch(
            url,
            {"name": "Unauthorized Rename"},
            format="json",
        )
        delete_response = self.client.delete(url)
        self.assertEqual(update_response.status_code, 403)
        self.assertEqual(delete_response.status_code, 403)
        self.organization.refresh_from_db()
        self.assertEqual(self.organization.name, "API Alpha")
        self.assertTrue(self.organization.is_active)

    def test_owner_delete_deactivates_instead_of_cascading_organization(self):
        self.client.force_authenticate(self.owner)
        response = self.client.delete(
            reverse("organization-detail", args=[self.organization.id])
        )
        self.assertEqual(response.status_code, 204)
        self.organization.refresh_from_db()
        self.assertFalse(self.organization.is_active)
        self.assertTrue(
            OrganizationMember.objects.filter(
                organization=self.organization,
                user=self.owner,
            ).exists()
        )
        organizations = self.client.get(reverse("organization-list"))
        self.assertEqual(organizations.data["count"], 0)
        projects = self.client.get(
            reverse("project-list"),
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )
        self.assertEqual(projects.data["count"], 0)

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    def test_register_api_requires_email_verification_before_login(self):
        response = self.client.post(
            reverse("api-auth-register"),
            {
                "username": "api-new",
                "email": "api-new@example.com",
                "password": "Strong-New-Password-123",
                "preferred_language": "bn",
            },
            format="json",
        )
        self.assertEqual(response.status_code, 202)
        user = User.objects.get(username="api-new")
        self.assertEqual(len(mail.outbox), 1)
        email_address = EmailAddress.objects.get(user=user, email=user.email)
        self.assertFalse(email_address.verified)

        login_response = self.client.post(
            reverse("api-auth-login"),
            {"username": "api-new", "password": "Strong-New-Password-123"},
            format="json",
        )
        self.assertEqual(login_response.status_code, 400)
        self.assertIn("Invalid username or password.", str(login_response.data))

        match = re.search(r"\b(\d{6})\b", mail.outbox[0].body)
        self.assertIsNotNone(match)
        confirmation_response = self.client.post(
            reverse("api-auth-verify-email"),
            {"code": match.group(1)},
            format="json",
        )
        self.assertEqual(confirmation_response.status_code, 200)
        email_address.refresh_from_db()
        self.assertTrue(email_address.verified)
        login_response = self.client.post(
            reverse("api-auth-login"),
            {"username": "api-new", "password": "Strong-New-Password-123"},
            format="json",
        )
        self.assertEqual(login_response.status_code, 200)

    def test_api_profile_cannot_change_email_without_verification(self):
        self.client.force_login(self.owner)
        response = self.client.patch(
            reverse("api-auth-me"),
            {"email": "unverified-change@example.com"},
            format="json",
        )
        self.assertEqual(response.status_code, 200)
        self.owner.refresh_from_db()
        self.assertEqual(self.owner.email, "api-owner@example.com")

    def test_member_api_rejects_direct_membership_creation(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("organization-member-list"),
            {
                "organization": str(self.organization.id),
                "user": str(self.other_owner.id),
                "role": OrganizationMember.Role.OWNER,
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            OrganizationMember.objects.filter(
                organization=self.organization,
                user=self.other_owner,
            ).exists()
        )

    def test_only_member_managers_can_send_invitations(self):
        OrganizationMember.objects.filter(
            organization=self.organization,
            user=self.owner,
        ).update(role=OrganizationMember.Role.VIEWER)
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("api-organization-invitations"),
            {
                "email": "unauthorized-invitee@example.com",
                "role": OrganizationMember.Role.VIEWER,
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(
            OrganizationInvitation.objects.filter(
                organization=self.organization,
                email="unauthorized-invitee@example.com",
            ).exists()
        )

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    def test_owner_can_invite_member_through_api(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("api-organization-invitations"),
            {
                "email": "api-invitee@example.com",
                "role": OrganizationMember.Role.REVIEWER,
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )
        self.assertEqual(response.status_code, 202)
        invitation = OrganizationInvitation.objects.get(
            organization=self.organization,
            email="api-invitee@example.com",
        )
        self.assertEqual(invitation.role, OrganizationMember.Role.REVIEWER)
        self.assertEqual(len(mail.outbox), 1)
        match = re.search(
            r"/invitations/([^/]+)/accept/",
            mail.outbox[0].body,
        )
        self.assertIsNotNone(match)
        self.assertEqual(
            invitation.token,
            hash_invitation_token(match.group(1)),
        )
        self.assertFalse(
            OrganizationMember.objects.filter(
                organization=self.organization,
                user__email="api-invitee@example.com",
            ).exists()
        )

    def test_api_invitation_email_failure_is_explicit_and_rolls_back(self):
        self.client.force_authenticate(self.owner)
        with self.assertLogs("apps.organizations.invitations", level="ERROR"):
            with patch(
                "apps.organizations.invitations.send_mail",
                side_effect=OSError("mail service unavailable"),
            ):
                response = self.client.post(
                    reverse("api-organization-invitations"),
                    {
                        "email": "api-invitee@example.com",
                        "role": OrganizationMember.Role.VIEWER,
                    },
                    format="json",
                    HTTP_X_ORGANIZATION_ID=str(self.organization.id),
                )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(
            OrganizationInvitation.objects.filter(
                organization=self.organization,
                email="api-invitee@example.com",
            ).exists()
        )

    def test_api_owner_invitation_role_is_rejected(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("api-organization-invitations"),
            {
                "email": "api-invitee@example.com",
                "role": OrganizationMember.Role.OWNER,
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )
        self.assertEqual(response.status_code, 400)
        self.assertFalse(
            OrganizationInvitation.objects.filter(
                organization=self.organization,
                email="api-invitee@example.com",
            ).exists()
        )

    @override_settings(
        EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend"
    )
    def test_api_registration_email_failure_rolls_back_account(self):
        with self.assertLogs("apps.api.views", level="ERROR"):
            with patch(
                "apps.api.views.EmailVerificationProcess.initiate",
                side_effect=OSError("mail service unavailable"),
            ):
                response = self.client.post(
                    reverse("api-auth-register"),
                    {
                        "username": "api-mail-failure",
                        "email": "api-mail-failure@example.com",
                        "password": "Strong-New-Password-123",
                    },
                    format="json",
                )
        self.assertEqual(response.status_code, 503)
        self.assertFalse(
            User.objects.filter(username="api-mail-failure").exists()
        )

    def test_api_schema_is_available(self):
        response = self.client.get(reverse("api-schema"))
        self.assertEqual(response.status_code, 200)
        self.assertIn("openapi", response["Content-Type"])

    def test_account_export_and_password_confirmed_deletion_request(self):
        self.client.force_login(self.owner)
        export_response = self.client.get(reverse("api-auth-export"))
        self.assertEqual(export_response.status_code, 200)
        self.assertIn("account", export_response.json())
        deletion_response = self.client.post(
            reverse("api-auth-delete"),
            {"password": "Strong-Test-Password-123"},
            format="json",
        )
        self.assertEqual(deletion_response.status_code, 202)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_suspended)
        self.assertIsNotNone(self.owner.deletion_requested_at)

    def test_account_delete_requires_password(self):
        self.client.force_login(self.owner)
        response = self.client.post(
            reverse("api-auth-delete"),
            {"password": "incorrect"},
            format="json",
        )
        self.assertEqual(response.status_code, 400)
        self.owner.refresh_from_db()
        self.assertFalse(self.owner.is_suspended)

    def test_organization_export_is_owner_only(self):
        self.client.force_login(self.owner)
        response = self.client.get(
            reverse("api-organization-export", args=[self.organization.id])
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("organization", response.json())


class APIProjectAndWorkflowTests(APITestCase):
    def setUp(self):
        self.owner = User.objects.create_user(
            username="workflow-owner",
            email="workflow-owner@example.com",
            password="Strong-Test-Password-123",
        )
        self.organization = Organization.objects.create(
            name="Workflow Alpha",
            slug="workflow-alpha",
            created_by=self.owner,
        )
        self.membership = OrganizationMember.objects.create(
            organization=self.organization,
            user=self.owner,
            role=OrganizationMember.Role.OWNER,
        )
        self.project = Project.objects.create(
            organization=self.organization,
            name="Alpha Project",
            created_by=self.owner,
        )
        self.category = ProblemCategory.objects.create(
            name="Workflow Software",
            slug="workflow-software",
        )
        self.problem = Problem.objects.create(
            organization=self.organization,
            project=self.project,
            category=self.category,
            title="Workflow problem",
            description="A problem used by API integration tests.",
            created_by=self.owner,
        )
        self.solution = Solution.objects.create(
            organization=self.organization,
            project=self.project,
            problem=self.problem,
            title="Workflow solution",
            created_by=self.owner,
        )

        self.other_owner = User.objects.create_user(
            username="workflow-other",
            email="workflow-other@example.com",
            password="Strong-Test-Password-123",
        )
        self.other_organization = Organization.objects.create(
            name="Workflow Beta",
            slug="workflow-beta",
            created_by=self.other_owner,
        )
        OrganizationMember.objects.create(
            organization=self.other_organization,
            user=self.other_owner,
            role=OrganizationMember.Role.OWNER,
        )
        self.other_project = Project.objects.create(
            organization=self.other_organization,
            name="Beta Project",
            created_by=self.other_owner,
        )

    def test_owner_can_create_project_and_viewer_cannot(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("project-list"),
            {
                "organization": str(self.organization.id),
                "name": "Created Through API",
                "description": "Project create integration test.",
                "status": Project.Status.ACTIVE,
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )
        self.assertEqual(response.status_code, 201, response.data)
        project_id = response.data["id"]
        self.assertTrue(
            Project.objects.filter(
                id=project_id,
                organization=self.organization,
                created_by=self.owner,
            ).exists()
        )

        self.membership.role = OrganizationMember.Role.VIEWER
        self.membership.save(update_fields=["role"])
        response = self.client.post(
            reverse("project-list"),
            {
                "organization": str(self.organization.id),
                "name": "Viewer Must Not Create",
                "status": Project.Status.ACTIVE,
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )
        self.assertEqual(response.status_code, 403)
        self.assertFalse(Project.objects.filter(name="Viewer Must Not Create").exists())

    def test_member_cannot_read_or_modify_another_organizations_project(self):
        self.client.force_authenticate(self.owner)

        detail_url = reverse("project-detail", args=[self.other_project.id])
        self.assertEqual(self.client.get(detail_url).status_code, 404)
        response = self.client.patch(
            detail_url,
            {"name": "Unauthorized update"},
            format="json",
        )

        self.assertEqual(response.status_code, 404)
        self.other_project.refresh_from_db()
        self.assertEqual(self.other_project.name, "Beta Project")

    def test_problem_submission_rejects_foreign_organization_project(self):
        self.client.force_authenticate(self.owner)
        response = self.client.post(
            reverse("problem-list"),
            {
                "project": str(self.other_project.id),
                "category": str(self.category.id),
                "title": "Cross-tenant problem",
                "description": "Must not attach to another organization's project.",
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )

        self.assertEqual(response.status_code, 400, response.data)
        self.assertFalse(Problem.objects.filter(title="Cross-tenant problem").exists())

    def test_solution_versions_are_stored_and_tenant_scoped(self):
        self.client.force_authenticate(self.owner)
        url = reverse("solution-version-list")
        for version_number in (1, 2):
            response = self.client.post(
                url,
                {
                    "solution": str(self.solution.id),
                    "version_number": version_number,
                    "summary": f"Version {version_number}",
                    "content": f"version {version_number} content",
                },
                format="json",
                HTTP_X_ORGANIZATION_ID=str(self.organization.id),
            )
            self.assertEqual(response.status_code, 201, response.data)

        versions = SolutionVersion.objects.filter(solution=self.solution).order_by(
            "version_number"
        )
        self.assertEqual(list(versions.values_list("version_number", flat=True)), [1, 2])
        self.assertTrue(all(version.created_by == self.owner for version in versions))

        self.client.force_authenticate(self.other_owner)
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["count"], 0)

    def test_viewer_cannot_submit_execution_job(self):
        self.membership.role = OrganizationMember.Role.VIEWER
        self.membership.save(update_fields=["role"])
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            reverse("execution-list"),
            {
                "solution": str(self.solution.id),
                "mode": "external",
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )

        self.assertEqual(response.status_code, 403)
        self.assertFalse(ExecutionJob.objects.exists())

    @patch("apps.api.tasks.submit_execution_job.delay")
    def test_authorized_execution_submission_queues_job(self, submit_job):
        self.client.force_authenticate(self.owner)

        response = self.client.post(
            reverse("execution-list"),
            {
                "solution": str(self.solution.id),
                "mode": "external",
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )

        self.assertEqual(response.status_code, 201, response.data)
        job = ExecutionJob.objects.get(id=response.data["id"])
        self.assertEqual(job.status, ExecutionJob.Status.QUEUE)
        submit_job.assert_called_once_with(str(job.id))

    def test_worker_authentication_and_tenant_scoping(self):
        secret = "test-worker-secret"
        backend = ExecutionBackend.objects.create(
            organization=self.organization,
            name="API test worker",
            mode="external",
            worker_id="workflow-worker",
            secret_hash=hashlib.sha256(secret.encode("utf-8")).hexdigest(),
        )
        job = ExecutionJob.objects.create(
            organization=self.organization,
            solution=self.solution,
            mode="external",
            created_by=self.owner,
        )
        url = reverse("api-worker-heartbeat")
        body = {"job_id": str(job.id), "status": "succeeded"}

        denied = self.client.post(
            url,
            body,
            format="json",
            HTTP_X_WORKER_ID=backend.worker_id,
            HTTP_X_WORKER_SECRET="incorrect",
        )
        self.assertEqual(denied.status_code, 401)
        job.refresh_from_db()
        self.assertEqual(job.status, ExecutionJob.Status.QUEUE)

        accepted = self.client.post(
            url,
            body,
            format="json",
            HTTP_X_WORKER_ID=backend.worker_id,
            HTTP_X_WORKER_SECRET=secret,
        )
        self.assertEqual(accepted.status_code, 200)
        job.refresh_from_db()
        backend.refresh_from_db()
        self.assertEqual(job.status, ExecutionJob.Status.SUCCEEDED)
        self.assertEqual(backend.health_status, "healthy")

        other_solution = Solution.objects.create(
            organization=self.other_organization,
            project=self.other_project,
            problem=Problem.objects.create(
                organization=self.other_organization,
                project=self.other_project,
                category=self.category,
                title="Other tenant problem",
                description="For worker tenant isolation.",
                created_by=self.other_owner,
            ),
            title="Other tenant solution",
            created_by=self.other_owner,
        )
        foreign_job = ExecutionJob.objects.create(
            organization=self.other_organization,
            solution=other_solution,
            mode="external",
            created_by=self.other_owner,
        )
        cross_tenant = self.client.post(
            url,
            {"job_id": str(foreign_job.id), "status": "failed"},
            format="json",
            HTTP_X_WORKER_ID=backend.worker_id,
            HTTP_X_WORKER_SECRET=secret,
        )
        self.assertEqual(cross_tenant.status_code, 404)
        foreign_job.refresh_from_db()
        self.assertEqual(foreign_job.status, ExecutionJob.Status.QUEUE)

    def test_test_results_are_stored_and_reports_are_generated(self):
        self.client.force_authenticate(self.owner)
        suite = TestSuite.objects.create(solution=self.solution, name="Unit tests")
        case = TestCase.objects.create(suite=suite, name="smoke test")
        run = TestRun.objects.create(suite=suite, status="completed")
        result = TestResult.objects.create(
            run=run,
            case=case,
            status=TestResult.Status.PASSED,
            output="All assertions passed.",
        )
        report = TestReport.objects.create(
            run=run,
            summary={"passed": 1, "failed": 0},
        )

        result_response = self.client.get(reverse("test-result-list"))
        self.assertEqual(result_response.status_code, 200)
        self.assertEqual(result_response.data["count"], 1)
        self.assertEqual(result_response.data["results"][0]["id"], str(result.id))
        self.assertEqual(report.summary, {"passed": 1, "failed": 0})

        response = self.client.post(
            reverse("report-list"),
            {
                "kind": PlatformReport.Kind.TEST,
                "title": "Unit Test Report",
                "content": "One test passed.",
                "project": str(self.project.id),
            },
            format="json",
            HTTP_X_ORGANIZATION_ID=str(self.organization.id),
        )
        self.assertEqual(response.status_code, 201, response.data)
        generated = PlatformReport.objects.get(id=response.data["id"])
        self.assertEqual(generated.organization, self.organization)
        self.assertEqual(generated.created_by, self.owner)
