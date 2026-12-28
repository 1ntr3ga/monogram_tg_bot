"""Точка входа: python main.py"""
import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import BotCommand

import config
from database import init_db
from handlers import get_routers
from middlewares import SubscriptionMiddleware


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )
    if not config.BOT_TOKEN or "PASTE_YOUR_BOT_TOKEN_HERE" in config.BOT_TOKEN:
        raise SystemExit("Укажите BOT_TOKEN в config.py (или переменной окружения BOT_TOKEN).")

    await init_db()

    # HTML-разметка по умолчанию для всех сообщений бота
    bot = Bot(config.BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
    dp = Dispatcher(storage=MemoryStorage())
    for router in get_routers():
        dp.include_router(router)

    # Обязательная подписка на канал (если REQUIRED_CHANNEL_ID задан)
    if config.REQUIRED_CHANNEL_ID:
        gate = SubscriptionMiddleware()
        dp.message.outer_middleware(gate)
        dp.callback_query.outer_middleware(gate)
        logging.info("Проверка подписки на канал %s включена", config.REQUIRED_CHANNEL_ID)

    await bot.set_my_commands([
        BotCommand(command="start", description="Главное меню"),
        BotCommand(command="cancel", description="Отменить текущее действие"),
    ])

    logging.info("Бот запущен")
    try:
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logging.info("Бот остановлен")
