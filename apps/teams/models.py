import uuid

from django.db import models
from django.core.exceptions import ValidationError

from apps.organizations.models import Organization


class Team(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    organization = models.ForeignKey(
        Organization,
        on_delete=models.CASCADE,
        related_name="teams",
    )
    name = models.CharField(max_length=180)
    description = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ("name",)
        constraints = [
            models.UniqueConstraint(
                fields=("organization", "name"),
                name="unique_team_name_per_org",
            )
        ]

# Create your models here.


class TeamMembership(models.Model):
    class Role(models.TextChoices):
        MEMBER = "member", "Member"
        LEADER = "leader", "Team Leader"

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    team = models.ForeignKey(
        Team,
        on_delete=models.CASCADE,
        related_name="memberships",
    )
    user = models.ForeignKey(
        "accounts.User",
        on_delete=models.CASCADE,
        related_name="team_memberships",
    )
    role = models.CharField(max_length=16, choices=Role.choices, default=Role.MEMBER)
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("team", "user"),
                name="unique_team_membership",
            )
        ]
        ordering = ("team__name", "user__username")

    def clean(self):
        super().clean()
        if not self.team_id or not self.user_id:
            return
        from apps.organizations.models import OrganizationMember

        if not OrganizationMember.objects.filter(
            organization_id=self.team.organization_id,
            user_id=self.user_id,
            is_active=True,
        ).exists():
            raise ValidationError({
                "user": "Team members must have an active membership in its organization.",
            })

    def save(self, *args, **kwargs):
        self.full_clean()
        super().save(*args, **kwargs)
