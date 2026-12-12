from django.contrib import admin

from .models import ProblemCategory, ProblemTemplate


@admin.register(ProblemCategory)
class ProblemCategoryAdmin(admin.ModelAdmin):
    list_display = ("name", "slug", "sort_order")
    prepopulated_fields = {"slug": ("name",)}


@admin.register(ProblemTemplate)
class ProblemTemplateAdmin(admin.ModelAdmin):
    list_display = ("problem_id", "title", "category", "risk_level", "complexity", "is_active")
    list_filter = ("category", "risk_level", "complexity", "solution_type", "is_active")
    search_fields = ("title", "explanation", "required_technologies")
    prepopulated_fields = {"slug": ("title",)}

# Register your models here.
