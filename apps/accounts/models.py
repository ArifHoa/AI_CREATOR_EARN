import uuid

from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    class PlatformRole(models.TextChoices):
        SUPER_ADMIN = "super_admin", "Platform Super Administrator"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    platform_role = models.CharField(
        max_length=32,
        choices=PlatformRole.choices,
        blank=True,
        default="",
    )
    preferred_language = models.CharField(
        max_length=5,
        choices=(("en", "English"), ("bn", "Bangla")),
        default="en",
    )
    is_suspended = models.BooleanField(default=False)
    phone = models.CharField(max_length=32, blank=True)
    deletion_requested_at = models.DateTimeField(null=True, blank=True)
    deleted_at = models.DateTimeField(null=True, blank=True)

    def save(self, *args, **kwargs):
        if self.pk:
            previous = type(self).objects.filter(pk=self.pk).values("is_suspended").first()
            if previous and previous["is_suspended"] and not self.is_suspended:
                self.is_active = True
        if self.is_suspended:
            self.is_active = False
        super().save(*args, **kwargs)


class LoginHistory(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="login_history",
    )
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=512, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("-created_at",)


# Create your models here.
