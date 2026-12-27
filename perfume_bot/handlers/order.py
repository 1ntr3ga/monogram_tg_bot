"""Оформление заказа (FSM): адрес -> контакты -> подтверждение -> уведомление админов."""
import logging
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

import database as db
from config import ADMIN_IDS
from keyboards import cancel_kb, empty_cart_kb, order_confirm_kb, write_buyer_kb
from states import OrderStates
from utils import (
    apply_discount,
    cart_total,
    edit_or_send,
    fmt_price,
    format_items,
    show_screen,
    user_link,
)

router = Router(name="order")
log = logging.getLogger(__name__)


@router.callback_query(F.data == "order:start")
async def order_start(callback: CallbackQuery, state: FSMContext) -> None:
    items = await db.get_cart(callback.from_user.id)
    if not items:
        await callback.answer("Корзина пуста", show_alert=True)
        return
    await state.set_state(OrderStates.address)
    await callback.answer()
    await edit_or_send(
        callback,
        "📍 <b>Шаг 1/2.</b> Введите адрес доставки или пункт выдачи\n"
        "(город, улица, дом, квартира / название ПВЗ):",
        cancel_kb("order"),
    )


@router.message(OrderStates.address, F.text)
async def got_address(message: Message, state: FSMContext) -> None:
    address = (message.text or "").strip()
    if len(address) < 5 or len(address) > 300:
        await show_screen(
            message,
            "⚠️ Адрес слишком короткий или длинный. Введите его полностью:",
            cancel_kb("order"),
        )
        return
    await state.update_data(address=address)
    await state.set_state(OrderStates.contact)
    await show_screen(
        message,
        "📞 <b>Шаг 2/2.</b> Укажите контактные данные: ФИО и номер телефона:",
        cancel_kb("order"),
    )


@router.message(OrderStates.contact, F.text)
async def got_contact(message: Message, state: FSMContext) -> None:
    contact = (message.text or "").strip()
    if len(contact) < 5 or len(contact) > 200:
        await show_screen(
            message,
            "⚠️ Укажите ФИО и телефон (минимум 5 символов):",
            cancel_kb("order"),
        )
        return
    await state.update_data(contact=contact)

    items = await db.get_cart(message.from_user.id)  # type: ignore[union-attr]
    if not items:
        await state.clear()
        await show_screen(message, "🛒 Корзина пуста.", empty_cart_kb())
        return
    data = await state.get_data()
    subtotal = cart_total(items)
    promo_row = await db.get_cart_promo(message.from_user.id)  # type: ignore[union-attr]
    promo = promo_row if db.promo_is_active(promo_row) else None

    text = (
        "📋 <b>Проверьте ваш заказ</b>\n\n"
        f"{format_items(items)}\n\n"
        f"📍 Адрес: {escape(data['address'])}\n"
        f"📞 Контакты: {escape(contact)}\n\n"
    )
    if promo is not None:
        discount_amount, total = apply_discount(subtotal, int(promo["discount"]))
        text += (
            f"🏷 Промокод: <code>{escape(promo['code'])}</code> — скидка {promo['discount']}% "
            f"(−{fmt_price(discount_amount)})\n"
        )
    else:
        total = subtotal
    text += f"💰 <b>Итого: {fmt_price(total)}</b>"

    await state.set_state(OrderStates.confirm)
    await show_screen(message, text, order_confirm_kb())


@router.message(StateFilter(OrderStates.address, OrderStates.contact, OrderStates.confirm))
async def wrong_input(message: Message) -> None:
    """Любой неподходящий ввод на шагах оформления."""
    await show_screen(
        message,
        "⚠️ Пожалуйста, отправьте текстовое сообщение или нажмите кнопку.",
        cancel_kb("order"),
    )


@router.callback_query(OrderStates.confirm, F.data == "order:confirm")
async def confirm_order(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    user = callback.from_user
    promo_row = await db.get_cart_promo(user.id)
    promo_code = promo_row["code"] if db.promo_is_active(promo_row) else None
    order = await db.create_order(
        user.id,
        user.username,
        user.full_name,
        data["contact"],
        data["address"],
        promo_code=promo_code,
    )
    await state.clear()
    if order is None:
        await callback.answer("Корзина пуста", show_alert=True)
        await edit_or_send(callback, "🛒 Корзина пуста.", empty_cart_kb())
        return

    await callback.answer("Заказ принят!")
    accepted = (
        f"✅ Ваш заказ №{order['id']} принят! Администратор скоро свяжется с вами "
        "для уточнения деталей и оплаты."
    )
    if order.get("promo_code"):
        accepted += (
            f"\n🏷 Промокод <code>{escape(order['promo_code'])}</code>: "
            f"скидка {order['discount']}% (−{fmt_price(order['discount_amount'])})"
        )
    await edit_or_send(callback, accepted)

    # --- Уведомление всем администраторам ---
    username = f"@{escape(user.username)}" if user.username else "нет username"
    if order.get("promo_code"):
        promo_line = (
            f"🏷 Промокод: <code>{escape(order['promo_code'])}</code> — скидка "
            f"{order['discount']}% (−{fmt_price(order['discount_amount'])})\n"
        )
    elif promo_code:
        promo_line = (
            f"⚠️ Промокод <code>{escape(promo_code)}</code> не применён — "
            "лимит применений исчерпан.\n"
        )
    else:
        promo_line = ""
    text = (
        f"🆕 <b>Новый заказ №{order['id']}</b>\n\n"
        f"👤 Покупатель: {user_link(user.id, user.full_name)} ({username})\n"
        f"🆔 ID: <code>{user.id}</code>\n"
        f"🔗 tg://user?id={user.id}\n\n"
        f"🧴 <b>Состав заказа:</b>\n{format_items(order['items'])}\n\n"
        f"📍 Адрес: {escape(data['address'])}\n"
        f"📞 Контакты: {escape(data['contact'])}\n\n"
        f"{promo_line}"
        f"💰 <b>Итого: {fmt_price(order['total'])}</b>"
    )
    for admin_id in ADMIN_IDS:
        try:
            await callback.bot.send_message(  # type: ignore[union-attr]
                admin_id, text, reply_markup=write_buyer_kb(user.id)
            )
        except TelegramAPIError as e:  # админ не нажал /start у бота и т.п.
            log.warning("Не удалось уведомить админа %s: %s", admin_id, e)
