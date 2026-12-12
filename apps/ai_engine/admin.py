from django.contrib import admin

from .models import AIProviderConfig, AIUsageRecord, ProblemAnalysis


@admin.register(AIProviderConfig)
class AIProviderConfigAdmin(admin.ModelAdmin):
    list_display = ("name", "organization", "provider", "model", "is_active", "authorization_confirmed")
    list_filter = ("provider", "is_active", "authorization_confirmed")


@admin.register(ProblemAnalysis)
class ProblemAnalysisAdmin(admin.ModelAdmin):
    list_display = ("problem", "organization", "status", "created_by", "created_at")
    list_filter = ("status", "organization")


@admin.register(AIUsageRecord)
class AIUsageRecordAdmin(admin.ModelAdmin):
    list_display = ("organization", "provider_config", "input_tokens", "output_tokens", "estimated_cost", "created_at")

# Register your models here.
