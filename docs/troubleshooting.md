# Troubleshooting

## Local setup

- **Django reports an empty or insecure secret key:** set a generated
  `DJANGO_SECRET_KEY` in the ignored `.env` file. Do not put it in
  `.env.example`.
- **Migrations fail:** run `python manage.py check`,
  `python manage.py showmigrations`, then apply with `python manage.py migrate`.
  Do not delete the database to bypass migration errors.
- **Problem catalog is empty:** run
  `python manage.py seed_problem_catalog` and verify the command reports the
  expected seeded records.
- **Email is not delivered:** the local console backend writes messages to the
  runserver console. Production requires a configured SMTP backend and valid
  provider credentials.
- **AI reports no configured provider:** this is expected by default. AI
  environment values are placeholders and no external adapter is active.

## Docker Compose and HTTPS

- **Compose says `POSTGRES_PASSWORD` is missing:** copy `.env.example` to `.env`
  and generate a URL-safe password. Never commit the resulting `.env`.
- **Nginx exits because certificates are missing:** place valid
  `fullchain.pem` and `privkey.pem` files in `deployment/certs/`; check domain
  names in `deployment/nginx.conf`.
- **Django returns `DisallowedHost`:** include the request host in
  `DJANGO_ALLOWED_HOSTS` and set `HEALTHCHECK_HOST` to one of those allowed
  hosts.
- **Web is unhealthy:** inspect `docker compose logs web db redis`, verify that
  PostgreSQL and Redis are healthy, and confirm the secret/host settings.
- **Static files are missing:** the web service runs `collectstatic` at startup.
  Inspect its logs and confirm that the shared static volume is mounted in both
  web and Nginx.
- **Celery worker is unhealthy or jobs remain queued:** check Redis health, the
  Celery worker logs, task retries, and database availability. A queued job is
  not a completed job.
- **Deployment smoke check fails:** run
  `BASE_URL=https://your-domain.example sh scripts/deployment_smoke.sh`, check
  TLS certificate validity, then inspect Nginx and web logs.

## Backup, restore, and workers

- Use `sh scripts/backup.sh` to produce database and media archives.
- Database restore is destructive and requires the explicit
  `RESTORE_CONFIRM=<database-name>` value. Follow the restore script's safety
  backup and downtime instructions.
- Media restore refuses to overwrite a non-empty media volume; use a fresh,
  verified target volume.
- Celery background workers are separate from isolated execution workers.
  Arbitrary code execution is intentionally unavailable until a secure
  execution worker and protocol are implemented.

See the [deployment guide](deployment.md), [testing guide](testing.md), and
[worker deployment guide](worker-deployment.md) for procedures and current
feature boundaries.
