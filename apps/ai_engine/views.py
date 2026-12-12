from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render

from apps.organizations.models import Organization
from apps.problems.models import Problem

from .forms import AIProviderConfigForm
from .models import AIProviderConfig, AIUsageRecord, ProblemAnalysis
from services.ai.providers import AIRequestService, DisabledAIProvider
from apps.accounts.permissions import is_platform_super_admin, has_organization_permission


def accessible_org_ids(user):
    if is_platform_super_admin(user):
        return Organization.objects.values_list("id", flat=True)
    return Organization.objects.filter(
        memberships__user=user,
        memberships__is_active=True,
        is_active=True,
    ).values_list("id", flat=True)


@login_required
def ai_config(request):
    if not is_platform_super_admin(request.user):
        organizations = Organization.objects.filter(
            id__in=accessible_org_ids(request.user),
            memberships__role__in=[
                "owner",
                "admin",
            ],
            memberships__user=request.user,
            memberships__is_active=True,
        ).distinct()
    else:
        organizations = Organization.objects.all()
    organization_id = request.GET.get("organization")
    organization = organizations.filter(id=organization_id).first() if organization_id else organizations.first()
    configs = AIProviderConfig.objects.filter(
        organization_id__in=accessible_org_ids(request.user),
    )
    if organization is None:
        return render(request, "ai_engine/config.html", {"configs": configs, "organizations": organizations})
    if request.method == "POST":
        form = AIProviderConfigForm(request.POST)
        if form.is_valid():
            config = form.save(commit=False)
            config.organization = organization
            if not config.authorization_confirmed:
                messages.error(request, "External processing requires explicit authorization.")
            else:
                config.save()
                messages.success(request, "AI provider configuration saved.")
                return redirect(f"{request.path}?organization={organization.id}")
    else:
        form = AIProviderConfigForm()
    return render(
        request,
        "ai_engine/config.html",
        {
            "organizations": organizations,
            "organization": organization,
            "configs": configs,
            "form": form,
        },
    )


@login_required
def start_analysis(request, problem_id):
    organization_ids = accessible_org_ids(request.user)
    problem = get_object_or_404(
        Problem,
        id=problem_id,
        organization_id__in=organization_ids,
    )
    if not has_organization_permission(request.user, problem.organization, "problem.analyze"):
        raise PermissionDenied
    analysis = ProblemAnalysis.objects.create(
        organization=problem.organization,
        problem=problem,
        status=ProblemAnalysis.Status.RUNNING,
        created_by=request.user,
    )
    config = AIProviderConfig.objects.filter(
        organization=problem.organization,
        is_active=True,
        authorization_confirmed=True,
    ).first()
    try:
        if config is None:
            result = AIRequestService(DisabledAIProvider()).analyze(problem)
        else:
            # External provider integration is intentionally adapter-only until credentials
            # and a safe provider implementation are explicitly deployed.
            result = AIRequestService(DisabledAIProvider()).analyze(problem)
            analysis.provider_config = config
        analysis.result = result
        analysis.status = ProblemAnalysis.Status.COMPLETED
        analysis.save()
        messages.success(request, "Problem analysis completed using the safe manual fallback.")
    except ValueError as exc:
        analysis.status = ProblemAnalysis.Status.FAILED
        analysis.error_message = str(exc)
        analysis.save()
        messages.error(request, f"Analysis failed safely: {exc}")
    return redirect("problem_analysis_detail", problem_id=problem.id)


@login_required
def problem_analysis_detail(request, problem_id):
    problem = get_object_or_404(
        Problem,
        id=problem_id,
        organization_id__in=accessible_org_ids(request.user),
    )
    analyses = problem.analyses.select_related("provider_config").order_by("-created_at")
    usage = AIUsageRecord.objects.filter(
        organization=problem.organization,
    ).order_by("-created_at")[:20]
    return render(
        request,
        "ai_engine/analysis.html",
        {"problem": problem, "analyses": analyses, "usage": usage},
    )

# Create your views here.
