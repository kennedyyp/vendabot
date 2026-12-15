from aiogram.exceptions import TelegramBadRequest

STATUS = {"pending":"aguardando pagamento", "checkout":"checkout aprovado; aguardando confirmação",
          "paid":"pago", "cancelled":"cancelado", "expired":"expirado", "refunded":"reembolsado"}
PAYMENT_STATUS = {"confirmed":"confirmado", "review":"requer análise", "refund_pending":"reembolso solicitado", "refunded":"reembolsado"}


def number(raw: str) -> int:
    if not raw.isascii() or not raw.isdigit() or not 0 <= int(raw) <= 2**63-1:
        raise ValueError("Identificador inválido.")
    return int(raw)


async def edit(callback, text, reply_markup=None, **kwargs):
    try:
        await callback.message.edit_text(text, reply_markup=reply_markup, **kwargs)
    except TelegramBadRequest as exc:
        if "message is not modified" not in exc.message.lower():
            raise


def delivery_text(order):
    prefix = "DEMONSTRAÇÃO — pagamento SIMULADO, sem cobrança real." if order["mode"] == "demo" else "Pagamento confirmado pelo Telegram Stars."
    return f"{prefix}\nPedido #{order['id']} · {order['product_name']}\n\nEntrega digital:\n{order['content']}"
