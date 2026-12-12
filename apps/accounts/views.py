import logging
import socket
import smtplib

from django.contrib.auth.decorators import login_required
from django.contrib import messages
from django.conf import settings
from django.db import transaction
from django.http import HttpResponseRedirect
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.translation import check_for_language, gettext as _
from django.db.models import Count, Q
from django.shortcuts import redirect, render
from allauth.account.views import (
    ConfirmEmailVerificationCodeView,
    SignupView as AllauthSignupView,
)

from apps.organizations.models import Organization
from apps.projects.models import Project
from apps.accounts.permissions import is_platform_super_admin
from apps.problems.models import Problem
from apps.ai_engine.models import ProblemAnalysis
from apps.audit.models import AuditLog
from apps.workspace.models import Solution, ExecutionJob, TestResult, PlatformReport
from apps.problem_catalog.models import ProblemTemplate
from django.core.paginator import Paginator
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from .forms import ProfileForm

logger = logging.getLogger(__name__)


class SignupView(AllauthSignupView):
    def form_valid(self, form):
        try:
            with transaction.atomic():
                return super().form_valid(form)
        except (
            smtplib.SMTPException,
            ConnectionError,
            TimeoutError,
            socket.gaierror,
        ):
            logger.exception("Email verification delivery failed during signup")
            form.add_error(
                None,
                _("We could not send your verification code. Please try again later."),
            )
            return self.form_invalid(form)


class SignupEmailVerificationCodeView(ConfirmEmailVerificationCodeView):
    def _verify_form_valid(self, form):
        if self.stage and self.stage.login.signup:
            self._process.finish()
            return self.stage.abort()
        return super()._verify_form_valid(form)


def home(request):
    return render(
        request,
        "public/home.html",
        {
            "catalog_problem_count": ProblemTemplate.objects.filter(is_active=True).count(),
            "solution_count": Solution.objects.count(),
            "organization_count": Organization.objects.filter(is_active=True).count(),
        },
    )


def set_preferred_language(request):
    if request.method != "POST":
        return HttpResponseRedirect("/")

    language = request.POST.get("language", "")
    supported = {code for code, _label in settings.LANGUAGES}
    if language not in supported or not check_for_language(language):
        messages.error(request, "Unsupported language.")
        language = settings.LANGUAGE_CODE

    request.session[settings.LANGUAGE_COOKIE_NAME] = language

    if request.user.is_authenticated:
        request.user.preferred_language = language
        request.user.save(update_fields=["preferred_language"])

    next_url = request.POST.get("next") or "/"
    if not url_has_allowed_host_and_scheme(
        url=next_url,
        allowed_hosts={request.get_host()},
        require_https=request.is_secure(),
    ):
        next_url = "/"

    messages.success(
        request,
        "Language changed to Bangla." if language == "bn" else "Language changed to English.",
    )
    response = HttpResponseRedirect(next_url)
    response.set_cookie(settings.LANGUAGE_COOKIE_NAME, language)
    return response


def public_page(request, template_name):
    if template_name == "contact" and request.method == "POST":
        name = request.POST.get("name", "").strip()
        email = request.POST.get("email", "").strip()
        message = request.POST.get("message", "").strip()
        if name and email and message:
            messages.success(request, "Your message was recorded. Support will follow up securely.")
        else:
            messages.error(request, "Please complete name, email and message.")
    return render(request, f"public/{template_name}.html")


