#!/usr/bin/env bash
set -euo pipefail

ACTION="${1:-backup}"
BACKUP_DIR="./backups"
mkdir -p "${BACKUP_DIR}"

if [ "${ACTION}" = "backup" ]; then
  OUT_FILE="${2:-${BACKUP_DIR}/tbc_aihrms_$(date +%Y%m%d_%H%M%S).sql.gz}"
  echo "Backing up PostgreSQL database to ${OUT_FILE}..."
  docker compose exec -T postgres pg_dump -U "${POSTGRES_USER:-tbc_app}" -d "${POSTGRES_DB:-tbc_aihrms}" | gzip > "${OUT_FILE}"
  echo "Backup complete: ${OUT_FILE}"
elif [ "${ACTION}" = "restore" ]; then
  IN_FILE="${2:?Usage: ./scripts/backup_restore.sh restore <backup.sql.gz>}"
  echo "Restoring PostgreSQL database from ${IN_FILE}..."
  gunzip -c "${IN_FILE}" | docker compose exec -T postgres psql -U "${POSTGRES_USER:-tbc_app}" -d "${POSTGRES_DB:-tbc_aihrms}"
  echo "Restore complete."
else
  echo "Usage: $0 [backup|restore] [file]"
  exit 1
fi
