#!/usr/bin/env bash
# Бэкап БД Postgres и SQLite-базы бота в backups/backup-<дата>.tar.gz
# Срок хранения задаётся BACKUP_KEEP_DAYS в .env (по умолчанию 14 дней).
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

[ -f .env ] || { echo "Нет .env" >&2; exit 1; }
set -a
# shellcheck disable=SC1091
. ./.env
set +a

PG_USER="${POSTGRES_USER:-postgres}"
PG_DB="${POSTGRES_DB:-app_db}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"

TS="$(date +%Y-%m-%d_%H%M%S)"
WORK="backups/_tmp_${TS}"
mkdir -p "$WORK"

echo "==> Дамп Postgres (${PG_DB})"
docker compose exec -T db pg_dump -U "$PG_USER" -d "$PG_DB" --clean --if-exists > "$WORK/db.sql"

echo "==> Копия базы бота (SQLite)"
if docker compose exec -T bot sh -c 'test -f /data/perfume_shop.db'; then
  docker compose exec -T bot cat /data/perfume_shop.db > "$WORK/bot.db"
else
  echo "    /data/perfume_shop.db не найден — пропускаю"
fi

ARCHIVE="backups/backup-${TS}.tar.gz"
tar -czf "$ARCHIVE" -C "$WORK" .
rm -rf "$WORK"
echo "==> Готово: $ARCHIVE"

if [ "$KEEP_DAYS" -gt 0 ] 2>/dev/null; then
  find backups -maxdepth 1 -name 'backup-*.tar.gz' -mtime +"$KEEP_DAYS" -print -delete
fi
