#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
PROJECT_DIR=$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)
cd "$PROJECT_DIR"

if [ ! -f .env ]; then
    echo "Missing .env. Configure production secrets before deployment." >&2
    exit 2
fi
if [ ! -s deployment/certs/fullchain.pem ] || [ ! -s deployment/certs/privkey.pem ]; then
    echo "Missing TLS certificate files under deployment/certs/." >&2
    exit 2
fi

docker compose config --quiet
docker compose build
docker compose up -d db redis
docker compose run --rm web python manage.py migrate
docker compose up -d
docker compose ps
