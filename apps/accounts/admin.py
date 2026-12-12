from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import LoginHistory, User


@admin.register(User)
class CustomUserAdmin(UserAdmin):
    fieldsets = UserAdmin.fieldsets + (
        ("Platform", {
            "fields": (
                "preferred_language",
                "phone",
                "platform_role",
                "is_suspended",
            )
        }),
    )


@admin.register(LoginHistory)
class LoginHistoryAdmin(admin.ModelAdmin):
    list_display = ("user", "ip_address", "created_at")
    list_filter = ("created_at",)

# Register your models here.
