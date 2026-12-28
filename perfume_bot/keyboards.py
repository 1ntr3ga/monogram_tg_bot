"""Все клавиатуры бота."""
from math import ceil
from typing import Any, Sequence

from aiogram.types import (
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    KeyboardButton,
    ReplyKeyboardMarkup,
)
from aiogram.utils.keyboard import InlineKeyboardBuilder

from config import ITEMS_PER_PAGE, REQUIRED_CHANNEL_ID, REQUIRED_CHANNEL_URL, SUPPORT_USERNAME
from utils import fmt_price

# Тексты кнопок главного меню (используются и в обработчиках)
BTN_CATALOG = "🛍 Каталог"
BTN_CART = "🛒 Корзина"
BTN_SUPPORT = "💬 Поддержка"


def main_menu() -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[[KeyboardButton(text=BTN_CATALOG), KeyboardButton(text=BTN_CART)],
                  [KeyboardButton(text=BTN_SUPPORT)]],
        resize_keyboard=True,
    )


def _btn(text: str, data: str) -> InlineKeyboardButton:
    return InlineKeyboardButton(text=text, callback_data=data)


def cancel_kb(scope: str) -> InlineKeyboardMarkup:
    """Кнопка «Отмена» для любого шага FSM. scope: order | admin | msg | reply."""
    return InlineKeyboardMarkup(inline_keyboard=[[_btn("❌ Отмена", f"cancel:{scope}")]])


def support_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[[InlineKeyboardButton(
            text="✉️ Написать в поддержку", url=f"https://t.me/{SUPPORT_USERNAME}"
        )]]
    )


def channel_url() -> str:
    """Ссылка на обязательный канал (для кнопки «Подписаться»)."""
    if REQUIRED_CHANNEL_URL:
        return REQUIRED_CHANNEL_URL
    if REQUIRED_CHANNEL_ID.startswith("@"):
        return f"https://t.me/{REQUIRED_CHANNEL_ID[1:]}"
    return ""


def subscribe_kb() -> InlineKeyboardMarkup:
    """Кнопки «Подписаться на канал» и «Я подписался»."""
    kb = InlineKeyboardBuilder()
    url = channel_url()
    if url:
        kb.row(InlineKeyboardButton(text="📢 Подписаться на канал", url=url))
    kb.row(_btn("✅ Я подписался", "sub:check"))
    return kb.as_markup()


# ---------------------------------------------------------------- Списки с пагинацией
def products_page_kb(
    products: Sequence[Any],
    page: int,
    page_prefix: str,
    item_prefix: str,
    back_cb: str | None = None,
) -> InlineKeyboardMarkup:
    """
    Универсальный список товаров с пагинацией.
    page_prefix: callback страницы -> f"{page_prefix}:{n}"
    item_prefix: callback товара  -> f"{item_prefix}:{product_id}"
    """
    total_pages = max(1, ceil(len(products) / ITEMS_PER_PAGE))
    page = min(max(page, 0), total_pages - 1)
    chunk = products[page * ITEMS_PER_PAGE:(page + 1) * ITEMS_PER_PAGE]

    kb = InlineKeyboardBuilder()
    for p in chunk:
        kb.row(_btn(f"🧴 {p['name']}", f"{item_prefix}:{p['id']}"))
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(_btn("◀️", f"{page_prefix}:{page - 1}"))
        nav.append(_btn(f"{page + 1}/{total_pages}", "noop"))
        if page < total_pages - 1:
            nav.append(_btn("▶️", f"{page_prefix}:{page + 1}"))
        kb.row(*nav)
    if back_cb:
        kb.row(_btn("◀️ Назад", back_cb))
    return kb.as_markup()


def product_card_kb(variants: Sequence[Any]) -> InlineKeyboardMarkup:
    """Кнопки объёмов под карточкой товара."""
    kb = InlineKeyboardBuilder()
    for v in variants:
        kb.row(_btn(f"{v['volume']} мл — {fmt_price(v['price'])}", f"add:{v['id']}"))
    kb.row(_btn("◀️ К каталогу", "cat:p:0"), _btn("🛒 Корзина", "cart:show"))
    return kb.as_markup()


