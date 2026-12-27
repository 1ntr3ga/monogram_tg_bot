"""Админ-панель: добавление, редактирование и удаление товаров, промокоды."""
import re
from html import escape
from math import ceil

from aiogram import F, Router
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

import database as db
from config import ADMIN_IDS
from keyboards import (
    PROMOS_PER_PAGE,
    add_more_kb,
    admin_menu_kb,
    admin_product_kb,
    cancel_kb,
    delete_confirm_kb,
    products_page_kb,
    promo_delete_kb,
    promo_list_kb,
    skip_photo_kb,
)
from states import AddProduct, EditProduct, PromoCreate
from utils import edit_or_send, fmt_price, parse_positive_int, show_screen

router = Router(name="admin")
# Весь роутер — только для администраторов
router.message.filter(F.from_user.id.in_(ADMIN_IDS))
router.callback_query.filter(F.from_user.id.in_(ADMIN_IDS))

NUM_HINT = "⚠️ Введите целое положительное число (например: <code>10</code>)."


# ================================================================ Меню
@router.message(Command("admin"))
async def cmd_admin(message: Message, state: FSMContext) -> None:
    await state.clear()
    await show_screen(message, "🛠 <b>Админ-панель</b>", admin_menu_kb())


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


VOLUME_PROMPT = "Шаг 4/4. Введите объём в мл (например: <code>10</code>):"


@router.message(AddProduct.name, F.text)
async def add_name(message: Message, state: FSMContext) -> None:
    name = (message.text or "").strip()
    if not 2 <= len(name) <= 100:
        await show_screen(
            message, "⚠️ Название должно быть от 2 до 100 символов.", cancel_kb("admin")
        )
        return
    await state.update_data(name=name)
    await state.set_state(AddProduct.description)
    await show_screen(
        message, "Шаг 2/4. Введите описание (до 800 символов):", cancel_kb("admin")
    )


@router.message(AddProduct.description, F.text)
async def add_description(message: Message, state: FSMContext) -> None:
    desc = (message.text or "").strip()
    if not 1 <= len(desc) <= 800:
        await show_screen(message, "⚠️ Описание: от 1 до 800 символов.", cancel_kb("admin"))
        return
    await state.update_data(description=desc)
    await state.set_state(AddProduct.photo)
    await show_screen(
        message,
        "Шаг 3/4. Отправьте фото товара или нажмите «Пропустить»:",
        skip_photo_kb(),
    )


@router.message(AddProduct.photo, F.photo)
async def add_photo(message: Message, state: FSMContext) -> None:
    await state.update_data(photo_id=message.photo[-1].file_id)  # type: ignore[index]
    await state.set_state(AddProduct.volume)
    await show_screen(message, VOLUME_PROMPT, cancel_kb("admin"))


@router.callback_query(AddProduct.photo, F.data == "addp:skip")
async def add_skip_photo(callback: CallbackQuery, state: FSMContext) -> None:
    await state.update_data(photo_id=None)
    await state.set_state(AddProduct.volume)
    await edit_or_send(callback, VOLUME_PROMPT, cancel_kb("admin"))
    await callback.answer()


@router.message(AddProduct.photo)
async def add_photo_wrong(message: Message) -> None:
    await show_screen(
        message,
        "⚠️ Отправьте именно фото или нажмите «Пропустить».",
        skip_photo_kb(),
    )


@router.message(AddProduct.volume, F.text)
async def add_volume(message: Message, state: FSMContext) -> None:
    volume = parse_positive_int(message.text)
    if volume is None:
        await show_screen(message, NUM_HINT, cancel_kb("admin"))
        return
    await state.update_data(cur_volume=volume)
    await state.set_state(AddProduct.price)
    await show_screen(
        message,
        f"Введите цену для {volume} мл (в ₽, целое число):",
        cancel_kb("admin"),
    )


@router.message(AddProduct.price, F.text)
async def add_price(message: Message, state: FSMContext) -> None:
    price = parse_positive_int(message.text)
    if price is None:
        await show_screen(message, NUM_HINT, cancel_kb("admin"))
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
    await show_screen(
        message,
        f"✅ Добавлено.\n\n<b>Текущие варианты:</b>\n{lines}",
        add_more_kb(),
    )


