"""Клиентская часть: каталог, карточка товара, добавление в корзину, поддержка."""
from contextlib import suppress
from html import escape

from aiogram import F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import database as db
from keyboards import (
    BTN_CATALOG,
    BTN_SUPPORT,
    after_add_kb,
    product_card_kb,
    products_page_kb,
    support_kb,
)
from utils import edit_or_send, fmt_price

router = Router(name="client")


async def catalog_view(page: int) -> tuple[str, InlineKeyboardMarkup | None]:
    products = await db.get_products()
    if not products:
        return "😔 Каталог пока пуст. Загляните позже!", None
    return (
        "🛍 <b>Каталог ароматов</b>\nВыберите парфюм:",
        products_page_kb(products, page, "cat:p", "prod"),
    )


@router.message(F.text == BTN_CATALOG)
async def open_catalog(message: Message, state: FSMContext) -> None:
    await state.clear()  # выход из любого незавершённого сценария
    text, kb = await catalog_view(0)
    await message.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("cat:p:"))
async def catalog_page(callback: CallbackQuery) -> None:
    page = int((callback.data or "cat:p:0").split(":")[2])
    text, kb = await catalog_view(page)
    await edit_or_send(callback, text, kb)
    await callback.answer()


@router.callback_query(F.data.startswith("prod:"))
async def product_card(callback: CallbackQuery) -> None:
    product_id = int((callback.data or "").split(":")[1])
    product = await db.get_product(product_id)
    if not product:
        await callback.answer("Товар больше недоступен", show_alert=True)
        return
    variants = await db.get_variants(product_id)

    text = f"<b>{escape(product['name'])}</b>\n\n{escape(product['description'])}\n\n"
    text += "Выберите объём:" if variants else "Нет доступных объёмов."
    kb = product_card_kb(variants)

    await callback.answer()
    msg = callback.message
    if product["photo_id"] and isinstance(msg, Message):
        try:
            with suppress(TelegramAPIError):
                await msg.delete()
            await msg.answer_photo(product["photo_id"], caption=text, reply_markup=kb)
            return
        except TelegramAPIError:
            pass  # фото не отправилось — покажем текстом
    await edit_or_send(callback, text, kb)


@router.callback_query(F.data.startswith("add:"))
async def add_to_cart(callback: CallbackQuery) -> None:
    variant_id = int((callback.data or "").split(":")[1])
    variant = await db.get_variant(variant_id)
    if not variant:
        await callback.answer("Этот вариант больше недоступен", show_alert=True)
        return
    await db.add_to_cart(callback.from_user.id, variant_id)
    await callback.answer("✅ Добавлено в корзину")
    if isinstance(callback.message, Message):
        await callback.message.answer(
            f"✅ <b>{escape(variant['product_name'])}</b>, {variant['volume']} мл — "
            f"{fmt_price(variant['price'])}\nдобавлен в корзину.",
            reply_markup=after_add_kb(),
        )


@router.message(F.text == BTN_SUPPORT)
async def support(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(
        "💬 Есть вопросы? Напишите нашему администратору — он поможет!",
        reply_markup=support_kb(),
    )
