#!/bin/sh
# Container entrypoint: apply database migrations, optionally load demo data,
# then start the command passed to the container (gunicorn by default).
set -eu

python manage.py migrate --noinput

# Demo data is for local development / demos only. Disable with SEED_DEMO_DATA=false.
if [ "${SEED_DEMO_DATA:-false}" = "true" ]; then
    python manage.py seed_demo
fi

exec "$@"
