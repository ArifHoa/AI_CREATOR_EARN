import shutil
import subprocess

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Scan requirements.txt for known dependency vulnerabilities using pip-audit."

    def handle(self, *args, **options):
        if shutil.which("pip-audit") is None:
            raise CommandError(
                "pip-audit is not installed. Install it separately with "
                "'python -m pip install pip-audit'."
            )
        try:
            subprocess.run(
                ["pip-audit", "-r", "requirements.txt"],
                check=True,
            )
        except subprocess.CalledProcessError as exc:
            raise CommandError("Dependency vulnerabilities were detected.") from exc
        self.stdout.write(self.style.SUCCESS("Dependency scan completed."))
