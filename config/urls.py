from django.contrib import admin
from django.conf import settings
from django.conf.urls.i18n import i18n_patterns
from django.conf.urls.static import static
from django.urls import include, path
from django.views.generic import RedirectView

from config.health import health_check
from config.error_views import debug_safe_not_found
from apps.accounts.views import (
    admin_audit,
    admin_dashboard,
    admin_organizations,
    admin_users,
    dashboard,
    home,
    profile,
    public_page,
    SignupEmailVerificationCodeView,
    SignupView,
)
from apps.accounts.views import set_preferred_language

urlpatterns = [
    path('healthz/', health_check, name='healthz'),
    path('admin/', admin.site.urls),
    path('api/v1/', include('apps.api.urls')),
    path('private-files/attachments/', include('apps.attachments.urls')),
    path('accounts/signup/', SignupView.as_view(), name='account_signup'),
    path(
        'accounts/confirm-email/',
        SignupEmailVerificationCodeView.as_view(),
        name='account_email_verification_sent',
    ),
    path('accounts/', include('allauth.urls')),
    path('i18n/setlang/', set_preferred_language, name='set_language'),
    path('i18n/', include('django.conf.urls.i18n')),
]

urlpatterns += i18n_patterns(
    path('', home, name='home'),
    path('about/', public_page, {'template_name': 'about'}, name='about'),
    path('features/', public_page, {'template_name': 'features'}, name='features'),
    path('how-it-works/', public_page, {'template_name': 'how_it_works'}, name='how_it_works'),
    path('contact/', public_page, {'template_name': 'contact'}, name='contact'),
    path('privacy/', public_page, {'template_name': 'privacy'}, name='privacy'),
    path('terms/', public_page, {'template_name': 'terms'}, name='terms'),
    path('dashboard/', dashboard, name='dashboard'),
    path('profile/', profile, name='profile'),
    path('organizations/', include('apps.organizations.urls')),
    path('teams/', include('apps.teams.urls')),
    path('projects/', include('apps.projects.urls')),
    path('catalog/', include('apps.problem_catalog.urls')),
    path('problems/', include('apps.problems.urls')),
    path('ai/', include('apps.ai_engine.urls')),
    path('workspace/', include('apps.workspace.urls')),
    path('platform/admin/', admin_dashboard, name='admin_dashboard'),
    path('platform/users/', admin_users, name='admin_users'),
    path('platform/organizations/', admin_organizations, name='admin_organizations'),
    path('platform/audit/', admin_audit, name='admin_audit'),
    prefix_default_language=False,
)

urlpatterns += [
    path(
        "platform/",
        RedirectView.as_view(pattern_name="admin_dashboard", permanent=False),
        name="platform_root",
    ),
]

urlpatterns += [
    path("<path:unused_path>", debug_safe_not_found, name="catch_all_not_found"),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)

handler400 = "config.error_views.bad_request"
handler403 = "config.error_views.permission_denied"
handler404 = "config.error_views.page_not_found"
handler500 = "config.error_views.server_error"
