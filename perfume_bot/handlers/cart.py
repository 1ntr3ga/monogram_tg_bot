"""Корзина: просмотр, удаление позиций, очистка."""
from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import database as db
from keyboards import BTN_CART, cart_kb, empty_cart_kb
from utils import cart_total, edit_or_send, fmt_price, format_items

router = Router(name="cart")


async def cart_view(user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    items = await db.get_cart(user_id)
    if not items:
        return "🛒 Ваша корзина пуста.", empty_cart_kb()
    text = (
        "🛒 <b>Ваша корзина</b>\n\n"
        f"{format_items(items)}\n\n"
        f"💰 <b>Итого: {fmt_price(cart_total(items))}</b>"
    )
    return text, cart_kb(items)


@router.message(F.text == BTN_CART)
async def open_cart(message: Message, state: FSMContext) -> None:
    await state.clear()
    text, kb = await cart_view(message.from_user.id)  # type: ignore[union-attr]
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data == "cart:show")
async def show_cart(callback: CallbackQuery) -> None:
    text, kb = await cart_view(callback.from_user.id)
    await edit_or_send(callback, text, kb)
    await callback.answer()


@router.callback_query(F.data.startswith("cart:del:"))
async def delete_item(callback: CallbackQuery) -> None:
    cart_id = int((callback.data or "").split(":")[2])
    await db.remove_cart_item(cart_id, callback.from_user.id)
    text, kb = await cart_view(callback.from_user.id)
    await edit_or_send(callback, text, kb)
    await callback.answer("Позиция удалена")


@router.callback_query(F.data == "cart:clear")
async def clear_cart(callback: CallbackQuery) -> None:
    await db.clear_cart(callback.from_user.id)
    text, kb = await cart_view(callback.from_user.id)
    await edit_or_send(callback, text, kb)
    await callback.answer("Корзина очищена")
