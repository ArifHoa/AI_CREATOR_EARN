# GTPSP - Global Technology Problem Solving Platform

## Project overview

The project is being delivered in verified development phases. The current
phase-by-phase status and completion criteria are tracked in the
[development roadmap](docs/development-phases.md) and the
[Definition of Done](docs/definition-of-done.md).

## Local setup

For full prerequisites and notes about optional services, see the
[installation guide](docs/installation.md).

```powershell
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
# Generate a local key, then set DJANGO_SECRET_KEY in .env (do not commit it).
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
python manage.py migrate
python manage.py seed_problem_catalog
python manage.py createsuperuser
python manage.py runserver
```

Open http://127.0.0.1:8000/.

## Project structure

- `apps/` contains the Django applications. Python packages use the `apps.*` namespace;
  Django app labels remain stable (for example, `accounts`) to preserve model references
  and migration history.
- `services/` contains provider-independent AI, execution, and storage service interfaces.
- `config/` contains Django and Celery configuration. Templates, static assets, locale
  catalogs, and deployment configuration remain at the project root.
- `requirements/base.txt` is the canonical dependency list; the root `requirements.txt`
  remains the standard installation entry point used by Docker and local setup.
- `.env.example` documents local, Compose, email, and reserved integration settings;
  see [environment configuration](docs/environment.md) before deployment.
- App-specific tests remain beside their owning apps; `tests/` contains project-level tests.
- `scripts/` contains deployment, backup/restore, and smoke-test helpers;
  `docs/` describes architecture and operational procedures.

The existing `workspace` app currently owns solution, execution-job, testing, review, and
reporting models that share a lifecycle. Separate apps should be extracted when those
domains gain independent models and workflows rather than introducing empty placeholder apps.

## Docker setup

For the Ubuntu 24.04 production deployment, follow the full
[deployment runbook](docs/deployment.md). It covers DNS, firewall/SSH hardening,
Docker, secrets, TLS certificates, migrations, backups, restore, updates, and
rollback. The Compose stack requires `.env` and valid certificate files before
its public Nginx service can start.

The optional [worker guide](docs/worker-deployment.md) explains Celery scaling
and the security prerequisites for future isolated execution workers.

## Guides and operational scripts

- [Installation](docs/installation.md) · [API](docs/api.md) ·
  [Security and privacy](docs/security.md) · [Troubleshooting](docs/troubleshooting.md)
- [Environment configuration](docs/environment.md) ·
  [Testing](docs/testing.md) · [Development phases](docs/development-phases.md) ·
  [Definition of Done](docs/definition-of-done.md)
- On Ubuntu, `sudo sh scripts/deploy.sh` performs Compose preflight, build,
  database migration, and startup after `.env` and TLS certificates are ready.
- `sudo sh scripts/backup.sh` creates database and media archives under
  `backups/`. The restore helpers accept a backup path inside that directory;
  database restore requires `RESTORE_CONFIRM=<database-name>` and replaces the
  target database, while media restore only writes into an empty media volume.

The API, AI, execution, security-scanning, payment, and worker deliverables are
at different maturity levels. Consult the roadmap and security/worker guides:
the external AI provider and isolated code-execution worker are not active
production integrations, and no deployment or security certification is
claimed by the presence of configuration interfaces or scripts.

## Tests

```powershell
.\\.venv\\Scripts\\python.exe manage.py check
.\\.venv\\Scripts\\python.exe manage.py makemigrations --check --dry-run
.\\.venv\\Scripts\\python.exe manage.py test
```

See the [testing guide](docs/testing.md) for integration coverage, execution
security-test scope, and the deployed HTTPS smoke check.

