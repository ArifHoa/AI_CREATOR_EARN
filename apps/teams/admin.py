from django.contrib import admin

from .models import Team, TeamMembership


@admin.register(Team)
class TeamAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "created_at")
    list_filter = ("organization",)


@admin.register(TeamMembership)
class TeamMembershipAdmin(admin.ModelAdmin):
    list_display = ("team", "user", "role", "is_active", "joined_at")
    list_filter = ("role", "is_active", "team__organization")
    search_fields = ("team__name", "user__username", "user__email")

# Register your models here.
