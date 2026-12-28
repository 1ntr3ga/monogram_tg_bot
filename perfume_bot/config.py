"""Настройки бота. Задаются переменными окружения (.env в корне проекта) или значениями ниже."""
import os

# Токен бота от @BotFather — только из окружения, в коде секреты не храним.
BOT_TOKEN: str = os.getenv("BOT_TOKEN", "")

# Telegram ID администраторов (узнать свой ID можно у @userinfobot).
# Им доступна /admin и приходят уведомления о новых заказах.
# Переопределяется переменной ADMIN_IDS: "111111111,222222222".
_DEFAULT_ADMIN_IDS: list[int] = [8817712176]


def _parse_admin_ids(raw: str) -> list[int]:
    return [int(part.strip()) for part in raw.split(",") if part.strip()]


ADMIN_IDS: list[int] = _parse_admin_ids(os.getenv("ADMIN_IDS", "")) or _DEFAULT_ADMIN_IDS

# Юзернейм администратора для кнопки «Поддержка» (можно с @ или без — @ будет убран)
SUPPORT_USERNAME: str = os.getenv("SUPPORT_USERNAME", "uybdefs").lstrip("@")

# Обязательная подписка на канал: без неё бот не отвечает обычным пользователям.
# REQUIRED_CHANNEL_ID — @username канала или его числовой ID (например -1001234567890).
# По умолчанию — канал магазина @monogramparfums. Пустое значение в .env не отключает
# проверку (используется значение по умолчанию); чтобы отключить — задайте OFF.
_DEFAULT_CHANNEL_ID = "@monogramparfums"
_DEFAULT_CHANNEL_URL = "https://t.me/monogramparfums"
REQUIRED_CHANNEL_ID: str = (
    os.getenv("REQUIRED_CHANNEL_ID", "").strip() or _DEFAULT_CHANNEL_ID
)
if REQUIRED_CHANNEL_ID.upper() == "OFF":
    REQUIRED_CHANNEL_ID = ""
# Ссылка на канал для кнопки «Подписаться» (если пусто и ID задан как @username,
# ссылка строится автоматически как https://t.me/<username>).
REQUIRED_CHANNEL_URL: str = (
    os.getenv("REQUIRED_CHANNEL_URL", "").strip() or _DEFAULT_CHANNEL_URL
)

# --- Прочее ---
DB_PATH: str = os.getenv("DB_PATH", "perfume_shop.db")  # файл базы SQLite
ITEMS_PER_PAGE: int = 6  # сколько товаров на одной странице списка
CURRENCY: str = "₽"
