# Production deployment on Ubuntu 24.04

This runbook deploys the application with Docker Compose, Nginx, Django/Gunicorn,
PostgreSQL, Redis, and Celery. The initial sizing recommendation is 4 vCPU, 8 GB
RAM, and 100–160 GB SSD. It is only a starting point: load-test the actual
workload, uploads, AI request volume, and background queues before choosing
production capacity.

## 1. Prepare the VPS and DNS

Create a non-root deployment account with sudo access. Configure the domain's
DNS records:

- Add an `A` record for the application domain pointing to the VPS IPv4 address.
- Add a `www` `A` record if using `www`.
- Add `AAAA` records only if the VPS has working public IPv6 connectivity.
- Allow time for DNS propagation and verify that both names resolve to the VPS.

Before enabling the firewall, allow SSH and retain the current SSH session:

```bash
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw enable
sudo ufw status verbose
```

Do not open ports 5432 (PostgreSQL), 6379 (Redis), or 8000 (Gunicorn) to the
public network. Apply equivalent rules in the VPS provider's firewall.

Install an SSH public key for the deployment account before disabling password
authentication. In `/etc/ssh/sshd_config.d/60-gtpsp-hardening.conf`, set:

```text
PermitRootLogin no
PasswordAuthentication no
PubkeyAuthentication yes
```

Validate with `sudo sshd -t`, reload SSH, and confirm a second key-based login
before closing the existing session. Keep SSH private keys secure and use a
non-default SSH port only as an additional measure, not as a substitute for
key-based authentication.

## 2. Install Docker Engine and Compose

Install Docker Engine from Docker's official Ubuntu repository. On Ubuntu 24.04:

```bash
sudo apt-get update
sudo apt-get install -y ca-certificates curl
sudo install -m 0755 -d /etc/apt/keyrings
sudo curl -fsSL https://download.docker.com/linux/ubuntu/gpg \
  -o /etc/apt/keyrings/docker.asc
sudo chmod a+r /etc/apt/keyrings/docker.asc
echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc] https://download.docker.com/linux/ubuntu $(. /etc/os-release && echo "${UBUNTU_CODENAME:-$VERSION_CODENAME}") stable" \
  | sudo tee /etc/apt/sources.list.d/docker.list >/dev/null
sudo apt-get update
sudo apt-get install -y docker-ce docker-ce-cli containerd.io \
  docker-buildx-plugin docker-compose-plugin
sudo systemctl enable --now docker
sudo docker run --rm hello-world
```

Membership in the `docker` group grants root-equivalent access. Prefer using
`sudo docker` unless operators are explicitly trusted with that privilege.
Before production, pin third-party container images to the exact tags or digests
that have passed your staging checks, and update them through a reviewed
maintenance process.

## 3. Check out the application and configure secrets

Check out a reviewed release into a stable directory, for example
`/opt/gtpsp`. Do not put production secrets in the repository.

```bash
sudo mkdir -p /opt/gtpsp
sudo chown "$USER":"$USER" /opt/gtpsp
git clone <your-authorized-git-url> /opt/gtpsp
cd /opt/gtpsp
cp .env.example .env
mkdir -p backups deployment/certs
chmod 700 backups deployment/certs
```

Edit `.env` and set at least:

- `DJANGO_SECRET_KEY`: a unique random secret (for example,
  `openssl rand -hex 48`).
- `DJANGO_DEBUG=false`.
- `DJANGO_ALLOWED_HOSTS=example.com,www.example.com` with the actual domain(s).
- `HEALTHCHECK_HOST` set to one of those allowed host names.
- `POSTGRES_PASSWORD`: a unique password generated from URL-safe characters,
  such as `openssl rand -hex 32`. Compose uses it in the internal PostgreSQL URL.
- `POSTGRES_DB` and `POSTGRES_USER` if changing the defaults.
- Production email settings: use
  `django.core.mail.backends.smtp.EmailBackend`, configure the SMTP host, port,
  TLS/SSL mode, username, password, and sender address. Do not use the console
  backend in production if verification and password-reset emails must be sent.