def after_add_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_btn("🛍 Продолжить покупки", "cat:p:0")],
        [_btn("🛒 Перейти в корзину", "cart:show")],
    ])


# ---------------------------------------------------------------- Корзина / заказ
def cart_kb(items: Sequence[dict[str, Any]], has_promo: bool = False) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for i in items:
        kb.row(_btn(f"❌ {i['name']}, {i['volume']} мл", f"cart:del:{i['cart_id']}"))
    if has_promo:
        kb.row(_btn("❌ Убрать промокод", "cart:promo:clear"))
    else:
        kb.row(_btn("🏷 Применить промокод", "cart:promo:add"))
    kb.row(_btn("🗑 Очистить корзину", "cart:clear"))
    kb.row(_btn("✅ Оформить / Оплатить", "order:start"))
    kb.row(_btn("🛍 Продолжить покупки", "cat:p:0"))
    return kb.as_markup()


def empty_cart_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn("🛍 В каталог", "cat:p:0")]])


def order_confirm_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_btn("✅ Подтвердить заказ", "order:confirm")],
        [_btn("❌ Отмена", "cancel:order")],
    ])


# ---------------------------------------------------------------- Связь админ <-> покупатель
def write_buyer_kb(user_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn("✉️ Написать покупателю", f"write:{user_id}")]])


def reply_to_admin_kb(admin_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[[_btn("💬 Ответить", f"reply:{admin_id}")]])


# ---------------------------------------------------------------- Админка
def admin_menu_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_btn("➕ Добавить парфюм", "adm:add")],
        [_btn("✏️ Редактировать / удалить товар", "adm:list:0")],
        [_btn("🏷 Промокоды", "promo:list:0")],
    ])


PROMOS_PER_PAGE = 10


def promo_list_kb(
    promos_page: Sequence[Any], page: int, total_pages: int
) -> InlineKeyboardMarkup:
    """Панель промокодов: создание, удаление по коду, пагинация, назад."""
    kb = InlineKeyboardBuilder()
    kb.row(_btn("➕ Создать промокод", "promo:new"))
    for p in promos_page:
        kb.row(_btn(f"🗑 Удалить {p['code']}", f"promo:del:{p['id']}"))
    if total_pages > 1:
        nav = []
        if page > 0:
            nav.append(_btn("◀️", f"promo:list:{page - 1}"))
        nav.append(_btn(f"{page + 1}/{total_pages}", "noop"))
        if page < total_pages - 1:
            nav.append(_btn("▶️", f"promo:list:{page + 1}"))
        kb.row(*nav)
    kb.row(_btn("◀️ Назад", "adm:menu"))
    return kb.as_markup()


def promo_delete_kb(promo_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_btn("✅ Да, удалить", f"promo:delok:{promo_id}")],
        [_btn("◀️ Нет, назад", "promo:list:0")],
    ])


def skip_photo_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_btn("⏭ Пропустить", "addp:skip")],
        [_btn("❌ Отмена", "cancel:admin")],
    ])


def add_more_kb() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_btn("➕ Добавить ещё объём", "addp:more")],
        [_btn("💾 Сохранить товар", "addp:save")],
        [_btn("❌ Отмена", "cancel:admin")],
    ])


def admin_product_kb(product_id: int, variants: Sequence[Any]) -> InlineKeyboardMarkup:
    kb = InlineKeyboardBuilder()
    for v in variants:
        kb.row(
            _btn(f"✏️ {v['volume']} мл — {fmt_price(v['price'])}", f"var:price:{v['id']}"),
            _btn("🗑", f"var:del:{v['id']}"),
        )
    kb.row(_btn("➕ Добавить объём", f"var:add:{product_id}"))
    kb.row(_btn("🗑 Удалить товар целиком", f"delp:ask:{product_id}"))
    kb.row(_btn("◀️ К списку", "adm:list:0"), _btn("🏠 Меню", "adm:menu"))
    return kb.as_markup()


def delete_confirm_kb(product_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [_btn("✅ Да, удалить", f"delp:yes:{product_id}")],
        [_btn("◀️ Нет, назад", f"adm:prod:{product_id}")],
    ])
