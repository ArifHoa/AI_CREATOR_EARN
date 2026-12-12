from django.core.management.base import BaseCommand
from django.utils import timezone
from datetime import timedelta

from apps.organizations.models import DataRetentionPolicy
from apps.problems.models import Problem
from apps.ai_engine.models import ProblemAnalysis
from apps.attachments.models import Attachment


class Command(BaseCommand):
    help = "Apply organization data retention policies."

    def handle(self, *args, **options):
        count = 0
        now = timezone.now()
        for policy in DataRetentionPolicy.objects.filter(is_active=True).select_related("organization"):
            if policy.attachment_days:
                cutoff = now - timedelta(days=policy.attachment_days)
                for attachment in Attachment.objects.filter(
                    organization_id=policy.organization_id,
                    created_at__lt=cutoff,
                ):
                    if attachment.file:
                        attachment.file.delete(save=False)
                    attachment.delete()
                    count += 1
            if policy.analysis_days:
                cutoff = now - timedelta(days=policy.analysis_days)
                count += ProblemAnalysis.objects.filter(
                    organization=policy.organization,
                    created_at__lt=cutoff,
                ).count()
                ProblemAnalysis.objects.filter(
                    organization=policy.organization,
                    created_at__lt=cutoff,
                ).delete()
        self.stdout.write(self.style.SUCCESS(f"Retention processing completed for {count} records/files."))
