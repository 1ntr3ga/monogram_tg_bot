"""Общие обработчики: /start, /cancel, универсальная «Отмена», заглушки."""
from html import escape

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import ADMIN_IDS
from keyboards import admin_menu_kb, main_menu
from middlewares import is_subscribed
from utils import edit_or_send

router = Router(name="common")


def _welcome(name: str) -> str:
    return (
        f"Добро пожаловать, {name}! 🌸\n"
        "Это магазин селективной парфюмерии. Выберите раздел в меню ниже."
    )


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    name = message.from_user.first_name if message.from_user else "друг"
    await message.answer(_welcome(name), reply_markup=main_menu())


@router.callback_query(F.data == "sub:check")
async def sub_check(callback: CallbackQuery, state: FSMContext) -> None:
    """Кнопка «✅ Я подписался»: повторная проверка подписки на канал."""
    if not await is_subscribed(callback.bot, callback.from_user.id):  # type: ignore[arg-type]
        await callback.answer(
            "❌ Подписка пока не найдена. Подпишитесь на канал и нажмите снова.",
            show_alert=True,
        )
        return
    await state.clear()
    await callback.answer("✅ Подписка подтверждена")
    await edit_or_send(
        callback,
        _welcome(escape(callback.from_user.first_name or "друг")),
        main_menu(),
    )


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("❌ Действие отменено.", reply_markup=main_menu())


@router.message(Command("admin"), ~F.from_user.id.in_(ADMIN_IDS))
async def admin_denied(message: Message) -> None:
    """Обычным пользователям админка недоступна (для админов — см. handlers/admin.py)."""
    await message.answer("⛔ У вас нет доступа к админ-панели.")


@router.callback_query(F.data.startswith("cancel:"))
async def cancel_any(callback: CallbackQuery, state: FSMContext) -> None:
    """Кнопка «Отмена» на любом шаге FSM. Формат: cancel:<scope>."""
    scope = (callback.data or "").split(":", 1)[1]
    await state.clear()
    await callback.answer("Отменено")
    if scope == "admin" and callback.from_user.id in ADMIN_IDS:
        await edit_or_send(callback, "🛠 <b>Админ-панель</b>", admin_menu_kb())
    elif scope == "cart":
        # Отмена ввода промокода — возвращаем покупателя в корзину
        from .cart import cart_view

        text, kb = await cart_view(callback.from_user.id)
        await edit_or_send(callback, text, kb)
    else:
        await edit_or_send(callback, "❌ Действие отменено.")


@router.callback_query(F.data == "noop")
async def noop(callback: CallbackQuery) -> None:
    """Неактивная кнопка (номер страницы)."""
    await callback.answer()