Compose supplies private-service `DATABASE_URL` and `REDIS_URL` values to the
application containers, overriding the local SQLite/localhost examples. Keep
the `.env` file out of source control and restrict it to the deployment account:

```bash
chmod 600 .env
```

The `STORAGE_ENCRYPTION_AT_REST` setting does not encrypt Docker volumes. Use
encrypted VPS disks or an encrypted storage layer and encrypt backup copies
before sending them off-host.

## 4. Configure HTTPS and Nginx

Edit `deployment/nginx.conf` and replace both `example.com www.example.com`
`server_name` values with the actual domain names. The Compose Nginx service
expects certificate files at `deployment/certs/fullchain.pem` and
`deployment/certs/privkey.pem`.

Obtain a certificate with Certbot's standalone mode while ports 80 and 443 are
not occupied by another web server:

```bash
sudo apt-get install -y certbot
sudo certbot certonly --standalone -d example.com -d www.example.com
sudo install -m 0644 /etc/letsencrypt/live/example.com/fullchain.pem \
  deployment/certs/fullchain.pem
sudo install -m 0640 /etc/letsencrypt/live/example.com/privkey.pem \
  deployment/certs/privkey.pem
```

Adjust the certificate commands for the names actually on the certificate.
Nginx redirects HTTP to HTTPS; do not start the Nginx container before the
certificate files exist. The Nginx configuration serves collected static files
but does not directly expose media uploads; private attachments continue through
the authenticated Django endpoint.

Certbot's standalone renewal challenge needs port 80, which Nginx occupies.
Use pre/post hooks to briefly stop and restart Nginx, and a deploy hook to copy
renewed certificates into the mounted directory:

```bash
sudo tee /usr/local/sbin/gtpsp-copy-certs >/dev/null <<'EOF'
#!/bin/sh
set -eu
install -m 0644 /etc/letsencrypt/live/example.com/fullchain.pem \
  /opt/gtpsp/deployment/certs/fullchain.pem
install -m 0640 /etc/letsencrypt/live/example.com/privkey.pem \
  /opt/gtpsp/deployment/certs/privkey.pem
EOF
sudo chmod 700 /usr/local/sbin/gtpsp-copy-certs
sudo certbot renew \
  --pre-hook 'docker compose --project-directory /opt/gtpsp stop nginx' \
  --deploy-hook /usr/local/sbin/gtpsp-copy-certs \
  --post-hook 'docker compose --project-directory /opt/gtpsp start nginx'
```

Replace the certificate name and project directory as needed. Ensure the
scheduled Certbot renewal command uses the same hooks; the default standalone
renewal command cannot bind port 80 while Nginx is running. Test the renewal
workflow with `sudo certbot renew --dry-run` and verify Nginx returns healthy.

## 5. Start services and initialize the application

Validate the rendered Compose configuration; this also checks required
environment values:

```bash
sudo docker compose config
```

The deployment helper runs the Compose preflight, build, database and Redis
startup, migrations, and full service startup. Run it from the checked-out
project directory after `.env` and certificate files are ready:

```bash
sudo sh scripts/deploy.sh
sudo docker compose exec web python manage.py createsuperuser
sudo docker compose ps
curl -I https://example.com/healthz/
BASE_URL=https://example.com sh scripts/deployment_smoke.sh
```

The steps can also be run individually when diagnosing a failed deployment.
The helper does not create secrets, obtain certificates, or claim the
application is healthy merely because the Compose commands returned; review
health status and run the smoke check.

The web container collects static files into the persistent static volume at
startup. Compose has health checks for the web process and its database/Redis
dependencies, Nginx, PostgreSQL, Redis, and the Celery worker. Services restart
unless explicitly stopped. Health checks report status; operators must still
monitor unhealthy containers and application alerts.

