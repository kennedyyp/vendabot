import asyncio
import logging

from aiogram.exceptions import TelegramAPIError, TelegramBadRequest, TelegramRetryAfter

from services.ui import delivery_text

logger = logging.getLogger(__name__)


async def deliver_pending(bot, database, limit=10):
    for _ in range(limit):
        order = await database.run("claim_delivery")
        if not order:
            break
        try:
            await bot.send_message(order["user_id"], delivery_text(order), protect_content=True)
        except TelegramAPIError as exc:
            delay = max(60, exc.retry_after) if isinstance(exc, TelegramRetryAfter) else 300
            await database.run("retry_delivery_later", order["id"], delay)
            logger.warning("Entrega do pedido %s adiada (%s).", order["id"], type(exc).__name__)
        else:
            await database.run("finish_delivery", order["id"])


async def process_refunds(bot, database):
    for payment in await database.run("pending_refunds"):
        try:
            await bot.refund_star_payment(user_id=payment["user_id"],
                telegram_payment_charge_id=payment["telegram_payment_charge_id"])
        except TelegramBadRequest as exc:
            if "CHARGE_ALREADY_REFUNDED" not in exc.message.upper():
                logger.warning("Reembolso %s permanece pendente (%s).", payment["id"], type(exc).__name__)
                continue
        except TelegramAPIError as exc:
            logger.warning("Reembolso %s adiado (%s).", payment["id"], type(exc).__name__)
            continue
        await database.run("finish_refund", payment["id"])


async def maintenance(bot, database):
    while True:
        try:
            await database.run("expire_orders")
            await process_refunds(bot, database)
            await deliver_pending(bot, database)
        except Exception as exc:
            logger.error("Manutenção adiada (%s).", type(exc).__name__)
        await asyncio.sleep(15)
