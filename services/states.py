from aiogram.fsm.state import State, StatesGroup


class ResellerRequest(StatesGroup):
    message = State()


class SupportRequest(StatesGroup):
    message = State()


class ProductCreate(StatesGroup):
    category = State()
    name = State()
    description = State()
    price = State()
    reseller_price = State()


class ProductEdit(StatesGroup):
    value = State()


class StockAdd(StatesGroup):
    items = State()


class UserLookup(StatesGroup):
    telegram_id = State()
