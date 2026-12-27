"""Состояния FSM для всех многошаговых сценариев."""
from aiogram.fsm.state import State, StatesGroup


class OrderStates(StatesGroup):
    """Оформление заказа."""
    address = State()
    contact = State()
    confirm = State()


class AddProduct(StatesGroup):
    """Добавление нового парфюма (админ)."""
    name = State()
    description = State()
    photo = State()
    volume = State()
    price = State()
    more = State()


class EditProduct(StatesGroup):
    """Редактирование объёмов существующего товара (админ)."""
    new_price = State()         # новая цена для существующего объёма
    new_volume = State()        # новый объём для товара
    new_volume_price = State()  # цена для нового объёма


class PromoCreate(StatesGroup):
    """Создание промокода (админ)."""
    code = State()      # код промокода
    discount = State()  # скидка в % на всю корзину
    max_uses = State()  # сколько всего применений


class PromoApply(StatesGroup):
    """Покупатель вводит промокод в корзине."""
    code = State()


class AdminMessage(StatesGroup):
    """Админ пишет покупателю через бота."""
    waiting = State()


class UserReply(StatesGroup):
    """Покупатель отвечает админу через бота."""
    waiting = State()