@router.callback_query(AddProduct.more, F.data == "addp:more")
async def add_more(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AddProduct.volume)
    await edit_or_send(callback, VOLUME_PROMPT, cancel_kb("admin"))
    await callback.answer()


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
    await show_screen(message, "Выберите действие кнопкой ниже.", add_more_kb())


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
        await show_screen(target, text, kb)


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
        await show_screen(message, NUM_HINT, cancel_kb("admin"))
        return
    data = await state.get_data()
    await db.update_variant_price(data["variant_id"], price)
    await state.clear()
    view = await product_view(data["product_id"])
    if view is None:
        text, kb = "Товар не найден.", admin_menu_kb()
    else:
        text, kb = view
    await show_screen(message, f"✅ Цена обновлена.\n\n{text}", kb)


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
        await show_screen(message, NUM_HINT, cancel_kb("admin"))
        return
    await state.update_data(volume=volume)
    await state.set_state(EditProduct.new_volume_price)
    await show_screen(message, f"Введите цену для {volume} мл (в ₽):", cancel_kb("admin"))


@router.message(EditProduct.new_volume_price, F.text)
async def var_add_price(message: Message, state: FSMContext) -> None:
    price = parse_positive_int(message.text)
    if price is None:
        await show_screen(message, NUM_HINT, cancel_kb("admin"))
        return
    data = await state.get_data()
    await db.upsert_variant(data["product_id"], data["volume"], price)  # если объём есть — обновит цену
    await state.clear()
    view = await product_view(data["product_id"])
    if view is None:
        text, kb = "Товар не найден.", admin_menu_kb()
    else:
        text, kb = view
    await show_screen(message, f"✅ Объём сохранён.\n\n{text}", kb)


# ================================================================ Промокоды
PROMO_CODE_RE = re.compile(r"^[A-ZА-ЯЁ0-9_-]{3,32}$")
MAX_PROMO_USES = 1_000_000


async def promo_panel(page: int = 0) -> tuple[str, InlineKeyboardMarkup]:
    """Текст и клавиатура панели со списком всех промокодов."""
    promos = await db.get_promos()
    if not promos:
        return (
            "🏷 <b>Промокоды</b>\n\n"
            "Промокодов пока нет. Нажмите «➕ Создать промокод», чтобы добавить первый.",
            promo_list_kb([], 0, 1),
        )

    total_pages = max(1, ceil(len(promos) / PROMOS_PER_PAGE))
    page = min(max(page, 0), total_pages - 1)
    chunk = promos[page * PROMOS_PER_PAGE:(page + 1) * PROMOS_PER_PAGE]

    lines = ["🏷 <b>Промокоды</b>", ""]
    for p in chunk:
        used = int(p["used_count"])
        left = int(p["max_uses"]) - used
        if left <= 0:
            status = "⌛ исчерпан"
        elif used == 0:
            status = "✅ активен, ещё не использовался"
        else:
            status = f"✅ активен, осталось {left}"
        lines.append(
            f"• <code>{escape(p['code'])}</code> — скидка {p['discount']}% • "
            f"использований: {p['used_count']}/{p['max_uses']} • {status}"
        )
    lines.append("")
    lines.append("Нажмите «🗑 Удалить …», чтобы убрать промокод.")
    return "\n".join(lines), promo_list_kb(chunk, page, total_pages)


