#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
BACKUP_DIR=$(realpath -m "$PROJECT_DIR/backups")

if [ "$#" -ne 1 ]; then
    echo "Usage: sh scripts/restore_media.sh backups/<media-archive.tar.gz>" >&2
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
    echo "Restore archive is missing or empty: $backup_file" >&2
    exit 2
fi
tar -tzf "$backup_file" >/dev/null
if ! tar -tzf "$backup_file" | awk '
    BEGIN { valid = 1; found = 0 }
    {
        if ($0 == "media" || $0 == "media/") {
            found = 1
            next
        }
        if ($0 !~ /^media\//) valid = 0
        count = split($0, components, "/")
        for (i = 1; i <= count; i++) {
            if (components[i] == "." || components[i] == "..") valid = 0
        }
        found = 1
    }
    END { exit !(valid && found) }
'; then
    echo "Archive must contain only files beneath a top-level media/ directory." >&2
    exit 2
fi

cd "$PROJECT_DIR"
docker compose stop web nginx celery_worker
beat_container=$(docker compose --profile scheduler ps -q celery_beat)
if [ -n "$beat_container" ]; then
    docker compose --profile scheduler stop celery_beat
fi
media_name=${backup_file##*/}

if ! docker compose run --rm --no-deps -T --entrypoint sh web -c \
    'test -z "$(find /app/media -mindepth 1 -maxdepth 1 -print -quit)"'; then
    docker compose up -d
    echo "Media volume is not empty. Refusing to overwrite existing files." >&2
    exit 1
fi

docker compose run --rm --no-deps -T --entrypoint sh web -c \
    'tar -xzf "$1" -C /app/media --strip-components=1' \
    sh "/app/backups/$media_name"

printf 'Media restored from %s into the empty media volume.\n' "$backup_file"
echo "Verify files and permissions, then start services with docker compose up -d."
