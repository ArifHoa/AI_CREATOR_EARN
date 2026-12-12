#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
BACKUP_DIR="$PROJECT_DIR/backups"
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"
umask 077
cd "$PROJECT_DIR"

timestamp=$(date -u +%Y%m%dT%H%M%SZ)
database_backup="$BACKUP_DIR/gtpsp-database-$timestamp-$$.dump"
database_temp=$(mktemp "$BACKUP_DIR/.gtpsp-database-$timestamp.XXXXXX")
trap 'rm -f -- "$database_temp"' EXIT HUP INT TERM

docker compose exec -T db sh -c \
    'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" -Fc' \
    > "$database_temp"
test -s "$database_temp"
mv -- "$database_temp" "$database_backup"
chmod 600 "$database_backup"

media_result=$(docker compose exec -T web \
    python manage.py backup_storage --output /app/backups)
case "$media_result" in
    "Storage backup created: /app/backups/"*)
        media_name=${media_result##*/}
        media_backup="$BACKUP_DIR/$media_name"
        ;;
    *)
        echo "Storage backup command did not return a valid archive path." >&2
        exit 1
        ;;
esac
if [ ! -s "$media_backup" ]; then
    echo "Media backup archive was not created: $media_backup" >&2
    exit 1
fi
chmod 600 "$media_backup"

trap - EXIT HUP INT TERM
printf 'Database backup: %s\nMedia backup: %s\n' "$database_backup" "$media_backup"
