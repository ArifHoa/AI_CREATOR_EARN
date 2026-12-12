# Environment configuration

`.env.example` documents the variables used by local development and Docker
Compose. Copy it to `.env`, replace required values locally, and never commit
`.env` or paste production credentials into source control. `.dockerignore`
also excludes environment files from application image builds.

## Required production values

- `DJANGO_SECRET_KEY`: generate a unique value outside the repository, for
  example with `openssl rand -hex 48`.
- `DJANGO_DEBUG`: set to `false` in production.
- `DJANGO_ALLOWED_HOSTS`: comma-separated public host names.
- `HEALTHCHECK_HOST`: one host name from `DJANGO_ALLOWED_HOSTS`; the web
  readiness probe sends it as the HTTP Host header.
- `POSTGRES_PASSWORD`: generate a unique URL-safe value, for example
  `openssl rand -hex 32`. Compose uses it to create the private PostgreSQL
  connection string.
- `POSTGRES_DB` and `POSTGRES_USER`: PostgreSQL database and role names.

Compose overrides `DATABASE_URL` and `REDIS_URL` inside its application
containers to use the private `db` and `redis` services. The SQLite and localhost
values in the example are for local development only. PostgreSQL and Redis have
no published host ports.

## Application and service settings

- `DJANGO_LANGUAGE_CODE`, `DJANGO_TIME_ZONE`: default interface locale and time
  zone.
- `WEB_CONCURRENCY`, `WEB_TIMEOUT`, `CELERY_CONCURRENCY`: process settings for
  Gunicorn and the Celery task worker. These are starting values; load-test and
  tune them for the VPS and workload.
- `EMAIL_BACKEND`, `EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`,
  `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `EMAIL_USE_SSL`, `EMAIL_TIMEOUT`, and
  `DEFAULT_FROM_EMAIL`: use the console backend locally; configure the Django
  SMTP backend and a mail provider for production verification and reset email.
- `DATA_RETENTION_DAYS`: retention policy input.
- `STORAGE_ENCRYPTION_AT_REST`: configuration metadata only; setting it does
  not encrypt files or Docker volumes. Configure encryption in the storage or
  infrastructure layer.

## Reserved integration variables

`AI_PROVIDER`, `AI_MODEL`, and `AI_API_KEY` are included for future provider
adapters. The current provider configuration is organization-scoped in the
database, and no external adapter consumes these global environment values.
Filling them does not enable external AI processing; do not put a real key here
until an authorized integration is implemented and its organization data
disclosure controls are verified.

`STORAGE_BACKEND` currently documents the local media storage in use; no
alternative cloud storage backend is configured. `EXECUTION_BACKEND`,
`EXECUTION_WORKER_URL`, and `EXECUTION_WORKER_TOKEN` are reserved: a deployable
isolated execution worker is not currently implemented. Worker credentials are
not to be enabled through these placeholders. `WORKER_HMAC_SECRET` is a
legacy/future integration setting and is not a substitute for per-worker
registration credentials.
