from django.shortcuts import get_object_or_404, render
from django.db.models import Q
from django.core.paginator import Paginator

from .models import ProblemCategory, ProblemTemplate


def catalog(request):
    templates = ProblemTemplate.objects.filter(is_active=True).select_related("category")
    query = request.GET.get("q", "").strip()
    category = request.GET.get("category")
    solution_type = request.GET.get("solution_type")
    complexity = request.GET.get("complexity")
    risk = request.GET.get("risk")
    technology = request.GET.get("technology", "").strip()
    if query:
        templates = templates.filter(
            Q(title__icontains=query)
            | Q(explanation__icontains=query)
            | Q(required_technologies__icontains=query)
        )
    if category:
        templates = templates.filter(category__slug=category)
    if solution_type:
        templates = templates.filter(solution_type=solution_type)
    if complexity:
        templates = templates.filter(complexity=complexity)
    if risk:
        templates = templates.filter(risk_level=risk)
    if technology:
        templates = templates.filter(required_technologies__icontains=technology)
    templates = Paginator(templates, 12).get_page(request.GET.get("page"))
    return render(
        request,
        "problem_catalog/catalog.html",
        {
            "templates": templates,
            "categories": ProblemCategory.objects.all(),
            "solution_types": ProblemTemplate.SolutionType.choices,
            "risks": ProblemTemplate.Risk.choices,
        },
    )


def template_detail(request, slug):
    template = get_object_or_404(
        ProblemTemplate,
        slug=slug,
        is_active=True,
    )
    related = ProblemTemplate.objects.filter(
        category=template.category,
        is_active=True,
    ).exclude(pk=template.pk)[:5]
    return render(
        request,
        "problem_catalog/detail.html",
        {"template": template, "related": related},
    )

# Create your views here.
