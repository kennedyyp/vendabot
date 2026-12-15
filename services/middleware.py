import logging
import sqlite3

from aiogram import BaseMiddleware
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, Message, PreCheckoutQuery

from database import StoreError

logger = logging.getLogger(__name__)


class AccessMiddleware(BaseMiddleware):
    """Executado antes de cada handler, inclusive os passos de FSM administrativos."""
    def __init__(self, database, settings, admin_only=False):
        self.database, self.settings, self.admin_only = database, settings, admin_only

    async def __call__(self, handler, event, data):
        if isinstance(event, Message):
            user, chat = event.from_user, event.chat
        elif isinstance(event, CallbackQuery):
            user, chat = event.from_user, getattr(event.message, "chat", None)
        else:
            user, chat = getattr(event, "from_user", None), None
        if not user or (not isinstance(event, PreCheckoutQuery) and (not chat or chat.type != "private")):
            return
        if self.admin_only and user.id not in self.settings.admin_ids:
            if isinstance(event, CallbackQuery):
                await event.answer("Acesso restrito ao administrador.", show_alert=True)
            elif isinstance(event, Message):
                await event.answer("Acesso restrito ao administrador.")
            return
        # O comprador já foi cadastrado antes de criar o pedido. Evitar uma escrita
        # extra aqui preserva a janela de 10 segundos do pré-checkout.
        is_payment = isinstance(event, Message) and (event.successful_payment or event.refunded_payment)
        if not isinstance(event, PreCheckoutQuery) and not is_payment:
            await self.database.run("upsert_user", user.id, user.username, user.first_name or "")
        return await handler(event, data)


class ErrorMiddleware(BaseMiddleware):
    """Não registra mensagens, tokens, códigos de estoque ou corpos de exceções."""
    async def __call__(self, handler, event, data):
        try:
            return await handler(event, data)
        except Exception as exc:
            log = logger.info if isinstance(exc, (StoreError, ValueError)) else logger.error
            log("Falha ao processar atualização %s (%s).", event.update_id, type(exc).__name__)
            current = event.event
            text = str(exc) if isinstance(exc, StoreError) else "Não foi possível concluir. Tente novamente ou use /paysupport."
            if isinstance(exc, ValueError):
                text = "Opção inválida. Abra novamente o menu com /start."
            if isinstance(exc, sqlite3.Error):
                text = "Banco temporariamente indisponível. Tente novamente. Se pagou, use /paysupport."
            try:
                if isinstance(current, PreCheckoutQuery):
                    await current.answer(ok=False, error_message="Não foi possível validar o pedido. Tente novamente.")
                elif isinstance(current, CallbackQuery):
                    await current.answer(text, show_alert=True)
                elif isinstance(current, Message) and current.chat.type == "private":
                    await current.answer(text)
            except TelegramAPIError:
                pass
