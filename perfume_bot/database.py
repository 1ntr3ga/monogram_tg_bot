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
        await db.commit()


# ---------------------------------------------------------------- Заказы
async def create_order(
    user_id: int, username: str | None, full_name: str, contact: str, address: str
) -> dict[str, Any] | None:
    """
    Атомарно: читает корзину -> создаёт заказ с позициями -> очищает корзину.
    Возвращает dict(id, items, total) либо None, если корзина пуста.
    """
    async with get_db() as db:
        cur = await db.execute(CART_QUERY, (user_id,))
        items = [dict(r) for r in await cur.fetchall()]
        if not items:
            return None
        total = sum(i["price"] * i["quantity"] for i in items)

        cur = await db.execute(
            "INSERT INTO orders (user_id, username, full_name, contact, address, total) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (user_id, username, full_name, contact, address, total),
        )
        order_id = int(cur.lastrowid)  # type: ignore[arg-type]
        await db.executemany(
            "INSERT INTO order_items (order_id, product_name, volume, price, quantity) "
            "VALUES (?, ?, ?, ?, ?)",
            [(order_id, i["name"], i["volume"], i["price"], i["quantity"]) for i in items],
        )
        await db.execute("DELETE FROM cart WHERE user_id = ?", (user_id,))
        await db.commit()
        return {"id": order_id, "items": items, "total": total}
