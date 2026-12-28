"""Middleware обязательной подписки на канал."""
import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message, TelegramObject, User

import config
from keyboards import subscribe_kb

log = logging.getLogger(__name__)

SUBSCRIBE_TEXT = (
    "🔒 <b>Чтобы пользоваться ботом, подпишитесь на наш канал.</b>\n\n"
    "После подписки нажмите «✅ Я подписался»."
)

# Колбэки, которые пропускаем без подписки (кнопка «Я подписался»).
ALLOWED_CALLBACK_PREFIXES = ("sub:check",)


async def is_subscribed(bot: Any, user_id: int) -> bool:
    """Проверяет, подписан ли пользователь на обязательный канал.

    Если канал не настроен или проверить его не удалось (например, бот не админ
    канала) — возвращает True, чтобы бот оставался работоспособным.
    """
    if not config.REQUIRED_CHANNEL_ID:
        return True
    try:
        member = await bot.get_chat_member(config.REQUIRED_CHANNEL_ID, user_id)
    except TelegramAPIError as e:
        log.warning(
            "Не удалось проверить подписку на канал %s: %s",
            config.REQUIRED_CHANNEL_ID,
            e,
        )
        return True
    if member.status in (
        ChatMemberStatus.CREATOR,
        ChatMemberStatus.ADMINISTRATOR,
        ChatMemberStatus.MEMBER,
    ):
        return True
    if member.status == ChatMemberStatus.RESTRICTED:
        return bool(getattr(member, "is_member", False))
    return False


class SubscriptionMiddleware(BaseMiddleware):
    """Не пускает пользователя к функциям бота без подписки на канал."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user: User | None = data.get("event_from_user")
        if user is None or user.is_bot or user.id in config.ADMIN_IDS:
            return await handler(event, data)

        if isinstance(event, CallbackQuery) and (event.data or "").startswith(
            ALLOWED_CALLBACK_PREFIXES
        ):
            return await handler(event, data)

        if await is_subscribed(data["bot"], user.id):
            return await handler(event, data)

        if isinstance(event, CallbackQuery):
            await event.answer("🔒 Сначала подпишитесь на канал", show_alert=True)
            if isinstance(event.message, Message):
                await event.message.answer(SUBSCRIBE_TEXT, reply_markup=subscribe_kb())
        elif isinstance(event, Message):
            await event.answer(SUBSCRIBE_TEXT, reply_markup=subscribe_kb())
        return None