The deployment smoke script requires HTTPS and checks the dependency-aware
health response plus the public home page. Run it after startup and each release.

Celery Beat is optional and is not started by default because this release has
no periodic task schedule configured. If periodic tasks are later added, start
the single scheduler instance with:

```bash
sudo docker compose --profile scheduler up -d celery_beat
```

Do not run multiple Beat instances against the same schedule.

## 6. Persistent data, backups, and restore

Compose uses persistent Docker volumes for PostgreSQL, Redis, collected static
files, and media uploads. The local `backups/` directory is bind-mounted for
backup output. Backups on the same VPS are not disaster recovery: copy them to
an access-controlled off-site destination, encrypt them, define retention, and
regularly test restoration.

The backup helper saves a PostgreSQL custom-format dump and a media archive in
the project `backups/` directory, then restricts their permissions:

```bash
sudo sh scripts/backup.sh
```

The database and media can also be backed up individually using the commands
below. The application storage command prints the archive path to stdout:

```bash
sudo docker compose exec web python manage.py backup_storage \
  --output /app/backups
```

The media archive is gzip-compressed, not encrypted. Verify backup files and
move encrypted copies off the VPS. PostgreSQL and media backups must be
coordinated when a consistent recovery point is required.

For a database restore, use the guarded helper with a verified dump from the
project's `backups/` directory. It requires the explicit target name,
automatically stops web/task writers, creates a pre-restore safety dump, and
attempts rollback from that dump if restoration fails:

```bash
sudo env RESTORE_CONFIRM=gtpsp sh scripts/restore_database.sh \
  backups/gtpsp-database-20260101T000000Z-123.dump
```

Replace the sample dump path with the filename printed by `backup.sh`, and
replace `gtpsp` with the actual `POSTGRES_DB`. Restore is a destructive
operation even with the safety dump: verify the source, target, and recovery
plan first. If the restore fails, the script attempts to restore the safety
dump; operators must verify it and restart services.

The media helper validates the gzip tar archive and restores only when the
media volume is empty. It does not delete or overwrite existing uploads:

```bash
sudo sh scripts/restore_media.sh backups/gtpsp-media-20260101-000000.tar.gz
```

Replace the sample archive path with the filename printed by `backup.sh`.
If the volume is not empty, the helper refuses and restarts the Compose stack;
restore to a fresh volume or a separately verified recovery copy instead. Do
not overwrite or delete the only copy of current uploads while restoring.
After a restore, check application health, log in, inspect representative
records/files, and confirm that private file access still requires
authorization.

## 7. Logs and routine operation

Inspect status and recent logs:

```bash
sudo docker compose ps
sudo docker compose logs --tail=200 web nginx db redis celery_worker
sudo docker compose logs -f --tail=100 web celery_worker
```

The Compose configuration rotates each service's JSON logs. Monitor disk usage,
volume capacity, HTTP error rates, database connections, queue depth, and backup
age. The initial 4-vCPU/8-GB/100–160-GB profile is not a capacity guarantee;
load-test with representative request rates, upload sizes, concurrent users,
and background job durations before launch and after material changes.

## 8. Updating and rollback

Deploy reviewed, immutable release tags rather than tracking an unpinned branch.
Before each update, verify recent backups and check available disk space:

```bash
git fetch --tags
git checkout <reviewed-release-tag>
sudo docker compose build
sudo docker compose run --rm web python manage.py migrate
sudo docker compose up -d
sudo docker compose ps
sudo docker compose logs --tail=200 web nginx celery_worker
```

Verify health, authentication, representative organization data, static files,
email, and task processing. To roll back application code, check out the
previous release tag, rebuild, and restart. Database migrations may not be
backward-compatible: prefer a forward-fix unless the migration explicitly
supports rollback. Restoring a database backup replaces current data and must
only be done after assessing data loss and confirming the restore target.

This deployment uses standard Ubuntu, Docker Compose, and Nginx and does not
depend on cPanel.
