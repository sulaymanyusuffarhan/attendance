#!/bin/sh
set -e

mkdir -p /app/media /app/staticfiles
if [ "$(id -u)" = "0" ]; then
  chown -R tbcapp:tbcapp /app/media /app/staticfiles || true
fi

if [ "${DB_ENGINE}" = "postgresql" ] || [ "${DB_ENGINE}" = "postgres" ]; then
  echo "Waiting for PostgreSQL at ${POSTGRES_HOST:-postgres}:${POSTGRES_PORT:-5432}..."
  while ! nc -z "${POSTGRES_HOST:-postgres}" "${POSTGRES_PORT:-5432}"; do
    sleep 1
  done
  echo "PostgreSQL is accepting connections."
fi

run_as_app() {
  if [ "$(id -u)" = "0" ]; then
    gosu tbcapp "$@"
  else
    "$@"
  fi
}

if [ "${SKIP_MIGRATIONS}" != "1" ]; then
  run_as_app python manage.py migrate --noinput
  run_as_app python manage.py collectstatic --noinput
  if [ "${DJANGO_ENV:-development}" = "development" ] && [ "${SEED_DEV_SAMPLE_DATA:-True}" = "True" ]; then
    run_as_app python manage.py seed_dev_data
  fi
  run_as_app python manage.py bootstrap_admin
fi

if [ "$(id -u)" = "0" ]; then
  exec gosu tbcapp "$@"
else
  exec "$@"
fi
