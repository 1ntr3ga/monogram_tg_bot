"""Работа с SQLite через aiosqlite."""
from contextlib import asynccontextmanager
from typing import Any

import aiosqlite

from config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    photo_id    TEXT
);

CREATE TABLE IF NOT EXISTS variants (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id INTEGER NOT NULL REFERENCES products(id) ON DELETE CASCADE,
    volume     INTEGER NOT NULL,          -- объём в мл
    price      INTEGER NOT NULL,          -- цена за этот объём
    UNIQUE (product_id, volume)
);

CREATE TABLE IF NOT EXISTS cart (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    variant_id INTEGER NOT NULL REFERENCES variants(id) ON DELETE CASCADE,
    quantity   INTEGER NOT NULL DEFAULT 1,
    UNIQUE (user_id, variant_id)
);

CREATE TABLE IF NOT EXISTS orders (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id    INTEGER NOT NULL,
    username   TEXT,
    full_name  TEXT,
    contact    TEXT NOT NULL,
    address    TEXT NOT NULL,
    total      INTEGER NOT NULL,
    promo_code TEXT,                      -- применённый промокод (снимок)
    discount   INTEGER NOT NULL DEFAULT 0, -- скидка в % на весь заказ
    status     TEXT NOT NULL DEFAULT 'new',
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Состав заказа хранится «снимком»: название/цена не изменятся, даже если товар удалят
CREATE TABLE IF NOT EXISTS order_items (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    order_id     INTEGER NOT NULL REFERENCES orders(id) ON DELETE CASCADE,
    product_name TEXT NOT NULL,
    volume       INTEGER NOT NULL,
    price        INTEGER NOT NULL,
    quantity     INTEGER NOT NULL
);

-- Промокоды магазина (создаются администратором)
CREATE TABLE IF NOT EXISTS promo_codes (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    code       TEXT NOT NULL UNIQUE,      -- код в верхнем регистре (нормализуется в Python)
    discount   INTEGER NOT NULL,          -- скидка в % на всю корзину (1..99)
    max_uses   INTEGER NOT NULL,          -- сколько всего раз можно применить
    used_count INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);

-- Промокод, выбранный пользователем в корзине
CREATE TABLE IF NOT EXISTS cart_promo (
    user_id INTEGER PRIMARY KEY,
    code    TEXT NOT NULL
);
"""

CART_QUERY = """
SELECT c.id AS cart_id, p.name AS name, v.volume AS volume,
       v.price AS price, c.quantity AS quantity
FROM cart c
JOIN variants v ON v.id = c.variant_id
JOIN products p ON p.id = v.product_id
WHERE c.user_id = ?
ORDER BY c.id
"""


@asynccontextmanager
async def get_db():
    """Открывает соединение с включёнными внешними ключами и Row-фабрикой."""
    async with aiosqlite.connect(DB_PATH) as db:
        await db.execute("PRAGMA foreign_keys = ON")
        db.row_factory = aiosqlite.Row
        yield db


async def init_db() -> None:
    async with get_db() as db:
        await db.executescript(SCHEMA)
        # Миграция для баз, созданных до появления промокодов
        cur = await db.execute("PRAGMA table_info(orders)")
        order_columns = {row["name"] for row in await cur.fetchall()}
        if "promo_code" not in order_columns:
            await db.execute("ALTER TABLE orders ADD COLUMN promo_code TEXT")
        if "discount" not in order_columns:
            await db.execute("ALTER TABLE orders ADD COLUMN discount INTEGER NOT NULL DEFAULT 0")
        await db.commit()


# ---------------------------------------------------------------- Товары
async def add_product(
    name: str, description: str, photo_id: str | None, variants: list[tuple[int, int]]
) -> int:
    """Создаёт товар вместе с вариантами (объём, цена) одной транзакцией."""
    async with get_db() as db:
        cur = await db.execute(
            "INSERT INTO products (name, description, photo_id) VALUES (?, ?, ?)",
            (name, description, photo_id),
        )
        product_id = cur.lastrowid
        await db.executemany(
            "INSERT OR REPLACE INTO variants (product_id, volume, price) VALUES (?, ?, ?)",
            [(product_id, vol, price) for vol, price in variants],
        )
        await db.commit()
        return int(product_id)  # type: ignore[arg-type]


async def get_products() -> list[aiosqlite.Row]:
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM products ORDER BY name COLLATE NOCASE")
        return list(await cur.fetchall())


async def get_product(product_id: int) -> aiosqlite.Row | None:
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM products WHERE id = ?", (product_id,))
        return await cur.fetchone()


async def delete_product(product_id: int) -> None:
    async with get_db() as db:
        await db.execute("DELETE FROM products WHERE id = ?", (product_id,))
        await db.commit()


# ---------------------------------------------------------------- Варианты (объём/цена)
async def get_variants(product_id: int) -> list[aiosqlite.Row]:
    async with get_db() as db:
        cur = await db.execute(
            "SELECT * FROM variants WHERE product_id = ? ORDER BY volume", (product_id,)
        )
        return list(await cur.fetchall())


async def get_variant(variant_id: int) -> aiosqlite.Row | None:
    """Вариант вместе с названием товара."""
    async with get_db() as db:
        cur = await db.execute(
            "SELECT v.*, p.name AS product_name FROM variants v "
            "JOIN products p ON p.id = v.product_id WHERE v.id = ?",
            (variant_id,),
        )
        return await cur.fetchone()


async def upsert_variant(product_id: int, volume: int, price: int) -> None:
    """Добавляет объём или обновляет цену, если такой объём уже есть."""
    async with get_db() as db:
        await db.execute(
            "INSERT INTO variants (product_id, volume, price) VALUES (?, ?, ?) "
            "ON CONFLICT(product_id, volume) DO UPDATE SET price = excluded.price",
            (product_id, volume, price),
        )
        await db.commit()


async def update_variant_price(variant_id: int, price: int) -> None:
    async with get_db() as db:
        await db.execute("UPDATE variants SET price = ? WHERE id = ?", (price, variant_id))
        await db.commit()


async def delete_variant(variant_id: int) -> None:
    async with get_db() as db:
        await db.execute("DELETE FROM variants WHERE id = ?", (variant_id,))
        await db.commit()


# ---------------------------------------------------------------- Корзина
async def add_to_cart(user_id: int, variant_id: int) -> None:
    """Добавляет позицию; если уже есть — увеличивает количество."""
    async with get_db() as db:
        await db.execute(
            "INSERT INTO cart (user_id, variant_id, quantity) VALUES (?, ?, 1) "
            "ON CONFLICT(user_id, variant_id) DO UPDATE SET quantity = quantity + 1",
            (user_id, variant_id),
        )
        await db.commit()


async def get_cart(user_id: int) -> list[dict[str, Any]]:
    async with get_db() as db:
        cur = await db.execute(CART_QUERY, (user_id,))
        return [dict(r) for r in await cur.fetchall()]


async def remove_cart_item(cart_id: int, user_id: int) -> None:
    async with get_db() as db:
        await db.execute("DELETE FROM cart WHERE id = ? AND user_id = ?", (cart_id, user_id))
        await db.commit()


async def clear_cart(user_id: int) -> None:
    async with get_db() as db:
        await db.execute("DELETE FROM cart WHERE user_id = ?", (user_id,))
        await db.execute("DELETE FROM cart_promo WHERE user_id = ?", (user_id,))
        await db.commit()


# ---------------------------------------------------------------- Промокоды
def normalize_promo(code: str) -> str:
    """Приводит код к единому виду: без пробелов по краям, в верхнем регистре."""
    return code.strip().upper()


async def add_promo(code: str, discount: int, max_uses: int) -> bool:
    """Создаёт промокод. Возвращает False, если такой код уже существует."""
    code = normalize_promo(code)
    async with get_db() as db:
        cur = await db.execute("SELECT 1 FROM promo_codes WHERE code = ?", (code,))
        if await cur.fetchone():
            return False
        await db.execute(
            "INSERT INTO promo_codes (code, discount, max_uses) VALUES (?, ?, ?)",
            (code, discount, max_uses),
        )
        await db.commit()
        return True


async def get_promo(code: str) -> aiosqlite.Row | None:
    code = normalize_promo(code)
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM promo_codes WHERE code = ?", (code,))
        return await cur.fetchone()


async def get_promo_by_id(promo_id: int) -> aiosqlite.Row | None:
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM promo_codes WHERE id = ?", (promo_id,))
        return await cur.fetchone()


async def get_promos() -> list[aiosqlite.Row]:
    """Все промокоды: сначала новые."""
    async with get_db() as db:
        cur = await db.execute("SELECT * FROM promo_codes ORDER BY id DESC")
        return list(await cur.fetchall())


async def delete_promo(promo_id: int) -> None:
    async with get_db() as db:
        await db.execute("DELETE FROM promo_codes WHERE id = ?", (promo_id,))
        await db.commit()


def promo_is_active(promo: aiosqlite.Row | None) -> bool:
    """Промокод действует, пока исчерпаны не все его применения."""
    return promo is not None and int(promo["used_count"]) < int(promo["max_uses"])


async def set_cart_promo(user_id: int, code: str) -> None:
    """Запоминает промокод, выбранный пользователем в корзине."""
    code = normalize_promo(code)
    async with get_db() as db:
        await db.execute(
            "INSERT INTO cart_promo (user_id, code) VALUES (?, ?) "
            "ON CONFLICT(user_id) DO UPDATE SET code = excluded.code",
            (user_id, code),
        )
        await db.commit()


async def get_cart_promo(user_id: int) -> aiosqlite.Row | None:
    """Промокод из корзины пользователя (или None, если его нет/он удалён)."""
    async with get_db() as db:
        cur = await db.execute(
            "SELECT p.* FROM cart_promo cp "
            "JOIN promo_codes p ON p.code = cp.code WHERE cp.user_id = ?",
            (user_id,),
        )
        row = await cur.fetchone()
        if row is None:
            # Промокод удалили — убираем «повисшую» запись
            await db.execute("DELETE FROM cart_promo WHERE user_id = ?", (user_id,))
            await db.commit()
        return row


async def clear_cart_promo(user_id: int) -> None:
    async with get_db() as db:
        await db.execute("DELETE FROM cart_promo WHERE user_id = ?", (user_id,))
        await db.commit()


# ---------------------------------------------------------------- Заказы
async def create_order(
    user_id: int,
    username: str | None,
    full_name: str,
    contact: str,
    address: str,
    promo_code: str | None = None,
) -> dict[str, Any] | None:
    """
    Атомарно: читает корзину -> учитывает промокод (если действует) -> создаёт заказ
    с позициями -> увеличивает счётчик использований промокода -> очищает корзину.
    Возвращает dict(id, items, subtotal, discount, discount_amount, total, promo_code)
    либо None, если корзина пуста.
    """
    async with get_db() as db:
        cur = await db.execute(CART_QUERY, (user_id,))
        items = [dict(r) for r in await cur.fetchall()]
        if not items:
            return None
        subtotal = sum(i["price"] * i["quantity"] for i in items)

        applied_code: str | None = None
        discount = 0
        discount_amount = 0
        if promo_code:
            promo_code = normalize_promo(promo_code)
            cur = await db.execute("SELECT * FROM promo_codes WHERE code = ?", (promo_code,))
            promo = await cur.fetchone()
            if promo is not None and int(promo["used_count"]) < int(promo["max_uses"]):
                # Условный UPDATE защищает от гонки: промокод нельзя применить сверх лимита
                cur = await db.execute(
                    "UPDATE promo_codes SET used_count = used_count + 1 "
                    "WHERE id = ? AND used_count < max_uses",
                    (promo["id"],),
                )
                if cur.rowcount == 1:
                    applied_code = promo["code"]
                    discount = int(promo["discount"])
                    discount_amount = subtotal * discount // 100
        total = subtotal - discount_amount

        cur = await db.execute(
            "INSERT INTO orders "
            "(user_id, username, full_name, contact, address, total, promo_code, discount) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (user_id, username, full_name, contact, address, total, applied_code, discount),
        )
        order_id = int(cur.lastrowid)  # type: ignore[arg-type]
        await db.executemany(
            "INSERT INTO order_items (order_id, product_name, volume, price, quantity) "
            "VALUES (?, ?, ?, ?, ?)",
            [(order_id, i["name"], i["volume"], i["price"], i["quantity"]) for i in items],
        )
        await db.execute("DELETE FROM cart WHERE user_id = ?", (user_id,))
        await db.execute("DELETE FROM cart_promo WHERE user_id = ?", (user_id,))
        await db.commit()
        return {
            "id": order_id,
            "items": items,
            "subtotal": subtotal,
            "discount": discount,
            "discount_amount": discount_amount,
            "total": total,
            "promo_code": applied_code,
        }
