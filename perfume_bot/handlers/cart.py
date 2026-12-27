"""Корзина: просмотр, удаление позиций, очистка, применение промокода."""
import re
from html import escape

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import database as db
from keyboards import BTN_CART, cancel_kb, cart_kb, empty_cart_kb
from states import PromoApply
from utils import apply_discount, cart_total, edit_or_send, fmt_price, format_items

router = Router(name="cart")

PROMO_INPUT_RE = re.compile(r"^[A-ZА-ЯЁ0-9_-]{3,32}$")


async def cart_view(user_id: int) -> tuple[str, InlineKeyboardMarkup]:
    items = await db.get_cart(user_id)
    if not items:
        return "🛒 Ваша корзина пуста.", empty_cart_kb()

    subtotal = cart_total(items)
    promo_row = await db.get_cart_promo(user_id)
    promo = promo_row if db.promo_is_active(promo_row) else None

    text = (
        "🛒 <b>Ваша корзина</b>\n\n"
        f"{format_items(items)}\n\n"
    )
    if promo is not None:
        discount_amount, total = apply_discount(subtotal, int(promo["discount"]))
        text += (
            f"🏷 Промокод: <code>{escape(promo['code'])}</code> — скидка {promo['discount']}%\n"
            f"💸 Скидка: −{fmt_price(discount_amount)}\n"
        )
    elif promo_row is not None:
        # промокод выбран, но лимит его применений уже исчерпан
        text += (
            f"⚠️ Промокод <code>{escape(promo_row['code'])}</code> больше не действует "
            "(исчерпан лимит применений).\n"
        )
        total = subtotal
    else:
        total = subtotal
    text += f"💰 <b>Итого: {fmt_price(total)}</b>"
    return text, cart_kb(items, has_promo=promo is not None)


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


# ---------------------------------------------------------------- Промокод в корзине
@router.callback_query(F.data == "cart:promo:add")
async def promo_add_start(callback: CallbackQuery, state: FSMContext) -> None:
    items = await db.get_cart(callback.from_user.id)
    if not items:
        await callback.answer("Корзина пуста", show_alert=True)
        return
    await state.set_state(PromoApply.code)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "🏷 Введите промокод (например: <code>SALE15</code>):",
            reply_markup=cancel_kb("cart"),
        )


@router.callback_query(F.data == "cart:promo:clear")
async def promo_clear(callback: CallbackQuery) -> None:
    await db.clear_cart_promo(callback.from_user.id)
    text, kb = await cart_view(callback.from_user.id)
    await edit_or_send(callback, text, kb)
    await callback.answer("Промокод убран")


@router.message(PromoApply.code, F.text)
async def promo_code_apply(message: Message, state: FSMContext) -> None:
    code = (message.text or "").strip().upper()
    if not PROMO_INPUT_RE.match(code):
        await message.answer(
            "⚠️ Некорректный формат промокода. Проверьте код и введите ещё раз:",
            reply_markup=cancel_kb("cart"),
        )
        return
    promo = await db.get_promo(code)
    if promo is None:
        await message.answer(
            "❌ Промокод не найден. Проверьте код и введите ещё раз:",
            reply_markup=cancel_kb("cart"),
        )
        return
    if not db.promo_is_active(promo):
        await message.answer(
            "⚠️ Этот промокод уже исчерпан — все его применения закончились. Введите другой:",
            reply_markup=cancel_kb("cart"),
        )
        return

    user_id = message.from_user.id  # type: ignore[union-attr]
    await db.set_cart_promo(user_id, code)
    await state.clear()
    text, kb = await cart_view(user_id)
    await message.answer(
        f"✅ Промокод <code>{escape(promo['code'])}</code> применён: "
        f"скидка {promo['discount']}% на всю корзину."
    )
    await message.answer(text, reply_markup=kb)


@router.message(PromoApply.code)
async def promo_code_wrong(message: Message) -> None:
    """Не текст при вводе промокода."""
    await message.answer(
        "⚠️ Отправьте промокод текстом или нажмите «Отмена».",
        reply_markup=cancel_kb("cart"),
    )
