#!/usr/bin/env bash
# Первичная настройка стека на сервере: проверка Docker, генерация .env,
# сборка образов, запуск контейнеров и проверка /api/health.
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

info() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
fail() { printf '\033[1;31mОшибка:\033[0m %s\n' "$*" >&2; exit 1; }

command -v docker >/dev/null 2>&1 || fail "Docker не установлен. Установите Docker Engine и повторите."
docker compose version >/dev/null 2>&1 || fail "Не найден плагин 'docker compose' (Compose v2)."

if [ ! -f .env ]; then
  info "Создаю .env из .env.example и генерирую пароль БД"
  cp .env.example .env
  if command -v openssl >/dev/null 2>&1; then
    PW="$(openssl rand -hex 16)"
  else
    PW="$(head -c 16 /dev/urandom | od -An -tx1 | tr -d ' \n')"
  fi
  sed -i.bak "s/change-me-to-a-strong-password/${PW}/g" .env && rm -f .env.bak
else
  info ".env уже существует — оставляю как есть"
fi

set -a
# shellcheck disable=SC1091
. ./.env
set +a

[ -n "${BOT_TOKEN:-}" ] || fail "Впишите BOT_TOKEN в .env (токен от @BotFather) и запустите скрипт снова."
[ -n "${POSTGRES_PASSWORD:-}" ] || fail "В .env не задан POSTGRES_PASSWORD."
[ "${POSTGRES_PASSWORD}" != "change-me-to-a-strong-password" ] || fail "Замените пароль-заглушку POSTGRES_PASSWORD в .env."

info "Собираю образы"
docker compose build

info "Запускаю контейнеры"
docker compose up -d --remove-orphans

WEB_PORT="${WEB_PORT:-3000}"
info "Жду готовности веб-приложения на порту ${WEB_PORT} (до 90 сек)..."
for _ in $(seq 1 30); do
  if curl -fsS "http://127.0.0.1:${WEB_PORT}/api/health" >/dev/null 2>&1; then
    info "Стек запущен: http://<адрес-сервера>:${WEB_PORT}"
    docker compose ps
    exit 0
  fi
  sleep 3
done

docker compose ps
fail "Веб-приложение не ответило на /api/health. Посмотрите логи: ./scripts/logs.sh web"
