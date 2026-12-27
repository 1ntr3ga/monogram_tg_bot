#!/usr/bin/env bash
# Восстановление из архива бэкапа (см. scripts/backup.sh).
# Использование: scripts/restore.sh backups/backup-YYYY-MM-DD_HHMMSS.tar.gz [--db|--bot] [--yes]
#   --db   восстановить только Postgres
#   --bot  восстановить только SQLite-базу бота
#   --yes  не спрашивать подтверждение
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

ARCHIVE="${1:-}"
if [ -z "$ARCHIVE" ]; then
  echo "Укажите архив: scripts/restore.sh backups/backup-....tar.gz [--db|--bot] [--yes]" >&2
  exit 1
fi
shift

MODE="all"
ASSUME_YES=0
for arg in "$@"; do
  case "$arg" in
    --db) MODE="db" ;;
    --bot) MODE="bot" ;;
    --yes) ASSUME_YES=1 ;;
    *) echo "Неизвестный аргумент: $arg" >&2; exit 1 ;;
  esac
done

[ -f "$ARCHIVE" ] || { echo "Архив не найден: $ARCHIVE" >&2; exit 1; }
[ -f .env ] || { echo "Нет .env" >&2; exit 1; }
set -a
# shellcheck disable=SC1091
. ./.env
set +a

PG_USER="${POSTGRES_USER:-postgres}"
PG_DB="${POSTGRES_DB:-app_db}"

if [ "$ASSUME_YES" != 1 ]; then
  read -r -p "Текущие данные будут заменены данными из ${ARCHIVE}. Продолжить? [y/N] " ans
  case "$ans" in
    y|Y|yes|YES) ;;
    *) echo "Отменено"; exit 0 ;;
  esac
fi

TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
tar -xzf "$ARCHIVE" -C "$TMP"

if [ "$MODE" = "all" ] || [ "$MODE" = "db" ]; then
  if [ -f "$TMP/db.sql" ]; then
    echo "==> Восстанавливаю Postgres (${PG_DB})"
    docker compose exec -T db psql -U "$PG_USER" -d "$PG_DB" -v ON_ERROR_STOP=1 < "$TMP/db.sql"
    docker compose restart web
  else
    echo "    db.sql в архиве нет — пропускаю Postgres"
  fi
fi

if [ "$MODE" = "all" ] || [ "$MODE" = "bot" ]; then
  if [ -f "$TMP/bot.db" ]; then
    echo "==> Восстанавливаю базу бота"
    docker compose up -d bot
    docker compose exec -T bot sh -c 'cat > /data/perfume_shop.db' < "$TMP/bot.db"
    docker compose restart bot
  else
    echo "    bot.db в архиве нет — пропускаю бота"
  fi
fi

echo "==> Восстановление завершено"
