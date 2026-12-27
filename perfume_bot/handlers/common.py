"""Общие обработчики: /start, /cancel, универсальная «Отмена», заглушки."""
from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import ADMIN_IDS
from keyboards import admin_menu_kb, main_menu
from utils import edit_or_send, show_screen

router = Router(name="common")


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext) -> None:
    await state.clear()
    name = message.from_user.first_name if message.from_user else "друг"
    await show_screen(
        message,
        f"Добро пожаловать, {name}! 🌸\n"
        "Это магазин селективной парфюмерии. Выберите раздел в меню ниже.",
        main_menu(),
    )


@router.message(Command("cancel"))
async def cmd_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await show_screen(message, "❌ Действие отменено.", main_menu())


@router.message(Command("admin"), ~F.from_user.id.in_(ADMIN_IDS))
async def admin_denied(message: Message) -> None:
    """Обычным пользователям админка недоступна (для админов — см. handlers/admin.py)."""
    await show_screen(message, "⛔ У вас нет доступа к админ-панели.")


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
