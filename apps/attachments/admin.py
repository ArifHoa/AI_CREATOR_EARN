from django.contrib import admin

from .models import Attachment


@admin.register(Attachment)
class AttachmentAdmin(admin.ModelAdmin):
    list_display = ("original_name", "organization_id", "uploaded_by", "size", "malware_status", "created_at")
    list_filter = ("malware_status",)
    search_fields = ("original_name",)

# Register your models here.
