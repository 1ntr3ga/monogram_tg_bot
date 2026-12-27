"""Пакет обработчиков. Порядок подключения роутеров важен (см. main.py)."""
from aiogram import Router

from . import admin, cart, client, common, messaging, order


def get_routers() -> list[Router]:
    # common и client идут первыми: команды и кнопки меню работают из любого состояния FSM
    return [
        common.router,
        client.router,
        cart.router,
        order.router,
        messaging.admin_router,
        messaging.user_router,
        admin.router,
    ]
