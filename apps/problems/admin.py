from django.contrib import admin

from .models import Problem, ProblemAttachment


class ProblemAttachmentInline(admin.TabularInline):
    model = ProblemAttachment
    extra = 0


@admin.register(Problem)
class ProblemAdmin(admin.ModelAdmin):
    list_display = ("title", "organization", "project", "category", "priority", "status", "created_at")
    list_filter = ("organization", "category", "priority", "status")
    search_fields = ("title", "description")
    inlines = (ProblemAttachmentInline,)

# Register your models here.
