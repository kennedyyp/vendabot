from __future__ import annotations

import asyncio
import contextlib
import logging
import os

from aiogram import Bot, Dispatcher, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.storage.memory import MemoryStorage, SimpleEventIsolation
from aiogram.types import BotCommand, Message, MenuButtonDefault, MenuButtonWebApp, WebAppInfo

from config import load_settings
from database import Database
from handlers.admin import create_router as admin_router
from handlers.common import create_router as common_router
from handlers.customer import create_router as customer_router
from handlers.payments import create_router as payments_router
from handlers.reseller import create_router as reseller_router
from services.delivery import maintenance
from services.wallet_reconcile import reconcile_pix
from services.middleware import AccessMiddleware, ErrorMiddleware
from services.webapp import start_webapp


class RedactToken(logging.Filter):
    def __init__(self, token):
        super().__init__()
        self.token = token

    def filter(self, record):
        record.msg = record.getMessage().replace(self.token,"[TOKEN REMOVIDO]")
        record.args = ()
        return True


def create_dispatcher(database, settings):
    dp = Dispatcher(storage=MemoryStorage(),events_isolation=SimpleEventIsolation())
    dp.update.outer_middleware(ErrorMiddleware())
    access = AccessMiddleware(database,settings)
    for observer in (dp.message,dp.callback_query,dp.pre_checkout_query):
        observer.outer_middleware(access)
    dp.include_routers(payments_router(database,settings),common_router(database,settings),
                       admin_router(database,settings),reseller_router(database,settings),customer_router(database,settings))
    fallback = Router(name="fallback")

    @fallback.message()
    async def unknown(message: Message):
        await message.answer("Use /start para abrir o menu, /cancel para sair de uma operação ou /support para atendimento.")

    @fallback.callback_query()
    async def unknown_callback(callback):
        await callback.answer("Esta opção não está disponível. Abra /start novamente.",show_alert=True)

    dp.include_router(fallback)
    return dp


async def main():
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO,format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    try:
        settings = load_settings()
    except ValueError as exc:
        raise SystemExit(str(exc)) from None
    if not settings.demo_mode and os.getenv("PIX_ELIGIBLE_ONLY", "false").lower() == "true" and settings.webapp_enabled:
        raise SystemExit("Nesta versão Pix, configure WEBAPP_ENABLED=false: a Mini App ainda usa Stars.")
    for handler in logging.getLogger().handlers:
        handler.addFilter(RedactToken(settings.bot_token))
    database = Database(settings.database_path)
    await database.run("initialize")
    bot = Bot(settings.bot_token)
    dp = create_dispatcher(database,settings)
    worker = None
    pix_worker = None
    web_runner = None
    try:
        await bot.delete_webhook(drop_pending_updates=False)
        await bot.set_my_commands([
            BotCommand(command="start",description="Abrir VendaBot"),
            BotCommand(command="id",description="Consultar meu ID numérico"),
            BotCommand(command="support",description="Suporte ao cliente"),
            BotCommand(command="paysupport",description="Suporte sobre pagamentos"),
            BotCommand(command="terms",description="Condições e dados armazenados"),
            BotCommand(command="cancel",description="Sair da operação atual"),
        ])
        if settings.webapp_enabled:
            identity = await bot.me()
            web_runner = await start_webapp(database,settings,bot,identity.username or "")
            logging.getLogger(__name__).info("App da Loja disponível na porta local %s.",settings.webapp_port)
        if settings.webapp_enabled and settings.webapp_url:
            await bot.set_chat_menu_button(menu_button=MenuButtonWebApp(text="App da Loja",web_app=WebAppInfo(url=settings.webapp_url)))
        else:
            await bot.set_chat_menu_button(menu_button=MenuButtonDefault())
        worker = asyncio.create_task(maintenance(bot,database))
        if not settings.demo_mode and os.getenv("PIX_ENABLED", "false").lower() == "true" and os.getenv("PIX_ELIGIBLE_ONLY", "false").lower() == "true":
            pix_worker = asyncio.create_task(reconcile_pix(bot,database))
        logging.getLogger(__name__).info("VendaBot iniciado por long polling. Modo: %s.",settings.mode.upper())
        # Processamento sequencial reduz o risco de avançar o offset antes de gravar pagamentos.
        await dp.start_polling(bot,allowed_updates=dp.resolve_used_update_types(),handle_as_tasks=False,close_bot_session=False)
    finally:
        if pix_worker:
            pix_worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await pix_worker
        if web_runner:
            await web_runner.cleanup()
        if worker:
            worker.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await worker
        await dp.storage.close()
        await bot.session.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except TelegramAPIError as exc:
        raise SystemExit(f"Falha na API do Telegram ({type(exc).__name__}). Verifique token, internet e outra instância do bot.") from None
