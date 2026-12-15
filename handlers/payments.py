import asyncio
import logging
import sqlite3

from aiogram import Bot, F, Router
from aiogram.types import Message, PreCheckoutQuery

logger = logging.getLogger(__name__)


def create_router(database, settings):
    router = Router(name="payments")

    @router.pre_checkout_query()
    async def checkout(query: PreCheckoutQuery):
        order = await database.run("get_order_by_payload",query.invoice_payload)
        valid = bool(order and not settings.demo_mode and await database.run("validate_checkout",order["id"],
                     query.from_user.id,query.currency,query.total_amount,query.id))
        await query.answer(ok=valid,error_message=None if valid else
            "Pedido inválido, expirado, já em checkout ou indisponível. Confira Meus pedidos ou use /paysupport.")

    @router.message(F.successful_payment)
    async def paid(message: Message, bot: Bot):
        payment = message.successful_payment
        # Não avançar o polling deixando um pagamento confirmado sem registro
        # quando o disco/banco estiver temporariamente indisponível.
        while True:
            try:
                await database.run("upsert_user",message.from_user.id,message.from_user.username,message.from_user.first_name or "")
                order = await database.run("get_order_by_payload",payment.invoice_payload)
                # Aceitar confirmações antigas mesmo após mudar para modo DEMO.
                result = await database.run("complete_payment",order["id"] if order else None,message.from_user.id,
                    payment.currency,payment.total_amount,payment.telegram_payment_charge_id,
                    payment.provider_payment_charge_id,"stars",payment.invoice_payload)
                break
            except sqlite3.OperationalError as exc:
                logger.error("Persistência de pagamento indisponível; tentando novamente (%s).",type(exc).__name__)
                await asyncio.sleep(3)
        if result and result.get("review"):
            await message.answer("O Telegram confirmou uma cobrança, mas os dados exigem análise. "
                                 "Nenhuma unidade foi liberada. Use /paysupport.")
            for admin in settings.admin_ids:
                try:
                    await bot.send_message(admin,f"Pagamento #{result['payment_id']} requer análise. "
                                           "Consulte Pagamentos e reembolsos em /admin.")
                except Exception as exc:
                    logger.warning("Aviso de pagamento indisponível (%s).",type(exc).__name__)
        # Pagamento e alocação foram persistidos juntos. A fila cuida da entrega e das tentativas.

    @router.message(F.refunded_payment)
    async def refunded(message: Message):
        p = message.refunded_payment
        while True:
            try:
                await database.run("record_refunded_event",p.telegram_payment_charge_id,message.from_user.id,
                                   p.invoice_payload,p.total_amount,p.currency)
                break
            except sqlite3.OperationalError as exc:
                logger.error("Registro de reembolso indisponível; tentando novamente (%s).",type(exc).__name__)
                await asyncio.sleep(3)

    return router
