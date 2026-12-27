"""Вспомогательные функции: форматирование, безопасное редактирование, пересылка сообщений."""
import re
from contextlib import suppress
from html import escape
from typing import Any

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardMarkup,
    Message,
    ReplyKeyboardMarkup,
)

from config import CURRENCY

# Последнее «экранное» сообщение бота в каждом чате: id сообщения, которое
# перезаписывается (редактируется), чтобы чат не переполнялся.
_screens: dict[int, int] = {}


def remember_screen(chat_id: int, message_id: int) -> None:
    """Запоминает сообщение-экран бота для чата."""
    _screens[chat_id] = message_id


async def _delete_message_quietly(bot: Bot, chat_id: int, message_id: int) -> None:
    """Удаляет сообщение, игнорируя ошибки Telegram (например, старше 48 часов)."""
    with suppress(TelegramAPIError):
        await bot.delete_message(chat_id, message_id)


ReplyMarkup = InlineKeyboardMarkup | ReplyKeyboardMarkup | None


async def _edit_text_quietly(
    bot: Bot, chat_id: int, message_id: int, text: str, reply_markup: ReplyMarkup
) -> bool:
    """Пытается заменить текст сообщения. True — если сообщение обновлено (или уже такое)."""
    try:
        await bot.edit_message_text(
            chat_id=chat_id, message_id=message_id, text=text, reply_markup=reply_markup
        )
        return True
    except TelegramBadRequest as e:
        return "message is not modified" in str(e)
    except TelegramAPIError:
        return False


async def show_screen(
    message: Message,
    text: str,
    reply_markup: ReplyMarkup = None,
    *,
    photo_id: str | None = None,
    keep_user_message: bool = False,
) -> Message | None:
    """
    Показывает новый «экран» бота, затирая предыдущий: редактирует прошлое экранное
    сообщение (или удаляет его и отправляет новое). Сообщение пользователя, вызвавшее
    ответ, по умолчанию тоже удаляется, чтобы чат не засорялся.
    """
    bot = message.bot
    if bot is None:
        return None
    chat_id = message.chat.id
    prev_id = _screens.get(chat_id)
    is_bot_screen = prev_id == message.message_id

    if not keep_user_message and not is_bot_screen and message.from_user and not message.from_user.is_bot:
        await _delete_message_quietly(bot, chat_id, message.message_id)

    if prev_id is not None:
        if photo_id is None and await _edit_text_quietly(bot, chat_id, prev_id, text, reply_markup):
            return None
        await _delete_message_quietly(bot, chat_id, prev_id)

    try:
        if photo_id:
            sent = await bot.send_photo(chat_id, photo_id, caption=text, reply_markup=reply_markup)
        else:
            sent = await bot.send_message(chat_id, text, reply_markup=reply_markup)
    except TelegramAPIError:
        sent = await bot.send_message(chat_id, text, reply_markup=reply_markup)
    remember_screen(chat_id, sent.message_id)
    return sent


async def send_new_screen(
    message: Message,
    text: str,
    reply_markup: ReplyMarkup = None,
) -> Message | None:
    """
    Отправляет новый экран, не трогая сообщение, на котором нажата кнопка
    (например, уведомление о заказе), но убирает предыдущий экран бота.
    """
    bot = message.bot
    if bot is None:
        return None
    chat_id = message.chat.id
    prev_id = _screens.get(chat_id)
    if prev_id is not None and prev_id != message.message_id:
        await _delete_message_quietly(bot, chat_id, prev_id)
    sent = await bot.send_message(chat_id, text, reply_markup=reply_markup)
    remember_screen(chat_id, sent.message_id)
    return sent


def fmt_price(value: int) -> str:
    """1900 -> '1 900 ₽'."""
    return f"{value:,}".replace(",", " ") + f" {CURRENCY}"


def user_link(user_id: int, name: str) -> str:
    """Кликабельная ссылка на пользователя (HTML)."""
    return f'<a href="tg://user?id={user_id}">{escape(name)}</a>'


def format_items(items: list[dict[str, Any]]) -> str:
    """Список позиций: «1. Название — 10 мл × 2 = 1 900 ₽»."""
    lines = []
    for n, i in enumerate(items, 1):
        total = i["price"] * i["quantity"]
        lines.append(
            f"{n}. <b>{escape(i['name'])}</b> — {i['volume']} мл × {i['quantity']} "
            f"= {fmt_price(total)}"
        )
    return "\n".join(lines)


def cart_total(items: list[dict[str, Any]]) -> int:
    return sum(i["price"] * i["quantity"] for i in items)


def apply_discount(subtotal: int, percent: int) -> tuple[int, int]:
    """Скидка percent% на всю сумму: возвращает (размер скидки, итог к оплате)."""
    discount_amount = subtotal * percent // 100
    return discount_amount, subtotal - discount_amount


_NUM_RE = re.compile(r"^\s*(\d{1,7})\s*(?:мл|ml|₽|р|руб\.?|rub)?\s*$", re.IGNORECASE)


def parse_positive_int(text: str | None) -> int | None:
    """Разбирает «10», «10 мл», «950 ₽». Возвращает None при некорректном вводе или 0."""
    if not text:
        return None
    m = _NUM_RE.match(text)
    if not m:
        return None
    value = int(m.group(1))
    return value if value > 0 else None


async def edit_or_send(
    callback: CallbackQuery, text: str, reply_markup: ReplyMarkup = None
) -> None:
    """
    Редактирует сообщение, к которому прикреплена кнопка. Если это фото-сообщение
    (редактировать текст нельзя) — удаляет его и отправляет новое.
    """
    msg = callback.message
    if not isinstance(msg, Message):
        return
    if msg.text:
        try:
            await msg.edit_text(text, reply_markup=reply_markup)
            remember_screen(msg.chat.id, msg.message_id)
            return
        except TelegramBadRequest as e:
            if "message is not modified" in str(e):
                remember_screen(msg.chat.id, msg.message_id)
                return
        except TelegramAPIError:
            pass
    await _delete_message_quietly(msg.bot, msg.chat.id, msg.message_id)  # type: ignore[arg-type]
    sent = await msg.answer(text, reply_markup=reply_markup)
    remember_screen(msg.chat.id, sent.message_id)


async def relay_message(
    bot: Bot,
    message: Message,
    chat_id: int,
    prefix: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    """
    Пересылает содержимое message (текст/фото/файл/голос...) в chat_id от имени бота,
    добавляя в начало заголовок prefix (HTML). Исключения Telegram пробрасываются наверх.
    """
    if message.text:
        await bot.send_message(chat_id, f"{prefix}\n\n{message.html_text}", reply_markup=reply_markup)
        return

    if message.sticker or message.video_note:
        # У этих типов нет подписи — отправляем заголовок отдельным сообщением
        await bot.send_message(chat_id, prefix)
        await bot.copy_message(chat_id, message.chat.id, message.message_id, reply_markup=reply_markup)
        return

    body = message.html_text if message.caption else ""
    caption = f"{prefix}\n\n{body}" if body else prefix
    await bot.copy_message(
        chat_id,
        message.chat.id,
        message.message_id,
        caption=caption,
        reply_markup=reply_markup,
    )
