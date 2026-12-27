#!/usr/bin/env bash
# Просмотр логов сервисов: scripts/logs.sh [сервис] [строк]
# Примеры: scripts/logs.sh web 200 | scripts/logs.sh bot | scripts/logs.sh
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

TAIL="${TAIL:-100}"
SERVICE=""
if [ $# -gt 0 ] && [ -n "$1" ]; then
  SERVICE="$1"
  shift
fi

# shellcheck disable=SC2086
exec docker compose logs -f --tail="$TAIL" ${SERVICE} "$@"
