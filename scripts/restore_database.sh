#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
BACKUP_DIR=$(realpath -m "$PROJECT_DIR/backups")

if [ "$#" -ne 1 ]; then
    echo "Usage: RESTORE_CONFIRM=<database-name> sh scripts/restore_database.sh backups/<database.dump>" >&2
    exit 2
fi

case "$1" in
    /*) backup_file=$(realpath "$1") ;;
    *) backup_file=$(realpath "$PROJECT_DIR/$1") ;;
esac
case "$backup_file" in
    "$BACKUP_DIR"/*) ;;
    *)
        echo "Restore file must be inside the project backups/ directory." >&2
        exit 2
        ;;
esac
if [ ! -s "$backup_file" ]; then
    echo "Restore file is missing or empty: $backup_file" >&2
    exit 2
fi

cd "$PROJECT_DIR"
database_name=$(docker compose exec -T db sh -c 'printf "%s" "$POSTGRES_DB"')
if [ "${RESTORE_CONFIRM:-}" != "$database_name" ]; then
    echo "Set RESTORE_CONFIRM to the exact target database name ($database_name)." >&2
    exit 2
fi

docker compose exec -T db pg_restore --list - < "$backup_file" >/dev/null
docker compose stop web celery_worker
beat_container=$(docker compose --profile scheduler ps -q celery_beat)
if [ -n "$beat_container" ]; then
    docker compose --profile scheduler stop celery_beat
fi

umask 077
timestamp=$(date -u +%Y%m%dT%H%M%SZ)
safety_backup="$BACKUP_DIR/gtpsp-pre-restore-$timestamp-$$.dump"
docker compose exec -T db sh -c \
    'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
    > "$safety_backup"
if [ ! -s "$safety_backup" ]; then
    echo "Could not create pre-restore safety backup; database was not replaced." >&2
    exit 1
fi
chmod 600 "$safety_backup"

docker compose exec -T db sh -c \
    'dropdb -U "$POSTGRES_USER" --if-exists "$POSTGRES_DB"'
docker compose exec -T db sh -c \
    'createdb -U "$POSTGRES_USER" -O "$POSTGRES_USER" "$POSTGRES_DB"'

if ! docker compose exec -T db sh -c \
    'pg_restore --exit-on-error --single-transaction --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
    < "$backup_file"; then
    echo "Requested restore failed; restoring the pre-restore database." >&2
    docker compose exec -T db sh -c \
        'dropdb -U "$POSTGRES_USER" --if-exists "$POSTGRES_DB"'
    docker compose exec -T db sh -c \
        'createdb -U "$POSTGRES_USER" -O "$POSTGRES_USER" "$POSTGRES_DB"'
    docker compose exec -T db sh -c \
        'pg_restore --exit-on-error --single-transaction --no-owner -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
        < "$safety_backup"
    echo "Pre-restore database recovered from: $safety_backup" >&2
    exit 1
fi

printf 'Database restored from %s. Pre-restore backup: %s\n' \
    "$backup_file" "$safety_backup"
echo "Inspect the restored application, then start services with docker compose up -d."
