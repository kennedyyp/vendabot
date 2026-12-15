import secrets
from services.category_tree import CategoryTree
from services.physical_wallet import PhysicalWallet, enabled
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, LabeledPrice

from database import StoreError
from services.wallet_purchase import DemoPurchase
from services.wallet import Wallet, format_brl
import asyncio
from keyboards.menus import back_button, keyboard, page_rows
from services.ui import STATUS, delivery_text, edit, number

PAGE_SIZE = 8


def create_router(database, settings):
    router = Router(name="customer")
    demo_store = DemoPurchase(database)
    physical = PhysicalWallet(database)
    tree = CategoryTree(database)

    @router.callback_query(F.data == "catalog")
    @router.callback_query(F.data.startswith("catalog:"))
    async def categories(callback: CallbackQuery):
        page = number(callback.data.split(":")[1]) if ":" in callback.data else 0
        categories = await asyncio.to_thread(tree.children,None,mode=settings.mode,physical=enabled(settings))
        items = categories[page*PAGE_SIZE:(page+1)*PAGE_SIZE]
        rows = [[(f"📁 {c['name']}", f"cat:{c['id']}:0")] for c in items]
        rows += page_rows("catalog",page,len(categories)>(page+1)*PAGE_SIZE)
        rows.append([("Menu principal", "main")])
        previews = "\n".join(f"• {c['name']}: {c['description'][:100]}" for c in items if c["description"])
        await edit(callback,settings.banner + "🛒 CATÁLOGO\n\n" + ("Escolha uma categoria:" if items else "Ainda não há produtos neste modo.") + ("\n\n"+previews if previews else ""),keyboard(*rows))
        await callback.answer()

    @router.callback_query(F.data.startswith("cat:"))
    async def products(callback: CallbackQuery):
        _, raw_id, raw_page = callback.data.split(":")
        category_id,page = number(raw_id),number(raw_page)
        current = await asyncio.to_thread(tree.get,category_id)
        if not current:
            raise StoreError("Categoria não encontrada.")
        children = await asyncio.to_thread(tree.children,category_id,mode=settings.mode,physical=enabled(settings))
        offset = page*PAGE_SIZE
        visible_children = children[offset:offset+PAGE_SIZE]
        remaining = PAGE_SIZE-len(visible_children)
        product_offset = max(0,offset-len(children))
        products = await asyncio.to_thread(tree.product_page,category_id,settings.mode,enabled(settings),product_offset,remaining+1)
        rows = [[(f"📁 {c['name']}",f"cat:{c['id']}:0")] for c in visible_children]
        rows += [[(f"📦 {p['name']} · estoque {p['stock_count']}",f"prod:{p['id']}")] for p in products[:remaining]]
        rows += page_rows(f"cat:{category_id}",page,len(children)>offset+PAGE_SIZE or len(products)>remaining)
        parent = f"cat:{current['parent_id']}:0" if current['parent_id'] else "catalog"
        rows.append([("⬅️ Voltar",parent)])
        if current['parent_id']:
            rows.append([("🛒 Catálogo","catalog")])
        title = f"📁 {current['path']}"
        if current['description']:
            title += "\n\n" + current['description']
        previews = "\n".join(f"• {c['name']}: {c['description'][:100]}" for c in visible_children if c['description'])
        title += "\n\nEscolha uma subcategoria ou produto:" if rows and (visible_children or products[:remaining]) else "\n\nNenhum item disponível nesta página."
        if previews:
            title += "\n\n" + previews
        await edit(callback,settings.banner+title,keyboard(*rows))
        await callback.answer()

    @router.callback_query(F.data.startswith("prod:"))
    async def product(callback: CallbackQuery):
        product_id = number(callback.data.split(":")[1])
        p = await database.run("get_product", product_id)
        if not p or not p["is_active"] or p["mode"] != settings.mode:
            raise StoreError("Produto indisponível neste modo.")
        user = await database.run("get_user", callback.from_user.id)
        physical_info = await asyncio.to_thread(physical.info, product_id)
        if enabled(settings):
            if not physical_info: raise StoreError("Produto indisponível para Pix.")
            cents = physical_info['reseller'] if user['is_reseller'] else physical_info['normal']
            bal = await asyncio.to_thread(Wallet(database).balance, callback.from_user.id, 'brl')
            rows = []
            if physical_info['stock']:
                rows.append([("Pagar com saldo", f"brlbuy:{product_id}:{cents}:{secrets.token_urlsafe(8)}")])
            rows += [[("Adicionar saldo", "payments_info")],[("Voltar",f"cat:{p['category_id']}:0")]]
            await edit(callback, f"{p['name']}\n{p['description']}\n\nPreço: {format_brl(cents)}\nSaldo disponível: {format_brl(bal)}\nEstoque: {physical_info['stock']}\nEntrega física combinada com o suporte. /terms",keyboard(*rows))
            await callback.answer()
            return
        if physical_info: raise StoreError("Produto indisponível neste modo.")
        price = p["reseller_price_stars"] if user["is_reseller"] else p["price_stars"]
        display_price = f"{price} XTR (Stars)"
        if settings.demo_mode:
            cents = await asyncio.to_thread(demo_store.price, product_id, callback.from_user.id)
            display_price = format_brl(cents) + " (DEMO)" if cents is not None else "Preço DEMO não configurado"
        rows = []
        if p["stock_count"] and (not settings.demo_mode or cents is not None):
            rows.append([("Comprar (DEMO)" if settings.demo_mode else "Comprar com Stars", f"buy:{p['id']}")])
        rows += [[("Condições de compra: /terms", "terms")],[("Voltar",f"cat:{p['category_id']}:0")]]
        await edit(callback,settings.banner + f"{p['name']}\nCategoria: {p['category_name']}\n\n{p['description']}\n\n"
                   f"Preço{' de revendedor' if user['is_reseller'] else ''}: {display_price}\n"
                   f"Unidades disponíveis: {p['stock_count']}\n\nAo comprar, você aceita as condições em /terms.",keyboard(*rows))
        await callback.answer()

    @router.callback_query(F.data == "terms")
    async def terms_link(callback: CallbackQuery):
        await callback.answer("Envie /terms para consultar as condições antes de comprar.",show_alert=True)

    async def send_invoice(bot, order):
        if order["status"] != "pending" or order["mode"] != "stars" or settings.demo_mode or enabled(settings):
            raise StoreError("Este pedido não está disponível para uma nova fatura.")
        await bot.send_invoice(chat_id=order["user_id"],title=order["product_name"][:32],
            description=f"Uma unidade digital autorizada. Pedido #{order['id']}. Suporte: /paysupport.",
            payload=order["invoice_payload"],currency="XTR",provider_token="",
            prices=[LabeledPrice(label=order["product_name"][:32],amount=order["total_stars"])],
            start_parameter=f"pedido-{order['id']}",protect_content=True)

    @router.callback_query(F.data.startswith("buy:"))
    async def buy(callback: CallbackQuery, bot: Bot):
        pid = number(callback.data.split(":")[1])
        if enabled(settings) or await asyncio.to_thread(physical.info, pid):
            raise StoreError("Abra o catálogo novamente para pagar com saldo.")
        if settings.demo_mode and await asyncio.to_thread(demo_store.price, pid, callback.from_user.id) is None:
            raise StoreError("Preço DEMO não configurado.")
        order = await database.run("create_order",callback.from_user.id,pid,settings.mode)
        await callback.answer()
        if not settings.demo_mode and order["status"] == "pending":
            try:
                await send_invoice(bot,order)
            except TelegramAPIError:
                # Uma falha de rede não prova que o Telegram deixou de criar a fatura.
                await callback.message.answer("Não foi possível confirmar o envio da fatura. Abra Meus pedidos para retomar ou cancelar.")
        await show_order(callback,order)

    async def show_order(callback, order):
        if order["user_id"] != callback.from_user.id:
            raise StoreError("Pedido não encontrado.")
        rows = []
        cents = await asyncio.to_thread(demo_store.quote, order['id'], callback.from_user.id) if order['mode']=='demo' else None
        total = format_brl(cents) + " (DEMO)" if cents is not None else f"{order['total_stars']} unidades antigas" if order['mode']=='demo' else f"{order['total_stars']} XTR"
        balance_text = ""
        if settings.demo_mode and order['mode']=='demo':
            balance = await asyncio.to_thread(Wallet(database).balance, callback.from_user.id, 'demo')
            balance_text = f"\nSaldo DEMO: {format_brl(balance)}"
        if order["status"] == "pending":
            if order["mode"] == "demo" and settings.demo_mode:
                if cents is not None:
                    rows.append([("Pagar com saldo — DEMO", f"demo:{order['id']}")])
                rows.append([("Adicionar saldo", "payments_info")])
            if order["mode"] == "stars" and not settings.demo_mode:
                rows.append([("Enviar fatura Stars", f"invoice:{order['id']}")])
            rows.append([("Cancelar pedido", f"cancel:{order['id']}")])
        if order["status"] == "paid":
            rows.append([("Consultar minha entrega",f"delivery:{order['id']}")])
        rows.append([("Meus pedidos", "orders:0")])
        detail = "\nA reserva expira em até 15 minutos, antes da aprovação do checkout." if order["status"] == "pending" else ""
        if order["status"] == "checkout":
            detail = "\nReserva mantida para proteger seu pagamento. Não repita a compra. Para pagamento interrompido, use /paysupport."
        await edit(callback,f"{'DEMO — sem cobrança real' if order['mode']=='demo' else 'Telegram Stars'}\n"
                   f"Pedido #{order['id']} · {order['product_name']}\nTotal: {total}{balance_text}\nStatus: {STATUS[order['status']]}{detail}",keyboard(*rows))

    @router.callback_query(F.data.startswith("brlbuy:"))
    async def brl_buy(callback: CallbackQuery, bot: Bot):
        if not enabled(settings): raise StoreError("Compra indisponível.")
        _, pid, cents, nonce = callback.data.split(":")
        uid = callback.from_user.id
        order, created = await asyncio.to_thread(physical.buy, number(pid), uid, nonce, number(cents))
        bal = await asyncio.to_thread(Wallet(database).balance, uid, 'brl')
        await callback.answer("Compra registrada." if created else "Compra já registrada.")
        await edit(callback, f"Pedido Pix #{order['id']} · {order['product_name']}\nPago: {format_brl(order['cents'])}\nSaldo: {format_brl(bal)}\nEntrega: combine com o suporte.",keyboard([("Meus pedidos","orders:0")],[("Suporte","support")]))
        if created:
            for admin in settings.admin_ids:
                try: await bot.send_message(admin,f"Pedido Pix #{order['id']} · {order['product_name']} · cliente {uid}. Consulte /admin.")
                except TelegramAPIError: pass

    @router.callback_query(F.data == "brlorders")
    async def brl_orders(callback: CallbackQuery):
        records = await asyncio.to_thread(physical.orders, callback.from_user.id)
        text = "Meus pedidos Pix\n\n" + ("\n".join(f"#{r['id']} · {r['product_name'][:60]} · {format_brl(r['cents'])} · {'entregue' if r['fulfilled'] else 'aguardando entrega'}" for r in records) or "Nenhum pedido.")
        await edit(callback,text,back_button("orders:0"))
        await callback.answer()

    @router.callback_query(F.data.startswith("orders:"))
    async def orders(callback: CallbackQuery):
        await database.run("expire_orders")
        page = number(callback.data.split(":")[1])
        orders = await database.run("list_orders",callback.from_user.id,PAGE_SIZE+1,page*PAGE_SIZE)
        rows = [[(f"#{o['id']} · {'DEMO · ' if o['mode']=='demo' else ''}{o['product_name']} · {STATUS[o['status']]}",f"order:{o['id']}")] for o in orders[:PAGE_SIZE]]
        rows += page_rows("orders",page,len(orders)>PAGE_SIZE)
        if enabled(settings): rows.insert(0, [("Pedidos Pix", "brlorders")])
        rows.append([("Menu principal", "main")])
        await edit(callback,"Meus pedidos" if orders else "Você ainda não tem pedidos nesta página.",keyboard(*rows))
        await callback.answer()

    @router.callback_query(F.data.startswith("order:"))
    async def order_detail(callback: CallbackQuery):
        await database.run("expire_orders")
        order = await database.run("get_order",number(callback.data.split(":")[1]))
        if not order:
            raise StoreError("Pedido não encontrado.")
        await show_order(callback,order)
        await callback.answer()

    @router.callback_query(F.data.startswith("invoice:"))
    async def invoice(callback: CallbackQuery, bot: Bot):
        await database.run("expire_orders")
        order = await database.run("get_order",number(callback.data.split(":")[1]))
        if not order or order["user_id"] != callback.from_user.id:
            raise StoreError("Pedido não encontrado.")
        await callback.answer()
        await send_invoice(bot,order)

    @router.callback_query(F.data.startswith("demo:"))
    async def demo(callback: CallbackQuery):
        if not settings.demo_mode:
            raise StoreError("Modo demonstração desativado.")
        order = await database.run("get_order",number(callback.data.split(":")[1]))
        if not order or order["user_id"] != callback.from_user.id or order["mode"] != "demo":
            raise StoreError("Pedido de demonstração inválido.")
        result = await asyncio.to_thread(demo_store.pay, order["id"], callback.from_user.id)
        await callback.answer("Simulação registrada." if result else "Simulação já registrada.")
        await show_order(callback,await database.run("get_order",order["id"]))
        # A fila persistente entrega automaticamente; nunca envia itens reais em DEMO.

    @router.callback_query(F.data.startswith("cancel:"))
    async def cancel(callback: CallbackQuery):
        if not await database.run("cancel_order",number(callback.data.split(":")[1]),callback.from_user.id):
            raise StoreError("Só é possível cancelar pedidos seus antes da aprovação do checkout.")
        await edit(callback,"Pedido cancelado. A unidade voltou ao estoque.",back_button("orders:0"))
        await callback.answer()

    @router.callback_query(F.data.startswith("delivery:"))
    async def delivery(callback: CallbackQuery):
        order = await database.run("get_delivery",number(callback.data.split(":")[1]),callback.from_user.id)
        if not order:
            raise StoreError("Entrega não disponível para esta conta. Use /paysupport se precisar.")
        await callback.answer()
        await callback.message.answer(delivery_text(order),protect_content=True)
        await database.run("finish_delivery",order["id"])

    return router
