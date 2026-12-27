#!/usr/bin/env bash
# Обновление стека на сервере: бэкап (по желанию), сборка или загрузка образов,
# перезапуск сервисов и проверка /api/health.
# Использование: scripts/deploy.sh [--pull] [--backup] [--no-build]
#   --pull      загрузить готовые образы из реестра (WEB_IMAGE/BOT_IMAGE в .env) вместо сборки
#   --backup    сделать бэкап БД перед обновлением
#   --no-build  не собирать и не загружать образы — только перезапустить сервисы
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PULL=0
BACKUP=0
BUILD=1
for arg in "$@"; do
  case "$arg" in
    --pull) PULL=1; BUILD=0 ;;
    --no-build) BUILD=0 ;;
    --backup) BACKUP=1 ;;
    -h|--help) sed -n '2,7p' "$0"; exit 0 ;;
    *) echo "Неизвестный аргумент: $arg" >&2; exit 1 ;;
  esac
done

[ -f .env ] || { echo "Нет .env. Сначала выполните scripts/setup.sh" >&2; exit 1; }

if [ "$BACKUP" = 1 ]; then
  ./scripts/backup.sh
fi

if [ "$PULL" = 1 ]; then
  echo "==> Загружаю образы из реестра"
  docker compose pull
elif [ "$BUILD" = 1 ]; then
  echo "==> Собираю образы"
  docker compose build
fi

echo "==> Перезапускаю сервисы"
docker compose up -d --remove-orphans

WEB_PORT="$(grep -E '^WEB_PORT=' .env | cut -d= -f2 || true)"
WEB_PORT="${WEB_PORT:-3000}"
echo "==> Проверяю /api/health..."
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${WEB_PORT}/api/health" >/dev/null 2>&1; then
    echo "==> Деплой завершён"
    docker compose ps
    exit 0
  fi
  sleep 2
done

docker compose ps
echo "Веб не ответил на /api/health — смотрите: ./scripts/logs.sh web" >&2
exit 1
