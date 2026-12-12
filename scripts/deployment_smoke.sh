#!/bin/sh
set -eu

if [ -z "${BASE_URL:-}" ]; then
    echo "Set BASE_URL to the deployed HTTPS origin (for example https://example.com)." >&2
    exit 2
fi

case "$BASE_URL" in
    https://*) ;;
    *)
        echo "BASE_URL must use HTTPS." >&2
        exit 2
        ;;
esac

BASE_URL="${BASE_URL%/}"

curl --fail --silent --show-error "$BASE_URL/healthz/" |
    python3 -c 'import json, sys; data = json.load(sys.stdin); sys.exit(0 if data.get("status") == "ok" else 1)'

status="$(curl --fail --silent --show-error --output /dev/null --write-out '%{http_code}' "$BASE_URL/")"
if [ "$status" != "200" ]; then
    echo "Public home page returned HTTP $status." >&2
    exit 1
fi

echo "Deployment smoke checks passed for $BASE_URL."