@login_required
def dashboard(request):
    if is_platform_super_admin(request.user):
        organization_ids = Organization.objects.values_list("id", flat=True)
        projects = Project.objects.all()
    else:
        organization_ids = Organization.objects.filter(
            memberships__user=request.user,
            memberships__is_active=True,
            is_active=True,
        ).values_list("id", flat=True)
        projects = Project.objects.filter(organization_id__in=organization_ids)
    problems = Problem.objects.filter(organization_id__in=organization_ids)
    project_filter = request.GET.get("project", "")
    if project_filter:
        projects = projects.filter(id=project_filter)
        problems = problems.filter(project_id=project_filter)
    date_from = request.GET.get("date_from", "")
    date_to = request.GET.get("date_to", "")
    if date_from:
        projects = projects.filter(created_at__date__gte=date_from)
        problems = problems.filter(created_at__date__gte=date_from)
    if date_to:
        projects = projects.filter(created_at__date__lte=date_to)
        problems = problems.filter(created_at__date__lte=date_to)
    analyses = ProblemAnalysis.objects.filter(
        organization_id__in=organization_ids
    )
    if date_from:
        analyses = analyses.filter(created_at__date__gte=date_from)
    if date_to:
        analyses = analyses.filter(created_at__date__lte=date_to)
    activities = AuditLog.objects.filter(
        organization_id__in=organization_ids
    ).order_by("-created_at")[:10]
    solutions = Solution.objects.filter(organization_id__in=organization_ids)
    jobs = ExecutionJob.objects.filter(organization_id__in=organization_ids)
    test_results = TestResult.objects.filter(run__suite__solution__organization_id__in=organization_ids)
    reports = PlatformReport.objects.filter(organization_id__in=organization_ids)
    context = {
        "organizations": Organization.objects.filter(id__in=organization_ids),
        "projects": projects,
        "project_count": projects.count(),
        "organization_count": organization_ids.count(),
        "problem_count": problems.count(),
        "analysis_count": analyses.filter(status="running").count(),
        "active_solution_count": solutions.exclude(status__in=["approved", "rejected", "delivered"]).count(),
        "running_job_count": jobs.filter(status="running").count() + jobs.filter(status="queued").count(),
        "passed_test_count": test_results.filter(status="passed").count(),
        "failed_test_count": test_results.filter(status="failed").count(),
        "recent_activities": activities,
        "recent_reports": reports.order_by("-created_at")[:10],
        "project_status": projects.values("status").annotate(count=Count("id")).order_by("status"),
        "date_from": date_from,
        "date_to": date_to,
        "project_filter": project_filter,
    }
    return render(request, "dashboard.html", context)


@login_required
def profile(request):
    if request.method == "POST":
        form = ProfileForm(request.POST, instance=request.user)
        if form.is_valid():
            form.save()
            request.session[settings.LANGUAGE_COOKIE_NAME] = request.user.preferred_language
            messages.success(request, "Profile updated successfully.")
    else:
        form = ProfileForm(instance=request.user)
    return render(
        request,
        "accounts/profile.html",
        {
            "form": form,
            "login_history": request.user.login_history.all()[:10],
        },
    )


@login_required
def admin_dashboard(request):
    if not is_platform_super_admin(request.user):
        raise PermissionDenied
    users = get_user_model().objects.all()
    organizations = Organization.objects.all()
    return render(
        request,
        "administration/dashboard.html",
        {
            "user_count": users.count(),
            "organization_count": organizations.count(),
            "project_count": Project.objects.count(),
            "problem_count": Problem.objects.count(),
            "job_count": ExecutionJob.objects.count(),
            "audit_count": AuditLog.objects.count(),
        },
    )


@login_required
def admin_users(request):
    if not is_platform_super_admin(request.user):
        raise PermissionDenied
    UserModel = get_user_model()
    query = request.GET.get("q", "").strip()
    users = UserModel.objects.all()
    if query:
        users = users.filter(
            Q(username__icontains=query)
            | Q(email__icontains=query)
            | Q(first_name__icontains=query)
            | Q(last_name__icontains=query)
        )
    if request.method == "POST":
        user = users.filter(id=request.POST.get("user")).first()
        action = request.POST.get("action")
        if user:
            if action == "suspend":
                user.is_suspended = True
                user.save(update_fields=["is_suspended", "is_active"])
                messages.success(request, f"{user.username} suspended.")
            elif action == "restore":
                user.is_suspended = False
                user.save(update_fields=["is_suspended", "is_active"])
                messages.success(request, f"{user.username} restored.")
        return redirect("admin_users")
    users = Paginator(users.order_by("username"), 20).get_page(request.GET.get("page"))
    return render(request, "administration/users.html", {"users": users, "query": query})


@login_required
def admin_organizations(request):
    if not is_platform_super_admin(request.user):
        raise PermissionDenied
    query = request.GET.get("q", "").strip()
    organizations = Organization.objects.all()
    if query:
        organizations = organizations.filter(
            Q(name__icontains=query) | Q(slug__icontains=query)
        )
    organizations = Paginator(
        organizations.order_by("name"),
        20,
    ).get_page(request.GET.get("page"))
    return render(
        request,
        "administration/organizations.html",
        {"organizations": organizations, "query": query},
    )


@login_required
def admin_audit(request):
    if not is_platform_super_admin(request.user):
        raise PermissionDenied
    logs = AuditLog.objects.select_related("user", "organization").order_by("-created_at")
    action = request.GET.get("action", "").strip()
    if action:
        logs = logs.filter(action__icontains=action)
    logs = Paginator(logs, 25).get_page(request.GET.get("page"))
    return render(request, "administration/audit.html", {"logs": logs, "action": action})

# Create your views here.
