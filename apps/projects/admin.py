from django.contrib import admin

from .models import Project


@admin.register(Project)
class ProjectAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "team", "status", "created_by", "updated_at")
    list_filter = ("organization", "status")
    search_fields = ("name", "description")

# Register your models here.
