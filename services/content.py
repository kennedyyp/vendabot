"""Textos compartilhados entre o bot e a Mini App."""
from html import escape

TERMS_TEXT = (
    "Condições de compra\n\nProdutos digitais autorizados, com entrega de uma unidade por pedido. "
    "Valores inteiros em Telegram Stars (XTR). O preço é fixado na criação do pedido por 15 minutos. "
    "Após aprovação do checkout, a reserva permanece até confirmação ou resolução pelo suporte. "
    "No modo DEMO, os valores e pagamentos são simulados e o estoque é separado.\n\n"
    "Pagamentos reais só são confirmados pelo Telegram. Para falhas de entrega, dúvidas ou "
    "solicitações de reembolso, use /paysupport. O administrador analisa o caso e pode devolver "
    "Stars pela API oficial.\n\n"
    "Guardamos ID, username, nome do Telegram, pedidos, pagamentos e mensagens de solicitação "
    "de revenda no banco local. O suporte fica nas conversas do Telegram. Contate o suporte "
    "para dúvidas sobre seus dados."
)
HOW_TO_TEXT = (
    "Como comprar\n\n1. Acesse o catálogo e escolha um produto disponível.\n"
    "2. Leia as regras e pague pela fatura oficial em Telegram Stars.\n"
    "3. Aguarde a confirmação e receba sua unidade digital na conversa ou no app.\n\n"
    "No modo DEMO, a compra e o pagamento são simulados e identificados.\n"
    "Acompanhe o status em Meus pedidos. Dúvidas: /paysupport."
)
PAYMENT_TEXT = (
    "Pagamentos com Telegram Stars\n\nCada pedido possui sua própria fatura em Stars (XTR). "
    "O VendaBot não guarda saldo em reais, não recebe PIX e não consulta o saldo da sua carteira de Stars.\n\n"
    "A entrega real só é liberada após a confirmação recebida pelo bot. Comprovantes e mensagens não confirmam pagamento.\n\n"
    "No modo DEMO, não há cobrança real. Para pagamentos ou reembolsos, use /paysupport."
)


def home_text(user, settings, balance_cents=0):
    from services.wallet import format_brl
    name = escape((user.first_name or "cliente")[:100])
    demo = "\n🧪 <b>DEMO — pagamentos simulados, sem cobrança real.</b>\n" if settings.demo_mode else ""
    return (
        f"👋 Olá, <b>{name}!</b>\n"
        f"💰 Saldo {'DEMO' if settings.demo_mode else 'disponível'}: <b>{format_brl(balance_cents)}</b>\n\n"
        "<blockquote>🛒 <b>COMO FUNCIONA</b>　❞\n"
        "1. Acesse o catálogo\n2. Escolha a forma de pagamento disponível\n3. Receba seu produto</blockquote>\n\n"
        "💡 <code>/paysupport</code> → ajuda com pagamentos\n\n"
        "📚 VendaBot · entrega digital automática\n⚠️ Regras obrigatórias\n"
        f"{demo}\n👇 Escolha abaixo:"
    )
