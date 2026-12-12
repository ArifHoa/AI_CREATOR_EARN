# Installation guide

## Local development on Windows

Prerequisites: Python 3.12, Git, and PowerShell. From the project root:

```powershell
python -m venv .venv
.\\.venv\\Scripts\\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Generate a development key and set the printed value as `DJANGO_SECRET_KEY` in
`.env`:

```powershell
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

For local development, keep `DJANGO_DEBUG=true`,
`DATABASE_URL=sqlite:///db.sqlite3`, and the console email backend. Then migrate,
load the 100 problem templates, create an administrator, and run Django:

```powershell
python manage.py migrate
python manage.py seed_problem_catalog
python manage.py createsuperuser
python manage.py runserver
```

Open `http://127.0.0.1:8000/`. Run automated checks with:

```powershell
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
```

Authentication pages are provided by django-allauth under `/accounts/`.
Signup requires a six-digit email verification code before the user is sent to
the login page; regular signup accounts do not receive staff or administrator
privileges. Login uses email and password. Password recovery also verifies
email ownership with a six-digit code before showing the new-password form.
Codes expire after ten minutes. MFA routes are available through allauth.
Configure and verify SMTP before relying on production email delivery.
Organization owners and administrators can invite members from an organization
page; invitations expire after seven days and must be accepted by a signed-in
account with a verified matching email address. API registration also requires
the emailed code, submitted to `/api/v1/auth/verify-email/` using the same
session.

The local application can use SQLite without Redis for basic web workflows.
Celery-backed analysis and other background tasks require a reachable Redis
service and a running Celery worker. AI, external storage, malware scanning, and
isolated code execution remain disabled unless their documented integrations
are implemented and configured.

## Production installation

Use the [Ubuntu 24.04 deployment guide](deployment.md) for Docker Engine,
PostgreSQL, Redis, Nginx, TLS, production secrets, service startup, migrations,
and backup/restore. Do not copy production credentials into `.env.example` or
commit `.env`.
