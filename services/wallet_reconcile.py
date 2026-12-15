"""Reconcile pending eligible Pix wallet top-ups using the provider API."""
import asyncio
import logging
from services.wallet import format_brl
from services.wallet_pix import PixWallet

logger = logging.getLogger(__name__)

async def reconcile_once(bot, store, gateway, cursor=0):
    rows = await asyncio.to_thread(store.pending_after, cursor)
    if not rows:
        return 0
    for row in rows:
        cursor = row['id']
        try:
            response = await gateway.get_transaction(row['reference'])
            result = await asyncio.to_thread(store.confirm, row['user_id'], row['id'], response, report_new=True)
            if result == 'credited_now':
                try:
                    await bot.send_message(row['user_id'], f"Recarga Pix #{row['id']} confirmada. {format_brl(row['cents'])} adicionados ao saldo. Consulte Pagamentos.")
                except Exception as exc:
                    logger.warning('Aviso de recarga indisponível (%s).', type(exc).__name__)
        except Exception as exc:
            logger.warning('Consulta da recarga #%s indisponível (%s).', row['id'], type(exc).__name__)
    return cursor

async def reconcile_pix(bot, database):
    from services.syncpay import SyncPay
    cursor = 0
    gateway = SyncPay()
    while True:
        try:
            store = await asyncio.to_thread(PixWallet, database)
            cursor = await reconcile_once(bot, store, gateway, cursor)
        except Exception as exc:
            logger.warning('Reconciliação Pix indisponível (%s).', type(exc).__name__)
        await asyncio.sleep(30)
