from services.category_tree import CategoryTree
from aiogram.fsm.state import State, StatesGroup
from services.physical_wallet import PhysicalWallet, enabled, parse_price
from services.wallet import format_brl
import logging
import asyncio
from decimal import Decimal, InvalidOperation
from services.wallet_purchase import DemoPurchase
import secrets
import time

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from database import StoreError
from keyboards.menus import admin_menu, back_button, keyboard, page_rows
from services.middleware import AccessMiddleware
from services.states import ProductCreate, ProductEdit, StockAdd, UserLookup
from services.ui import PAYMENT_STATUS, STATUS, edit, number

logger = logging.getLogger(__name__)
PAGE_SIZE = 8
EDIT_FIELDS = {"name":"nome", "description":"descrição", "price_stars":"preço normal (Stars)",
               "reseller_price_stars":"preço de revendedor (Stars)", "category_id":"categoria"}


class CategoryManage(StatesGroup):
    name = State()
    description = State()
    edit_description = State()


def create_router(database, settings):
    router = Router(name="admin")
    physical = PhysicalWallet(database)
    tree = CategoryTree(database)
    auth = AccessMiddleware(database,settings,admin_only=True)
    router.message.middleware(auth)
    router.callback_query.middleware(auth)

    async def confirm(callback, state, action, target, text):
        nonce = secrets.token_urlsafe(8)
        await state.clear()
        await state.update_data(confirmation={"action":action,"target":target,"nonce":nonce,"until":time.time()+120})
        await edit(callback,text,keyboard([("Confirmar",f"adm:confirm:{nonce}")],[("Cancelar","adm:home")]))

    async def product_view(callback, pid):
        p = await database.run("get_product",pid)
        if not p:
            raise StoreError("Produto não encontrado.")
        w = await asyncio.to_thread(physical.info,pid)
        if w:
            rows = [[("Editar nome",f"adm:field:{pid}:name")],[("Editar descrição",f"adm:field:{pid}:description")],[("Editar categoria",f"adm:field:{pid}:category_id")],[("Editar preço normal (R$)",f"adm:brlfield:{pid}:normal")],[("Editar preço revendedor (R$)",f"adm:brlfield:{pid}:reseller")],[("Adicionar estoque",f"adm:stock:{pid}")],[("Desativar produto" if p['is_active'] else "Reativar produto",f"adm:active:{pid}:{0 if p['is_active'] else 1}")],[("Produtos","adm:products:0")]]
            await edit(callback,f"#{pid} · {p['name']}\nPreço: {format_brl(w['normal'])} · Revendedor: {format_brl(w['reseller'])}\nEstoque: {w['stock']}\nProduto físico",keyboard(*rows))
            return
        rows = [[(f"Editar {label}",f"adm:field:{pid}:{field}")] for field,label in EDIT_FIELDS.items()]
        rows += [[("Adicionar estoque",f"adm:stock:{pid}")],
                 [("Desativar produto" if p["is_active"] else "Reativar produto",f"adm:active:{pid}:{0 if p['is_active'] else 1}")],
                 [("Produtos","adm:products:0")]]
        await edit(callback,f"#{pid} · {p['name']}\nCategoria: {p['category_name']}\n"
            f"Modo: {'DEMO — conteúdo fictício' if p['mode']=='demo' else 'REAL — Telegram Stars'}\n"
            f"Preço: {p['price_stars']} XTR · Revendedor: {p['reseller_price_stars']} XTR\n"
            f"Estoque disponível: {p['stock_count']}\nStatus: {'ativo' if p['is_active'] else 'inativo'}",keyboard(*rows))

    @router.message(Command("precodemo"))
    async def demo_price(message: Message):
        if message.from_user.id not in settings.admin_ids or not settings.demo_mode:
            raise StoreError("Disponível apenas para administradores em DEMO.")
        parts = (message.text or "").split()
        if len(parts) != 4:
            raise StoreError("Use /precodemo ID 10,00 7,00")
        try:
            values = [Decimal(v.replace(',', '.')) * 100 for v in parts[2:]]
            if any(not v.is_finite() or v != v.to_integral_value() or not 1 <= v <= 10000000 for v in values):
                raise ValueError
            await asyncio.to_thread(DemoPurchase(database).set_price, number(parts[1]), *(int(v) for v in values))
        except (InvalidOperation, ValueError, OverflowError):
            raise StoreError("Preço inválido.") from None
        await message.answer("Preços em reais DEMO cadastrados.")

    @router.message(Command("admin"))
    async def home(message: Message, state: FSMContext):
        await state.clear()
        await message.answer(settings.banner + "Painel administrativo",reply_markup=admin_menu())

    @router.message(Command("responder"))
    async def support_reply(message: Message):
        parts = (message.text or "").split(maxsplit=2)
        if len(parts) != 3:
            raise StoreError("Use /responder ID_NUMERICO mensagem de resposta.")
        uid = number(parts[1])
        if not await database.run("get_user",uid):
            raise StoreError("Usuário não cadastrado.")
        if len(parts[2]) > 3000:
            raise StoreError("A resposta deve ter até 3.000 caracteres.")
        await message.bot.send_message(uid,"Resposta do suporte VendaBot\n\n"+parts[2])
        await message.answer("Resposta enviada.")

    async def category_view(callback, cid, page):
        current = await asyncio.to_thread(tree.get,cid) if cid else None
        if cid and not current:
            raise StoreError("Categoria não encontrada.")
        children = await asyncio.to_thread(tree.children,cid or None)
        rows = [[(f"📁 {r['name']}",f"adm:cats:{r['id']}:0")] for r in children[page*PAGE_SIZE:(page+1)*PAGE_SIZE]]
        rows += page_rows(f"adm:cats:{cid}",page,len(children)>(page+1)*PAGE_SIZE)
        rows.append([("➕ Criar subcategoria" if cid else "➕ Criar categoria",f"adm:catadd:{cid}")])
        if current:
            rows.extend([[ ("✏️ Editar descrição",f"adm:catdesc:{cid}") ],
                         [ ("➕ Cadastrar produto aqui",f"adm:catproduct:{cid}") ],
                         [ ("⬅️ Voltar",f"adm:cats:{current['parent_id'] or 0}:0") ]])
        rows.append([("⚙️ Administração","adm:home")])
        title = "📁 Gerenciar categorias" if not current else f"📁 {current['path']}\n\n{current['description'] or 'Sem descrição.'}"
        await edit(callback,title+"\n\nSelecione uma opção abaixo.",keyboard(*rows))

    @router.callback_query(F.data.startswith("adm:"))
    async def actions(callback: CallbackQuery, state: FSMContext):
        parts = callback.data.split(":")
        action = parts[1]
        if action == "home":
            await state.clear()
            await edit(callback,settings.banner + "Painel administrativo",admin_menu())
        elif action == "cats":
            await state.clear()
            await category_view(callback,number(parts[2]),number(parts[3]))
        elif action == "catadd":
            cid = number(parts[2])
            current = await asyncio.to_thread(tree.get,cid) if cid else None
            if cid and not current:
                raise StoreError("Categoria não encontrada.")
            await state.clear()
            await state.set_state(CategoryManage.name)
            await state.update_data(parent_id=cid or None)
            await edit(callback,(f"Nova subcategoria de {current['path']}" if current else "Nova categoria")+"\n\nInforme o nome:",back_button(f"adm:cats:{cid}:0"))
        elif action == "catdesc":
            cid = number(parts[2])
            if not await asyncio.to_thread(tree.get,cid):
                raise StoreError("Categoria não encontrada.")
            await state.clear()
            await state.set_state(CategoryManage.edit_description)
            await state.update_data(category_id=cid)
            await edit(callback,"Informe a nova descrição (até 500 caracteres). Envie - para remover.",back_button(f"adm:cats:{cid}:0"))
        elif action == "catproduct":
            cid = number(parts[2])
            current = await asyncio.to_thread(tree.get,cid)
            if not current:
                raise StoreError("Categoria não encontrada.")
            await state.clear()
            await state.update_data(category=current['path'])
            await state.set_state(ProductCreate.name)
            await edit(callback,f"Categoria: {current['path']}\n\n" + ("Cadastre somente produtos físicos neste modo Pix." if enabled(settings) else "Cadastre apenas produtos digitais autorizados. No modo DEMO, use conteúdo fictício.") + "\n\nNome do produto (1 a 100 caracteres):",back_button(f"adm:cats:{cid}:0"))
        elif action == "new":
            await state.clear()
            await state.set_state(ProductCreate.category)
            await edit(callback,settings.banner + ("Cadastre somente produtos físicos neste modo Pix." if enabled(settings) else "Cadastre apenas produtos digitais autorizados. No modo DEMO, use conteúdo fictício.") + "\n\nNome da categoria ou caminho completo (até 80 caracteres). Ex.: Acessórios > Cabos USB > Tipo C:",back_button("adm:home"))
        elif action in {"products","users","resellers","orders","payments"}:
            await state.clear()
            page = number(parts[2])
            offset = page*PAGE_SIZE
            if action == "products":
                items = await database.run("list_products",None,False,None,offset,PAGE_SIZE+1)
                rows = [[(f"#{p['id']} · {p['name']} · {p['mode'].upper()}",f"adm:product:{p['id']}")] for p in items[:PAGE_SIZE]]
                title = "Produtos — selecione para editar, desativar ou adicionar estoque"
            elif action == "users":
                items = await database.run("list_users",PAGE_SIZE+1,offset)
                rows = [[(f"{u['telegram_id']} · {u['first_name']} {'(revendedor)' if u['is_reseller'] else ''}",f"adm:user:{u['telegram_id']}")] for u in items[:PAGE_SIZE]]
                rows.append([("Buscar por ID","adm:lookup")])
                title = "Usuários"
            elif action == "resellers":
                items = await database.run("list_reseller_requests","pending",offset,PAGE_SIZE+1)
                rows = [[(f"#{r['id']} · {r['first_name']} · {r['user_id']}",f"adm:request:{r['id']}")] for r in items[:PAGE_SIZE]]
                title = "Solicitações pendentes"
            elif action == "orders":
                items = await database.run("list_orders",None,PAGE_SIZE+1,offset)
                rows = [[(f"#{o['id']} · {o['product_name']} · {STATUS[o['status']]}",f"adm:order:{o['id']}")] for o in items[:PAGE_SIZE]]
                rows.append([("Buscar pedido por ID","adm:orderlookup")])
                if enabled(settings): rows.insert(0, [("Pedidos Pix", "adm:brlorders")])
                title = "Pedidos"
            else:
                items = await database.run("list_payments",PAGE_SIZE+1,offset)
                rows = [[(f"#{p['id']} · {p['mode'].upper()} · {PAYMENT_STATUS[p['status']]}",f"adm:payment:{p['id']}")] for p in items[:PAGE_SIZE]]
                rows.append([("Buscar pagamento por ID","adm:paymentlookup")])
                title = "Pagamentos — os que requerem análise não liberam produtos"
            rows += page_rows(f"adm:{action}",page,len(items)>PAGE_SIZE)
            rows.append([("Administração","adm:home")])
            await edit(callback,title + ("\nNenhum registro nesta página." if not items else ""),keyboard(*rows))
        elif action == "product":
            await product_view(callback,number(parts[2]))
        elif action == "brlorders":
            records = await asyncio.to_thread(physical.orders)
            rows = [[(f"#{r['id']} · {r['product_name'][:45]} · {format_brl(r['cents'])} · {r['user_id']}",f"adm:brlfulfill:{r['id']}")] for r in records if not r['fulfilled']]
            await edit(callback,"Pedidos Pix aguardando entrega. Selecione somente após entregar fisicamente.",keyboard(*rows,[("Voltar","adm:orders:0")]))
        elif action == "brlfulfill":
            await confirm(callback,state,"brlfulfill",number(parts[2]),"Confirma que o pedido físico foi entregue?")
        elif action == "brlfield":
            pid, field = number(parts[2]),parts[3]
            if field not in ('normal','reseller') or not await asyncio.to_thread(physical.info,pid): raise StoreError("Campo inválido.")
            await state.clear()
            await state.set_state(ProductEdit.value)
            await state.update_data(product_id=pid,field=field,brl=True)
            await edit(callback,"Informe o preço em reais (ex.: 10,00).",back_button("adm:home"))
        elif action == "field":
            pid,field = number(parts[2]),parts[3]
            if field not in EDIT_FIELDS or not await database.run("get_product",pid):
                raise StoreError("Produto ou campo inválido.")
            await state.clear()
            await state.set_state(ProductEdit.value)
            await state.update_data(product_id=pid,field=field)
            await edit(callback,f"Informe o novo valor de {EDIT_FIELDS[field]}. Use /cancel para sair.",back_button("adm:home"))
        elif action == "stock":
            pid = number(parts[2])
            p = await database.run("get_product",pid)
            if not p:
                raise StoreError("Produto não encontrado.")
            await state.clear()
            await state.set_state(StockAdd.items)
            w = await asyncio.to_thread(physical.info,pid)
            await state.update_data(product_id=pid,physical=bool(w))
            if w:
                await edit(callback,"Informe a quantidade TOTAL disponível de unidades físicas.",back_button("adm:home"))
                await callback.answer()
                return
            await edit(callback,f"Estoque {'DEMO — envie apenas dados fictícios' if p['mode']=='demo' else 'REAL — envie apenas conteúdo autorizado'}.\n"
                "Envie uma unidade por linha, até 100 unidades, 3.000 caracteres por unidade. "
                "Conteúdos repetidos são rejeitados integralmente. Use /cancel para sair.",back_button("adm:home"))
        elif action == "active":
            pid,active = number(parts[2]),number(parts[3])
            if active not in {0,1}:
                raise StoreError("Status inválido.")
            await confirm(callback,state,"activate" if active else "deactivate",pid,
                          f"Confirma {'reativar' if active else 'desativar'} o produto #{pid}? "
                          "Reservas com checkout aprovado serão preservadas.")
        elif action in {"lookup","orderlookup","paymentlookup"}:
            await state.clear()
            await state.set_state(UserLookup.telegram_id)
            await state.update_data(lookup=action)
            await edit(callback,"Digite o ID numérico do registro:",back_button("adm:home"))
        elif action == "user":
            await user_view(callback,number(parts[2]))
        elif action == "reseller":
            uid,reseller_enabled = number(parts[2]),number(parts[3])
            if reseller_enabled not in {0,1}:
                raise StoreError("Opção inválida.")
            await confirm(callback,state,"grant" if reseller_enabled else "revoke",uid,
                          f"Confirma {'conceder' if reseller_enabled else 'remover'} acesso de revendedor ao usuário {uid}?")
        elif action == "request":
            r = await database.run("get_reseller_request",number(parts[2]))
            if not r or r["status"] != "pending":
                raise StoreError("Solicitação já analisada ou inexistente.")
            await edit(callback,f"Solicitação #{r['id']}\nID: {r['user_id']} · {r['first_name']}\n\n{r['message']}",
                keyboard([("Aprovar",f"adm:review:{r['id']}:1"),("Recusar",f"adm:review:{r['id']}:0")],[("Voltar","adm:resellers:0")]))
        elif action == "review":
            rid,approve = number(parts[2]),number(parts[3])
            if approve not in {0,1}:
                raise StoreError("Opção inválida.")
            await confirm(callback,state,"approve" if approve else "reject",rid,
                          f"Confirma {'aprovar' if approve else 'recusar'} a solicitação #{rid}?")
        elif action == "order":
            await order_view(callback,number(parts[2]))
        elif action == "payment":
            await payment_view(callback,number(parts[2]))
        elif action == "refund":
            pid = number(parts[2])
            p = await database.run("get_payment",pid)
            if not p or p["mode"] != "stars" or p["status"] == "refunded":
                raise StoreError("Pagamento indisponível para reembolso.")
            await confirm(callback,state,"refund",pid,
                f"Confirma solicitar reembolso de {p['total_amount']} XTR do pagamento #{pid} para {p['user_id']}? "
                "A devolução será feita pela API oficial. A unidade digital não será reutilizada.")
        elif action == "confirm":
            data = (await state.get_data()).get("confirmation",{})
            if data.get("nonce") != parts[2] or data.get("until",0) < time.time():
                raise StoreError("Confirmação expirada ou já utilizada. Inicie a operação novamente.")
            await state.clear()
            operation,target = data["action"],data["target"]
            if operation in {"activate","deactivate"}:
                await database.run("update_product",target,"is_active",int(operation=="activate"))
            elif operation in {"grant","revoke"}:
                await database.run("set_reseller",target,operation=="grant")
            elif operation in {"approve","reject"}:
                uid = await database.run("review_reseller_request",target,operation=="approve",callback.from_user.id)
                try:
                    await callback.bot.send_message(uid,"Sua solicitação de revenda foi " +
                        ("aprovada. Os preços especiais já estão no catálogo." if operation=="approve" else "recusada. Dúvidas: /support."))
                except Exception as exc:
                    logger.warning("Aviso de decisão indisponível (%s).",type(exc).__name__)
            elif operation == "brlfulfill":
                await asyncio.to_thread(physical.fulfill,target)
            elif operation == "refund":
                await database.run("request_refund",target)
            else:
                raise StoreError("Operação inválida.")
            logger.info("Administrador %s executou %s no registro %s.",callback.from_user.id,operation,target)
            await edit(callback,"Reembolso solicitado. Acompanhe o status em Pagamentos." if operation=="refund" else "Operação concluída.",admin_menu())
        elif action == "revenue":
            s = await database.run("revenue_summary")
            await edit(callback,f"Faturamento registrado\n\nConfirmado e não reembolsado: {s['stars']} XTR\n"
                f"Reembolsado: {s['refunded']} XTR\nPagamentos que requerem análise: {s['review'] or 0}\n"
                f"Total de registros (inclui DEMO): {s['payments']}\n\nDEMO: {s['demo']} Stars simulados — não é faturamento.\n"
                "Não representa saldo disponível para saque. Reembolsos pendentes ficam fora do total confirmado.",back_button("adm:home"))
        else:
            raise StoreError("Ação inválida. Abra /admin novamente.")
        await callback.answer()

    async def user_view(target, uid):
        u = await database.run("get_user",uid)
        if not u:
            raise StoreError("Usuário não encontrado. Ele deve iniciar o bot primeiro.")
        text = f"Usuário {uid}\nNome: {u['first_name']}\nUsername: {('@'+u['username']) if u['username'] else 'não informado'}\nRevendedor: {'sim' if u['is_reseller'] else 'não'}"
        markup = keyboard([("Remover revenda" if u["is_reseller"] else "Conceder revenda",f"adm:reseller:{uid}:{0 if u['is_reseller'] else 1}")],[("Usuários","adm:users:0")])
        if isinstance(target,CallbackQuery):
            await edit(target,text,markup)
        else:
            await target.answer(text,reply_markup=markup)

    async def order_view(target, oid):
        o = await database.run("get_order",oid)
        if not o:
            raise StoreError("Pedido não encontrado.")
        text = (f"Pedido #{oid}\nUsuário: {o['user_id']}\nProduto: {o['product_name']}\nModo: {o['mode'].upper()}\n"
                f"Valor: {o['total_stars']}\nStatus: {STATUS[o['status']]}\n"
                f"Entrega automática: {'enviada' if o['delivered_at'] else 'não registrada'}\nCriado em: {o['created_at']} UTC\n\n"
                "Checkout aprovado sem confirmação mantém a reserva. Não libere estoque manualmente. "
                "Consulte os pagamentos e o suporte para conciliação.")
        if isinstance(target,CallbackQuery):
            await edit(target,text,back_button("adm:orders:0"))
        else:
            await target.answer(text,reply_markup=back_button("adm:orders:0"))

    async def payment_view(target, pid):
        p = await database.run("get_payment",pid)
        if not p:
            raise StoreError("Pagamento não encontrado.")
        text = (f"Pagamento #{pid}\nPedido: {p['order_id'] or 'não localizado'}\nUsuário pagador: {p['user_id']}\n"
                f"Modo: {p['mode'].upper()}\nValor: {p['total_amount']} {p['currency']}\nStatus: {PAYMENT_STATUS[p['status']]}\n"
                f"Transação Telegram: {p['telegram_payment_charge_id']}\nCriado: {p['created_at']} UTC")
        rows = []
        if p["mode"] == "stars" and p["currency"] == "XTR" and p["status"] in {"confirmed","review","refund_pending"}:
            rows.append([("Solicitar reembolso",f"adm:refund:{pid}")])
        rows.append([("Pagamentos","adm:payments:0")])
        if isinstance(target,CallbackQuery):
            await edit(target,text,keyboard(*rows))
        else:
            await target.answer(text,reply_markup=keyboard(*rows))

    @router.message(CategoryManage.name,F.text,~F.text.startswith("/"))
    async def category_name(message: Message,state: FSMContext):
        label = tree._validate_label(message.text)
        await state.update_data(label=label)
        await state.set_state(CategoryManage.description)
        await message.answer("Descrição da categoria (até 500 caracteres). Envie - para deixar sem descrição:")

    @router.message(CategoryManage.description,F.text,~F.text.startswith("/"))
    async def category_description(message: Message,state: FSMContext):
        data=await state.get_data()
        description = "" if message.text.strip()=="-" else message.text
        row=await asyncio.to_thread(tree.create,data['parent_id'],data['label'],description)
        await state.clear()
        await message.answer(f"Categoria criada: {row['path']}",reply_markup=keyboard(
            [("📁 Abrir categoria",f"adm:cats:{row['id']}:0")],[("⚙️ Administração","adm:home")]))

    @router.message(CategoryManage.edit_description,F.text,~F.text.startswith("/"))
    async def category_description_update(message: Message,state: FSMContext):
        data=await state.get_data()
        description = "" if message.text.strip()=="-" else message.text
        await asyncio.to_thread(tree.describe,data['category_id'],description)
        await state.clear()
        await message.answer("Descrição atualizada.",reply_markup=back_button(f"adm:cats:{data['category_id']}:0"))

    @router.message(ProductCreate.category,F.text,~F.text.startswith("/"))
    async def category(message: Message,state: FSMContext):
        text = message.text.strip()
        if not 1 <= len(text) <= 80:
            raise StoreError("A categoria deve ter até 80 caracteres.")
        path = await asyncio.to_thread(tree.ensure_path,text)
        await state.update_data(category=path)
        await state.set_state(ProductCreate.name)
        await message.answer("Nome do produto (1 a 100 caracteres):")

    @router.message(ProductCreate.name,F.text,~F.text.startswith("/"))
    async def name(message: Message,state: FSMContext):
        text = message.text.strip()
        if not 1 <= len(text) <= 100:
            raise StoreError("Nome deve ter de 1 a 100 caracteres.")
        await state.update_data(name=text)
        await state.set_state(ProductCreate.description)
        await message.answer("Descrição do produto (até 1.000 caracteres):")

    @router.message(ProductCreate.description,F.text,~F.text.startswith("/"))
    async def description(message: Message,state: FSMContext):
        if len(message.text.strip()) > 1000:
            raise StoreError("Descrição deve ter até 1.000 caracteres.")
        await state.update_data(description=message.text.strip())
        await state.set_state(ProductCreate.price)
        await message.answer("Preço normal em reais (ex.: 10,00)." if enabled(settings) else "Preço normal em Stars: inteiro entre 1 e 100.000.")

    @router.message(ProductCreate.price,F.text,~F.text.startswith("/"))
    async def price(message: Message,state: FSMContext):
        price = parse_price(message.text) if enabled(settings) else database._price(message.text)
        await state.update_data(price=price)
        await state.set_state(ProductCreate.reseller_price)
        await message.answer("Preço de revendedor em reais (ex.: 7,00)." if enabled(settings) else "Preço para revendedor: inteiro entre 1 e 100.000 Stars.")

    @router.message(ProductCreate.reseller_price,F.text,~F.text.startswith("/"))
    async def reseller_price(message: Message,state: FSMContext):
        price = parse_price(message.text) if enabled(settings) else database._price(message.text)
        data = await state.get_data()
        pid = await asyncio.to_thread(physical.create,data["category"],data["name"],data["description"],data["price"],price) if enabled(settings) else await database.run("create_product",data["category"],data["name"],data["description"],data["price"],price,settings.mode)
        await state.clear()
        await message.answer(f"Produto #{pid} cadastrado em modo {'PIX' if enabled(settings) else settings.mode.upper()}. Adicione estoque para começar.",reply_markup=admin_menu())

    @router.message(ProductEdit.value,F.text,~F.text.startswith("/"))
    async def update(message: Message,state: FSMContext):
        data = await state.get_data()
        if data.get("brl"):
            await asyncio.to_thread(physical.edit,data["product_id"],data["field"],parse_price(message.text))
        else:
            value = await asyncio.to_thread(tree.ensure_path,message.text) if data["field"]=="category_id" else message.text
            await database.run("update_product",data["product_id"],data["field"],value)
        await state.clear()
        await message.answer("Produto atualizado.",reply_markup=admin_menu())

    @router.message(StockAdd.items,F.text,~F.text.startswith("/"))
    async def stock(message: Message,state: FSMContext):
        data = await state.get_data()
        if data.get("physical"):
            count = number(message.text.strip())
            await asyncio.to_thread(physical.edit,data["product_id"],"stock",count)
            await state.clear()
            await message.answer(f"Estoque atualizado: {count} unidades.",reply_markup=admin_menu())
            return
        count = await database.run("add_stock",data["product_id"],message.text.splitlines())
        await state.clear()
        await message.answer(f"{count} unidade(s) adicionada(s).",reply_markup=admin_menu())

    @router.message(UserLookup.telegram_id,F.text,~F.text.startswith("/"))
    async def lookup(message: Message,state: FSMContext):
        target = number(message.text.strip())
        lookup_type = (await state.get_data()).get("lookup")
        await state.clear()
        if lookup_type == "orderlookup":
            await order_view(message,target)
        elif lookup_type == "paymentlookup":
            await payment_view(message,target)
        else:
            await user_view(message,target)

    return router
