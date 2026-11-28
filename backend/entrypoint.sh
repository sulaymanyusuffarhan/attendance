#!/bin/sh
set -e

if [ "${DB_ENGINE}" = "postgresql" ] || [ "${DB_ENGINE}" = "postgres" ]; then
  echo "Waiting for PostgreSQL at ${POSTGRES_HOST:-postgres}:${POSTGRES_PORT:-5432}..."
  while ! nc -z "${POSTGRES_HOST:-postgres}" "${POSTGRES_PORT:-5432}"; do
    sleep 1
  done
  echo "PostgreSQL is accepting connections."
fi

if [ "${SKIP_MIGRATIONS}" != "1" ]; then
  python manage.py migrate --noinput
  python manage.py collectstatic --noinput
  python manage.py bootstrap_admin
  if [ "${DJANGO_ENV:-development}" = "development" ] && [ "${SEED_DEV_SAMPLE_DATA:-True}" = "True" ]; then
    python manage.py seed_dev_data
  fi
fi

exec "$@"