@router.callback_query(F.data.startswith("promo:list"))
async def promo_list(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    parts = (callback.data or "").split(":")
    page = int(parts[2]) if len(parts) > 2 and parts[2].isdigit() else 0
    text, kb = await promo_panel(page)
    await edit_or_send(callback, text, kb)
    await callback.answer()


@router.callback_query(F.data == "promo:new")
async def promo_new(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await state.set_state(PromoCreate.code)
    await edit_or_send(
        callback,
        "➕ <b>Новый промокод</b>\n\n"
        "Шаг 1/3. Введите код промокода (буквы, цифры, «-» и «_», 3–32 символа, "
        "например: <code>SALE15</code>):",
        cancel_kb("admin"),
    )
    await callback.answer()


@router.message(PromoCreate.code, F.text)
async def promo_code_entered(message: Message, state: FSMContext) -> None:
    code = (message.text or "").strip().upper()
    if not PROMO_CODE_RE.match(code):
        await show_screen(
            message,
            "⚠️ Код должен быть длиной 3–32 символа и состоять из букв, цифр, «-» и «_». "
            "Введите другой код:",
            cancel_kb("admin"),
        )
        return
    if await db.get_promo(code) is not None:
        await show_screen(
            message,
            "⚠️ Промокод с таким кодом уже существует. Введите другой код:",
            cancel_kb("admin"),
        )
        return
    await state.update_data(code=code)
    await state.set_state(PromoCreate.discount)
    await show_screen(
        message,
        "Шаг 2/3. Введите размер скидки в процентах на всю корзину (целое число от 1 до 99):",
        cancel_kb("admin"),
    )


@router.message(PromoCreate.discount, F.text)
async def promo_discount_entered(message: Message, state: FSMContext) -> None:
    discount = parse_positive_int(message.text)
    if discount is None or not 1 <= discount <= 99:
        await show_screen(
            message,
            "⚠️ Скидка должна быть целым числом от 1 до 99 (например: <code>15</code>).",
            cancel_kb("admin"),
        )
        return
    await state.update_data(discount=discount)
    await state.set_state(PromoCreate.max_uses)
    await show_screen(
        message,
        "Шаг 3/3. Сколько всего раз можно применить этот промокод? "
        "Введите целое число (например: <code>10</code>):",
        cancel_kb("admin"),
    )


@router.message(PromoCreate.max_uses, F.text)
async def promo_max_uses_entered(message: Message, state: FSMContext) -> None:
    max_uses = parse_positive_int(message.text)
    if max_uses is None or max_uses > MAX_PROMO_USES:
        await show_screen(
            message,
            "⚠️ Введите целое число применений от 1 до 1 000 000:",
            cancel_kb("admin"),
        )
        return
    data = await state.get_data()
    created = await db.add_promo(data["code"], data["discount"], max_uses)
    await state.clear()
    if not created:
        await show_screen(
            message,
            "⚠️ Такой промокод уже существует. Начните создание заново.",
            admin_menu_kb(),
        )
        return
    text, kb = await promo_panel(0)
    await show_screen(
        message,
        f"✅ Промокод <code>{escape(data['code'])}</code> создан!\n"
        f"• скидка: {data['discount']}% на всю корзину\n"
        f"• применений: {max_uses}\n\n{text}",
        kb,
    )


@router.message(StateFilter(PromoCreate.code, PromoCreate.discount, PromoCreate.max_uses))
async def promo_wrong_input(message: Message) -> None:
    """Не текст на шагах создания промокода."""
    await show_screen(
        message,
        "⚠️ Пожалуйста, отправьте текстовое сообщение или нажмите «Отмена».",
        cancel_kb("admin"),
    )


@router.callback_query(F.data.startswith("promo:del:"))
async def promo_delete_ask(callback: CallbackQuery) -> None:
    promo_id = int((callback.data or "").split(":")[2])
    promo = await db.get_promo_by_id(promo_id)
    if not promo:
        await callback.answer("Промокод не найден", show_alert=True)
        return
    await edit_or_send(
        callback,
        f"⚠️ Удалить промокод <code>{escape(promo['code'])}</code>?\n\n"
        "Он перестанет действовать — в том числе у тех, кто уже ввёл его в корзине.",
        promo_delete_kb(promo_id),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("promo:delok:"))
async def promo_delete_yes(callback: CallbackQuery) -> None:
    promo_id = int((callback.data or "").split(":")[2])
    await db.delete_promo(promo_id)
    await callback.answer("Промокод удалён")
    text, kb = await promo_panel(0)
    await edit_or_send(callback, text, kb)
