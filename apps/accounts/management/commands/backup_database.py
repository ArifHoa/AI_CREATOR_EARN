import os
import shutil
import subprocess
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create a local database backup. PostgreSQL uses pg_dump; SQLite copies the database file."

    def add_arguments(self, parser):
        parser.add_argument("--output", default="backups")

    def handle(self, *args, **options):
        from django.conf import settings

        output = Path(options["output"]).resolve()
        output.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.utcnow().strftime("%Y%m%d-%H%M%S")

        engine = settings.DATABASES["default"]["ENGINE"]
        if engine == "django.db.backends.sqlite3":
            source = Path(settings.DATABASES["default"]["NAME"]).resolve()
            destination = output / f"gtpsp-{timestamp}.sqlite3"
            shutil.copy2(source, destination)
        elif engine in ("django.db.backends.postgresql", "django.db.backends.postgresql_psycopg2"):
            database_url = os.environ.get("DATABASE_URL", "")
            parsed = urlparse(database_url)
            if parsed.scheme not in ("postgres", "postgresql"):
                raise CommandError("DATABASE_URL must be a PostgreSQL URL.")
            destination = output / f"gtpsp-{timestamp}.sql"
            env = os.environ.copy()
            env["PGPASSWORD"] = parsed.password or ""
            command = [
                "pg_dump",
                "--host", parsed.hostname or "localhost",
                "--port", str(parsed.port or 5432),
                "--username", parsed.username or "",
                "--dbname", parsed.path.lstrip("/"),
                "--format=custom",
                "--file", str(destination),
            ]
            try:
                subprocess.run(command, env=env, check=True)
            except FileNotFoundError as exc:
                raise CommandError("pg_dump is not installed.") from exc
        else:
            raise CommandError("Unsupported database engine.")

        self.stdout.write(self.style.SUCCESS(f"Database backup created: {destination}"))
