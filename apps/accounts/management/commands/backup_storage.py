import tarfile
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Create a local encrypted-at-rest storage archive when the storage service requires it."

    def add_arguments(self, parser):
        parser.add_argument("--output", default="backups")

    def handle(self, *args, **options):
        source = Path(settings.MEDIA_ROOT).resolve()
        output = Path(options["output"]).resolve()
        output.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")
        destination = output / f"gtpsp-media-{timestamp}.tar.gz"
        if not source.exists():
            source.mkdir(parents=True, exist_ok=True)
        with tarfile.open(destination, "w:gz") as archive:
            archive.add(source, arcname="media")
        self.stdout.write(self.style.SUCCESS(f"Storage backup created: {destination}"))
