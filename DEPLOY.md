# Деплой: Docker, скрипты и CI/CD

Стек состоит из трёх контейнеров (`docker-compose.yml`):

| Сервис | Что внутри | Порт/том |
|---|---|---|
| `db` | PostgreSQL 16 | том `db_data` |
| `web` | Next.js (standalone-сборка из `Dockerfile.web`) | порт `WEB_PORT` (по умолчанию 3000), healthcheck `/api/health` |
| `bot` | Telegram-бот `perfume_bot` (Python 3.12) | том `bot_data` (`/data/perfume_shop.db`) |

## Состав инфраструктуры

```
Dockerfile.web              # образ веба (multi-stage, standalone)
perfume_bot/Dockerfile      # образ бота
docker-compose.yml          # db + web + bot
.env.example                # шаблон переменных окружения
scripts/
  setup.sh                  # первичная настройка сервера: .env, сборка, запуск, проверка
  deploy.sh                 # обновление стека (--pull, --backup, --no-build)
  backup.sh                 # бэкап Postgres + SQLite бота в backups/
  restore.sh                # восстановление из архива бэкапа
  logs.sh                   # логи сервисов
.github/workflows/
  ci.yml                    # проверки: lint, typecheck, build, compileall бота
  deploy.yml                # CI → сборка образов в GHCR → деплой по SSH
```

## Требования на сервере (облачная VM с Linux)

- Docker Engine + плагин `docker compose` (v2)
- `curl`, `tar`, `openssl` (для скриптов)
- Открытый порт `WEB_PORT` (или прокси на него); порт Postgres наружу не публикуется

## Первый деплой

1. Скопируйте проект на сервер (например, в `/opt/site`).
2. Заполните `.env`:
   ```bash
   cp .env.example .env
   # вписать BOT_TOKEN (от @BotFather), ADMIN_IDS, SUPPORT_USERNAME
   ```
   Пароль БД `scripts/setup.sh` сгенерирует сам при первом запуске.
3. Запустите:
   ```bash
   chmod +x scripts/*.sh
   ./scripts/setup.sh
   ```
   Скрипт создаст `.env`, соберёт образы, поднимет контейнеры и дождётся ответа `/api/health`.

Проверка вручную: `curl http://127.0.0.1:3000/api/health` → `{"ok":true}`.

### Перенос существующей базы бота

Если нужно сохранить текущий каталог из `perfume_bot/perfume_shop.db`, положите его в том `bot_data` до первого запуска бота:

```bash
docker compose up -d bot
docker compose exec -T bot sh -c 'cat > /data/perfume_shop.db' < perfume_bot/perfume_shop.db
docker compose restart bot
```

### HTTPS / домен

Контейнер `web` слушает HTTP. Для домена и TLS поставьте перед ним reverse-proxy (Caddy проще всего — сам получает сертификат Let's Encrypt):

```
your-domain.ru {
    reverse_proxy 127.0.0.1:3000
}
```

## Обновление

```bash
./scripts/deploy.sh             # пересобрать образы из исходников и перезапустить
./scripts/deploy.sh --backup    # то же, но с бэкапом перед обновлением
./scripts/deploy.sh --pull      # загрузить готовые образы из GHCR вместо сборки
./scripts/logs.sh               # все логи
./scripts/logs.sh web 200       # последние 200 строк веба
```

## Бэкапы

```bash
./scripts/backup.sh
# → backups/backup-YYYY-MM-DD_HHMMSS.tar.gz (db.sql + bot.db), хранятся BACKUP_KEEP_DAYS дней

./scripts/restore.sh backups/backup-2026-01-01_120000.tar.gz           # всё, с подтверждением
./scripts/restore.sh backups/backup-2026-01-01_120000.tar.gz --db --yes
```

Автобэкап по расписанию — cron сервера, например ежедневно в 3:00:

```
0 3 * * * cd /opt/site && ./scripts/backup.sh >> /var/log/site-backup.log 2>&1
```

## CI/CD (GitHub Actions)

1. Запушьте проект в GitHub (репозиторий должен быть инициализирован: `git init`, `git add`, `git commit`, `git push`).
2. В настройках репозитория → **Settings → Secrets and variables → Actions** добавьте:
   - `SSH_HOST` — адрес сервера
   - `SSH_USER` — пользователь SSH
   - `SSH_PRIVATE_KEY` — приватный ключ SSH (без пароля)
   - `SSH_PORT` — порт SSH (необязательно, по умолчанию 22)
   - `DEPLOY_PATH` — каталог проекта на сервере (например `/opt/site`)
3. На сервере выполните один раз `docker login ghcr.io` (PAT с правом `read:packages`), чтобы `docker compose pull` мог забирать образы из GHCR.
4. В `.env` на сервере раскомментируйте `WEB_IMAGE` и `BOT_IMAGE` (адреса `ghcr.io/<owner>/<repo>-web` и `-bot`) — при SSH-деплое они подставляются автоматически.

Как работает: push в `main` → `ci.yml` (линт, типы, сборка, проверка бота) → при успехе `deploy.yml` собирает и публикует образы в GHCR (`ghcr.io/<owner>/<repo>-web` и `-bot`, теги `latest` и SHA) → по SSH обновляет стек. Ручной запуск — кнопка **Run workflow** у Deploy.

## Локальный запуск без Docker

```bash
npm install
# задать DATABASE_URL в .env (PostgreSQL на localhost:5432)
npm run dev
```
Бот: `cd perfume_bot && pip install -r requirements.txt && set BOT_TOKEN=... && python main.py`.

## Безопасность

> ⚠️ Если токен бота когда-либо попадал в исходники или переписку — отзовите его в @BotFather (`/revoke`) и впишите новый только в `.env`. Файл `.env` исключён из git (`.gitignore`), `.env.example` содержит только заглушки.
