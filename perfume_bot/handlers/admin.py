"""Админ-панель: добавление, редактирование и удаление товаров."""
from html import escape

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import database as db
from config import ADMIN_IDS
from keyboards import (
    add_more_kb,
    admin_menu_kb,
    admin_product_kb,
    cancel_kb,
    delete_confirm_kb,
    products_page_kb,
    skip_photo_kb,
)
from states import AddProduct, EditProduct
from utils import edit_or_send, fmt_price, parse_positive_int

router = Router(name="admin")
# Весь роутер — только для администраторов
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))

NUM_HINT = "⚠️ Введите целое положительное число (например: <code>10</code>)."


# ================================================================ Меню
@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("🛠 <b>Админ-панель</b>", reply_markup=admin_menu_kb())


@router.callback_query(F.data == "adm:menu")
async def admin_menu(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await edit_or_send(callback, "🛠 <b>Админ-панель</b>", admin_menu_kb())
    await callback.answer()


# ================================================================ Добавление товара
@router.callback_query(F.data == "adm:add")
async def add_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(AddProduct.name)
    await state.update_data(variants=[])
    await edit_or_send(callback, "➕ <b>Новый парфюм</b>\n\nШаг 1/4. Введите название:", cancel_kb("admin"))
    await callback.answer()


@router.message(AddProduct.name, F.text)
async def add_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not 2 <= len(name) <= 100:
        await message.answer("⚠️ Название должно быть от 2 до 100 символов.", reply_markup=cancel_kb("admin"))
        return
    await state.update_data(name=name)
    await state.set_state(AddProduct.description)
    await message.answer("Шаг 2/4. Введите описание (до 800 символов):", reply_markup=cancel_kb("admin"))


@router.message(AddProduct.description, F.text)
async def add_description(message: Message, state: FSMContext) -> None:
    desc = (message.text or "").strip()
    if not 1 <= len(desc) <= 800:
        await message.answer("⚠️ Описание: от 1 до 800 символов.", reply_markup=cancel_kb("admin"))
        return
    await state.update_data(description=desc)
    await state.set_state(AddProduct.photo)
    await message.answer("Шаг 3/4. Отправьте фото товара или нажмите «Пропустить»:",
                         reply_markup=skip_photo_kb())


async def _ask_volume(message: Message, state: FSMContext) -> None:
    await state.set_state(AddProduct.volume)
    await message.answer("Шаг 4/4. Введите объём в мл (например: <code>10</code>):",
                         reply_markup=cancel_kb("admin"))


@router.message(AddProduct.photo, F.photo)
async def add_photo(message: Message, state: FSMContext) -> None:
    await state.update_data(photo_id=message.photo[-1].file_id)  # type: ignore[index]
    await _ask_volume(message, state)


@router.callback_query(AddProduct.photo, F.data == "addp:skip")
async def add_skip_photo(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(photo_id=None)
    await callback.answer()
    if isinstance(callback.message, Message):
        await _ask_volume(callback.message, state)


@router.message(AddProduct.photo)
async def add_photo_wrong(message: Message) -> None:
    await message.answer("⚠️ Отправьте именно фото или нажмите «Пропустить».", reply_markup=skip_photo_kb())


@router.message(AddProduct.volume, F.text)
async def add_volume(message: Message, state: FSMContext) -> None:
    volume = parse_positive_int(message.text)
    if volume is None:
        await message.answer(NUM_HINT, reply_markup=cancel_kb("admin"))
        return
    await state.update_data(cur_volume=volume)
    await state.set_state(AddProduct.price)
    await message.answer(f"Введите цену для {volume} мл (в ₽, целое число):", reply_markup=cancel_kb("admin"))


@router.message(AddProduct.price, F.text)
async def add_price(message: Message, state: FSMContext) -> None:
    price = parse_positive_int(message.text)
    if price is None:
        await message.answer(NUM_HINT, reply_markup=cancel_kb("admin"))
        return
    data = await state.get_data()
    volume = data["cur_volume"]
    # Список [объём, цена]; если такой объём уже вводили — заменяем цену
    variants = [v for v in data.get("variants", []) if v[0] != volume]
    variants.append([volume, price])
    variants.sort()
    await state.update_data(variants=variants)
    await state.set_state(AddProduct.more)
    lines = "\n".join(f"• {v} мл — {fmt_price(p)}" for v, p in variants)
    await message.answer(f"✅ Добавлено.\n\n<b>Текущие варианты:</b>\n{lines}", reply_markup=add_more_kb())


@router.callback_query(AddProduct.more, F.data == "addp:more")
async def add_more(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await _ask_volume(callback.message, state)


@router.callback_query(AddProduct.more, F.data == "addp:save")
async def add_save(callback: CallbackQuery, state: FSMContext) -> None:
    data = await state.get_data()
    variants = [(v, p) for v, p in data.get("variants", [])]
    if not variants:
        await callback.answer("Добавьте хотя бы один объём", show_alert=True)
        return
    product_id = await db.add_product(
        data["name"], data["description"], data.get("photo_id"), variants
    )
    await state.clear()
    await callback.answer("Сохранено")
    await edit_or_send(callback, f"✅ Товар «{escape(data['name'])}» сохранён (ID {product_id}).",
                       admin_menu_kb())


@router.message(AddProduct.more)
async def add_more_text(message: Message) -> None:
    await message.answer("Выберите действие кнопкой ниже.", reply_markup=add_more_kb())


# ================================================================ Редактирование / удаление
async def product_view(product_id: int) -> tuple[str, InlineKeyboardMarkup] | None:
    product = await db.get_product(product_id)
    if not product:
        return None
    variants = await db.get_variants(product_id)
    text = (
        f"🧴 <b>{escape(product['name'])}</b> (ID {product_id})\n\n"
        f"{escape(product['description'])}\n\n"
        f"📷 Фото: {'есть' if product['photo_id'] else 'нет'}\n"
        f"<b>Объёмы и цены</b> (нажмите, чтобы изменить цену):"
    )
    if not variants:
        text += "\n— пока нет ни одного объёма"
    return text, admin_product_kb(product_id, variants)


async def show_product(target: CallbackQuery | Message, product_id: int) -> None:
    view = await product_view(product_id)
    if view is None:
        text, kb = "Товар не найден.", admin_menu_kb()
    else:
        text, kb = view
    if isinstance(target, CallbackQuery):
        await edit_or_send(target, text, kb)
    else:
        await target.answer(text, reply_markup=kb)


@router.callback_query(F.data.startswith("adm:list:"))
async def list_products(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    page = int((callback.data or "").split(":")[2])
    products = await db.get_products()
    if not products:
        await edit_or_send(callback, "Товаров пока нет. Добавьте первый!", admin_menu_kb())
    else:
        await edit_or_send(
            callback,
            "✏️ <b>Выберите товар для редактирования:</b>",
            products_page_kb(products, page, "adm:list", "adm:prod", back_cb="adm:menu"),
        )
    await callback.answer()


@router.callback_query(F.data.startswith("adm:prod:"))
async def open_product(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await show_product(callback, int((callback.data or "").split(":")[2]))
    await callback.answer()


# ---- удаление товара
@router.callback_query(F.data.startswith("delp:ask:"))
async def delete_ask(callback: CallbackQuery) -> None:
    product_id = int((callback.data or "").split(":")[2])
    await edit_or_send(callback, "⚠️ Удалить товар целиком вместе со всеми объёмами?",
                       delete_confirm_kb(product_id))
    await callback.answer()


@router.callback_query(F.data.startswith("delp:yes:"))
async def delete_yes(callback: CallbackQuery) -> None:
    await db.delete_product(int((callback.data or "").split(":")[2]))
    await callback.answer("Товар удалён")
    await edit_or_send(callback, "🗑 Товар удалён.", admin_menu_kb())


# ---- изменение цены объёма
@router.callback_query(F.data.startswith("var:price:"))
async def var_price_start(callback: CallbackQuery, state: FSMContext) -> None:
    variant = await db.get_variant(int((callback.data or "").split(":")[2]))
    if not variant:
        await callback.answer("Вариант не найден", show_alert=True)
        return
    await state.set_state(EditProduct.new_price)
    await state.update_data(variant_id=variant["id"], product_id=variant["product_id"])
    await callback.answer()
    await edit_or_send(
        callback,
        f"Введите новую цену для {variant['volume']} мл (сейчас {fmt_price(variant['price'])}):",
        cancel_kb("admin"),
    )


@router.message(EditProduct.new_price, F.text)
async def var_price_done(message: Message, state: FSMContext) -> None:
    price = parse_positive_int(message.text)
    if price is None:
        await message.answer(NUM_HINT, reply_markup=cancel_kb("admin"))
        return
    data = await state.get_data()
    await db.update_variant_price(data["variant_id"], price)
    await state.clear()
    await message.answer("✅ Цена обновлена.")
    await show_product(message, data["product_id"])


# ---- удаление объёма
@router.callback_query(F.data.startswith("var:del:"))
async def var_delete(callback: CallbackQuery) -> None:
    variant = await db.get_variant(int((callback.data or "").split(":")[2]))
    if not variant:
        await callback.answer("Уже удалён", show_alert=True)
        return
    await db.delete_variant(variant["id"])
    await callback.answer(f"Объём {variant['volume']} мл удалён")
    await show_product(callback, variant["product_id"])


# ---- добавление нового объёма к существующему товару
@router.callback_query(F.data.startswith("var:add:"))
async def var_add_start(callback: CallbackQuery, state: FSMContext) -> None:
    product_id = int((callback.data or "").split(":")[2])
    await state.set_state(EditProduct.new_volume)
    await state.update_data(product_id=product_id)
    await callback.answer()
    await edit_or_send(callback, "Введите новый объём в мл (например: <code>30</code>):", cancel_kb("admin"))


@router.message(EditProduct.new_volume, F.text)
async def var_add_volume(message: Message, state: FSMContext) -> None:
    volume = parse_positive_int(message.text)
    if volume is None:
        await message.answer(NUM_HINT, reply_markup=cancel_kb("admin"))
        return
    await state.update_data(volume=volume)
    await state.set_state(EditProduct.new_volume_price)
    await message.answer(f"Введите цену для {volume} мл (в ₽):", reply_markup=cancel_kb("admin"))


@router.message(EditProduct.new_volume_price, F.text)
async def var_add_price(message: Message, state: FSMContext) -> None:
    price = parse_positive_int(message.text)
    if price is None:
        await message.answer(NUM_HINT, reply_markup=cancel_kb("admin"))
        return
    data = await state.get_data()
    await db.upsert_variant(data["product_id"], data["volume"], price)  # если объём есть — обновит цену
    await state.clear()
    await message.answer("✅ Объём сохранён.")
    await show_product(message, data["product_id"])
