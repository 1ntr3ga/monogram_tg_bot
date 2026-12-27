"""Связь через бота: админ -> покупатель (и ответ покупателя обратно админу)."""
import logging
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramForbiddenError
from aiogram.filters import Command, CommandObject
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import ADMIN_IDS
from keyboards import cancel_kb, reply_to_admin_kb, write_buyer_kb
from states import AdminMessage, UserReply
from utils import relay_message, send_new_screen, show_screen, user_link

log = logging.getLogger(__name__)

# --- Роутер для админов (все хендлеры доступны только ADMIN_IDS) ---
admin_router = Router(name="messaging_admin")
admin_router.message.filter(F.from_user.id.in_(ADMIN_IDS))
admin_router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))

# --- Роутер для покупателей (ответ админу) ---
user_router = Router(name="messaging_user")


def _ask_text(target_id: int) -> str:
    return (
        f"✍️ Напишите сообщение для покупателя <code>{target_id}</code>.\n"
        "Можно отправить текст, фото или файл."
    )


async def _ask_admin_message(message: Message, state: FSMContext, target_id: int) -> None:
    await state.set_state(AdminMessage.waiting)
    await state.update_data(target_id=target_id)
    await show_screen(message, _ask_text(target_id), cancel_kb("msg"))


@admin_router.callback_query(F.data.startswith("write:"))
async def write_button(callback: CallbackQuery, state: FSMContext) -> None:
    """Кнопка «✉️ Написать покупателю» под заказом."""
    target_id = int((callback.data or "").split(":")[1])
    await callback.answer()
    if isinstance(callback.message, Message):
        await state.set_state(AdminMessage.waiting)
        await state.update_data(target_id=target_id)
        await send_new_screen(callback.message, _ask_text(target_id), cancel_kb("msg"))


@admin_router.message(Command("msg"))
async def msg_command(message: Message, command: CommandObject, state: FSMContext) -> None:
    """/msg <user_id> — то же самое, но командой."""
    arg = (command.args or "").strip()
    if not arg.isdigit():
        await show_screen(message, "Использование: <code>/msg &lt;user_id&gt;</code>")
        return
    await _ask_admin_message(message, state, int(arg))


@admin_router.message(AdminMessage.waiting)
async def send_to_buyer(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    target_id: int = data["target_id"]
    admin_id = message.from_user.id  # type: ignore[union-attr]
    try:
        await relay_message(
            message.bot,  # type: ignore[arg-type]
            message,
            target_id,
            "💬 <b>Сообщение от администратора:</b>",
            reply_to_admin_kb(admin_id),
        )
    except TelegramForbiddenError:
        await show_screen(
            message,
            "🚫 Пользователь заблокировал бота — сообщение не доставлено.",
            cancel_kb("msg"),
        )
        return
    except TelegramBadRequest as e:
        await show_screen(
            message,
            f"⚠️ Не удалось отправить: {escape(str(e))}\n"
            "Проверьте ID или сократите сообщение, затем отправьте снова.",
            cancel_kb("msg"),
        )
        return
    except TelegramAPIError as e:
        log.exception("Ошибка отправки покупателю")
        await show_screen(message, f"⚠️ Ошибка Telegram: {escape(str(e))}")
        await state.clear()
        return

    await state.clear()
    await show_screen(message, f"✅ Сообщение отправлено покупателю <code>{target_id}</code>.")


# ---------------------------------------------------------------- Ответ покупателя
@user_router.callback_query(F.data.startswith("reply:"))
async def reply_button(callback: CallbackQuery, state: FSMContext) -> None:
    admin_id = int((callback.data or "").split(":")[1])
    await state.set_state(UserReply.waiting)
    await state.update_data(admin_id=admin_id)
    await callback.answer()
    if isinstance(callback.message, Message):
        await send_new_screen(
            callback.message,
            "✍️ Напишите ваш ответ (текст, фото или файл) — я передам его администратору.",
            cancel_kb("reply"),
        )


@user_router.message(UserReply.waiting)
async def user_reply(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    admin_id: int = data["admin_id"]
    user = message.from_user
    assert user is not None
    username = f"@{escape(user.username)}" if user.username else "без username"
    prefix = (
        f"📩 <b>Ответ от покупателя</b> {user_link(user.id, user.full_name)} "
        f"({username}, ID <code>{user.id}</code>):"
    )
    try:
        await relay_message(message.bot, message, admin_id, prefix, write_buyer_kb(user.id))  # type: ignore[arg-type]
    except TelegramAPIError as e:
        log.warning("Не удалось доставить ответ админу %s: %s", admin_id, e)
        await show_screen(
            message,
            "⚠️ Не удалось доставить сообщение. Попробуйте позже или "
            "воспользуйтесь кнопкой «Поддержка».",
        )
        await state.clear()
        return
    await state.clear()
    await show_screen(message, "✅ Ваш ответ отправлен администратору.")
