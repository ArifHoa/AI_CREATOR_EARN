from django.urls import path
from rest_framework.routers import DefaultRouter
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from .privacy_views import AccountDeletionAPIView, AccountExportAPIView, OrganizationExportAPIView, WorkerHeartbeatAPIView

from .views import (
    AIAnalysisViewSet,
    AIProviderViewSet,
    AttachmentViewSet,
    BillingViewSet,
    CodeWorkspaceViewSet,
    ExecutionViewSet,
    LoginAPIView,
    LogoutAPIView,
    MeAPIView,
    NotificationViewSet,
    OrganizationInvitationAPIView,
    OrganizationMemberViewSet,
    OrganizationViewSet,
    ProblemCategoryViewSet,
    ProblemTemplateViewSet,
    ProblemViewSet,
    ProjectViewSet,
    RegisterAPIView,
    ReportViewSet,
    ReviewViewSet,
    SolutionVersionViewSet,
    SolutionViewSet,
    TeamViewSet,
    TestCaseViewSet,
    TestResultViewSet,
    TestRunViewSet,
    TestSuiteViewSet,
    UsageAPIView,
    WorkspaceFileViewSet,
    DataAnalysisAPIView,
    SecurityAPIView,
    AIUsageViewSet,
    SolutionFileViewSet,
    VerifyRegistrationEmailAPIView,
)


router = DefaultRouter()
router.register("organizations", OrganizationViewSet, basename="organization")
router.register("teams", TeamViewSet, basename="team")
router.register("projects", ProjectViewSet, basename="project")
router.register("problem-categories", ProblemCategoryViewSet, basename="problem-category")
router.register("problem-catalog", ProblemTemplateViewSet, basename="problem-catalog")
router.register("problems", ProblemViewSet, basename="problem")
router.register("attachments", AttachmentViewSet, basename="attachment")
router.register("ai/analyses", AIAnalysisViewSet, basename="ai-analysis")
router.register("ai/usage", AIUsageViewSet, basename="ai-usage")
router.register("solutions/versions", SolutionVersionViewSet, basename="solution-version")
router.register("solutions/files", SolutionFileViewSet, basename="solution-file")
router.register("workspaces/files", WorkspaceFileViewSet, basename="workspace-file")
router.register("ai", AIProviderViewSet, basename="ai-provider")
router.register("solutions", SolutionViewSet, basename="solution")
router.register("workspaces", CodeWorkspaceViewSet, basename="workspace")
router.register("execution", ExecutionViewSet, basename="execution")
router.register("testing/suites", TestSuiteViewSet, basename="test-suite")
router.register("testing/cases", TestCaseViewSet, basename="test-case")
router.register("testing/runs", TestRunViewSet, basename="test-run")
router.register("testing/results", TestResultViewSet, basename="test-result")
router.register("reports", ReportViewSet, basename="report")
router.register("reviews", ReviewViewSet, basename="review")
router.register("notifications", NotificationViewSet, basename="notification")
router.register("billing", BillingViewSet, basename="billing")

urlpatterns = [
    path("auth/export/", AccountExportAPIView.as_view(), name="api-auth-export"),
    path("auth/delete/", AccountDeletionAPIView.as_view(), name="api-auth-delete"),
    path("organizations/<uuid:organization_id>/export/", OrganizationExportAPIView.as_view(), name="api-organization-export"),
    path("execution/worker/heartbeat/", WorkerHeartbeatAPIView.as_view(), name="api-worker-heartbeat"),
    path("auth/register/", RegisterAPIView.as_view(), name="api-auth-register"),
    path("auth/verify-email/", VerifyRegistrationEmailAPIView.as_view(), name="api-auth-verify-email"),
    path("auth/login/", LoginAPIView.as_view(), name="api-auth-login"),
    path("auth/logout/", LogoutAPIView.as_view(), name="api-auth-logout"),
    path("auth/me/", MeAPIView.as_view(), name="api-auth-me"),
    path("auth/", MeAPIView.as_view(), name="api-auth"),
    path("organizations/invitations/", OrganizationInvitationAPIView.as_view(), name="api-organization-invitations"),
    path("organizations/members/", OrganizationMemberViewSet.as_view({"get": "list", "post": "create"}), name="organization-member-list"),
    path("billing/usage/", UsageAPIView.as_view(), name="api-billing-usage"),
    path("data-analysis/", DataAnalysisAPIView.as_view(), name="api-data-analysis"),
    path("security/", SecurityAPIView.as_view(), name="api-security"),
    path("schema/", SpectacularAPIView.as_view(), name="api-schema"),
    path("docs/", SpectacularSwaggerView.as_view(url_name="api-schema"), name="api-docs"),
]
urlpatterns += router.urls
