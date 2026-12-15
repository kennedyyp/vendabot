"""Mini App da loja: aiohttp já integra as dependências do Aiogram.

A API privada aceita somente initData assinado pelo Telegram. O servidor não
aprova pagamentos reais: apenas cria faturas; successful_payment continua no bot.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sqlite3
import time
from collections import defaultdict, deque
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit

from aiohttp import web
from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import LabeledPrice
from aiogram.utils.web_app import safe_parse_webapp_init_data

from config import BASE_DIR, Settings
from database import Database, StoreError
from services.ui import STATUS
from services.content import TERMS_TEXT

logger = logging.getLogger(__name__)
STATIC_DIR = BASE_DIR / "webapp"
PAGE_SIZE = 8


def validate_init_data(raw: str, token: str, now: float | None = None):
    if not raw or len(raw) > 16384:
        raise ValueError("Abra novamente o app pelo Telegram.")
    pairs = parse_qsl(raw,strict_parsing=True)
    if len({key for key,_ in pairs}) != len(pairs):
        raise ValueError("Dados de autenticação inválidos.")
    data = safe_parse_webapp_init_data(token=token,init_data=raw)
    age = (time.time() if now is None else now) - data.auth_date.timestamp()
    if age < -30 or age > 900 or not data.user or data.user.is_bot or data.user.id <= 0:
        raise ValueError("Sessão expirada. Feche e reabra o app pelo Telegram.")
    return data.user


def public_order(order):
    return {key:order[key] for key in ("id","product_id","product_name","total_stars","mode","status","created_at","delivered_at")} | {
        "status_label":STATUS[order["status"]]}


def positive_id(raw):
    if isinstance(raw,bool) or not isinstance(raw,(str,int)) or not str(raw).isascii() or not str(raw).isdigit():
        raise StoreError("Identificador inválido.")
    value = int(raw)
    if not 1 <= value < 2**63:
        raise StoreError("Identificador inválido.")
    return value


def create_webapp(database: Database, settings: Settings, bot: Bot, bot_username="", *, preview=False):
    # Sem CORS e sem cookies: o navegador não concede autenticação a outra origem.
    allowed_origins = {f"http://127.0.0.1:{settings.webapp_port}",f"http://localhost:{settings.webapp_port}",
                       f"http://[::1]:{settings.webapp_port}"}
    if settings.webapp_url:
        parsed = urlsplit(settings.webapp_url)
        allowed_origins.add(f"{parsed.scheme}://{parsed.netloc}")
    buckets = defaultdict(deque)

    def rate_limit(key,limit):
        now = time.monotonic()
        if len(buckets) > 2048:
            for old_key in list(buckets):
                if not buckets[old_key] or buckets[old_key][-1] < now-60:
                    del buckets[old_key]
            if len(buckets) > 2048:
                raise web.HTTPTooManyRequests()
        bucket = buckets[key]
        while bucket and bucket[0] < now-60:
            bucket.popleft()
        if len(bucket) >= limit:
            raise web.HTTPTooManyRequests()
        bucket.append(now)

    @web.middleware
    async def guard(request,handler):
        try:
            if request.path.startswith("/api/"):
                origin = request.headers.get("Origin")
                if origin and origin not in allowed_origins:
                    raise web.HTTPForbidden()
                rate_limit(("peer",request.remote),300)
                request["user"] = None
                auth = request.headers.get("Authorization","")
                if auth:
                    if preview or not auth.startswith("tma "):
                        raise web.HTTPUnauthorized()
                    try:
                        user = validate_init_data(auth[4:],settings.bot_token)
                    except (ValueError,TypeError,KeyError,OverflowError):
                        raise web.HTTPUnauthorized() from None
                    request["user"] = user
                    rate_limit(("user",user.id),120)
                    if request.method == "POST":
                        rate_limit(("write",user.id),15)
                    await database.run("upsert_user",user.id,user.username,user.first_name)
            response = await handler(request)
        except StoreError as exc:
            response = web.json_response({"error":str(exc)},status=400)
        except web.HTTPException as exc:
            messages = {400:"Requisição inválida.",401:"Abra o app pelo Telegram. Se a sessão expirou, feche e reabra.",
                        403:"Acesso não autorizado.",404:"Registro não encontrado.",405:"Operação não permitida.",
                        413:"Mensagem muito grande.",429:"Muitas solicitações. Aguarde um minuto."}
            response = web.json_response({"error":messages.get(exc.status,"Não foi possível atender.")},status=exc.status)
        except (ValueError,json.JSONDecodeError):
            response = web.json_response({"error":"Dados inválidos."},status=400)
        except (sqlite3.Error,TelegramAPIError) as exc:
            logger.warning("Mini App temporariamente indisponível (%s).",type(exc).__name__)
            response = web.json_response({"error":"Não foi possível concluir agora. Consulte Meus pedidos antes de tentar novamente."},status=503)
        except Exception as exc:
            logger.error("Erro interno na Mini App (%s).",type(exc).__name__)
            response = web.json_response({"error":"Não foi possível concluir a operação."},status=500)
        response.headers.update({
            "Cache-Control":"no-store", "X-Content-Type-Options":"nosniff", "Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'self'; script-src 'self' https://telegram.org; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self' https://web.telegram.org https://*.telegram.org",
            "Permissions-Policy":"camera=(), microphone=(), geolocation=()",
        })
        return response

    app = web.Application(middlewares=[guard],client_max_size=4096)

    def user_id(request):
        if not request.get("user"):
            raise web.HTTPUnauthorized()
        return request["user"].id

    async def body(request):
        if request.content_type != "application/json":
            raise web.HTTPBadRequest()
        data = await request.json()
        if not isinstance(data,dict):
            raise web.HTTPBadRequest()
        return data

    def page(request):
        value = request.query.get("page","0")
        if not value.isascii() or not value.isdigit() or int(value)>100000:
            raise StoreError("Página inválida.")
        return int(value)

    async def owned_order(request):
        uid = user_id(request)
        await database.run("expire_orders")
        order = await database.run("get_order",positive_id(request.match_info["order_id"]))
        if not order or order["user_id"] != uid:
            raise web.HTTPNotFound()
        return order

    async def invoice(order):
        if settings.demo_mode or order["mode"] != "stars" or order["status"] != "pending":
            raise StoreError("Pedido indisponível para uma nova fatura. Consulte o status.")
        return await bot.create_invoice_link(title=order["product_name"][:32],
            description=f"Uma unidade digital autorizada. Pedido #{order['id']}. Suporte: /paysupport.",
            payload=order["invoice_payload"],currency="XTR",provider_token="",
            prices=[LabeledPrice(label=order["product_name"][:32],amount=order["total_stars"])])

    async def index(request):
        return web.FileResponse(STATIC_DIR/"index.html")

    async def asset(request):
        filename = request.match_info["filename"]
        if filename not in {"app.js","style.css"}:
            raise web.HTTPNotFound()
        return web.FileResponse(STATIC_DIR/filename)

    async def store(request):
        return web.json_response({"name":"VendaBot","mode":settings.mode,"preview":preview,
            "authenticated":bool(request.get("user")),"bot_username":bot_username,
            "support_username":settings.support_username,"support_text":settings.support_text,"terms":TERMS_TEXT})

    async def catalog(request):
        uid = user_id(request) if request.get("user") else None
        user = await database.run("get_user",uid) if uid else None
        reseller = bool(user and user["is_reseller"])
        category_id = positive_id(request.query["category"]) if request.query.get("category") else None
        q = request.query.get("q","").strip()
        if len(q)>80:
            raise StoreError("A busca deve ter até 80 caracteres.")
        products = await database.run("list_products",category_id,True,settings.mode,page(request)*PAGE_SIZE,PAGE_SIZE+1,q)
        result = [{key:p[key] for key in ("id","name","description","category_id","category_name","stock_count","mode")} | {
            "price":p["reseller_price_stars"] if reseller else p["price_stars"]} for p in products[:PAGE_SIZE]]
        return web.json_response({"products":result,"categories":await database.run("list_categories",settings.mode),
            "has_next":len(products)>PAGE_SIZE,"reseller":reseller})

    async def me(request):
        uid = user_id(request)
        user = await database.run("get_user",uid)
        return web.json_response({key:user[key] for key in ("telegram_id","username","first_name","is_reseller","created_at")} | {
            "summary":await database.run("customer_summary",uid)})

    async def orders(request):
        uid = user_id(request)
        await database.run("expire_orders")
        orders = await database.run("list_orders",uid,PAGE_SIZE+1,page(request)*PAGE_SIZE)
        return web.json_response({"orders":[public_order(o) for o in orders[:PAGE_SIZE]],"has_next":len(orders)>PAGE_SIZE})

    async def create_order(request):
        uid = user_id(request)
        data = await body(request)
        if data.get("accepted_terms") is not True:
            raise StoreError("Leia e aceite as regras antes de comprar.")
        order = await database.run("create_order",uid,positive_id(data.get("product_id")),settings.mode)
        link = await invoice(order) if order["mode"] == "stars" and order["status"] == "pending" else None
        return web.json_response({"order":public_order(order),"invoice_url":link})

    async def resume_invoice(request):
        order = await owned_order(request)
        await body(request)
        return web.json_response({"invoice_url":await invoice(order)})

    async def simulate(request):
        order = await owned_order(request)
        data = await body(request)
        if not settings.demo_mode or order["mode"] != "demo" or data.get("confirm") is not True:
            raise StoreError("Apenas pedidos DEMO podem ser simulados com confirmação explícita.")
        await database.run("complete_payment",order["id"],user_id(request),"DEMO",order["total_stars"],
                           f"demo:{order['invoice_payload']}",None,"demo")
        return web.json_response({"order":public_order(await database.run("get_order",order["id"]))})

    async def cancel(request):
        order = await owned_order(request)
        await body(request)
        if not await database.run("cancel_order",order["id"],user_id(request)):
            raise StoreError("O pedido só pode ser cancelado antes da aprovação do checkout.")
        return web.json_response({"order":public_order(await database.run("get_order",order["id"]))})

    async def delivery(request):
        order = await owned_order(request)
        result = await database.run("get_delivery",order["id"],user_id(request))
        if not result:
            raise StoreError("Entrega indisponível. Aguarde a confirmação do pagamento ou use /paysupport.")
        return web.json_response({"content":result["content"],"mode":result["mode"]})

    async def reseller(request):
        uid = user_id(request)
        data = await body(request)
        if not isinstance(data.get("message"),str):
            raise StoreError("Escreva uma justificativa de 3 a 500 caracteres.")
        rid = await database.run("add_reseller_request",uid,data["message"])
        # O painel consulta a mesma tabela, mesmo que o aviso ao administrador falhe.
        for admin in settings.admin_ids:
            try:
                await bot.send_message(admin,f"Solicitação de revendedor #{rid} recebida pela Mini App. Consulte /admin.")
            except TelegramAPIError as exc:
                logger.warning("Aviso de revenda indisponível (%s).",type(exc).__name__)
        return web.json_response({"request_id":rid})

    async def support(request):
        uid = user_id(request)
        data = await body(request)
        text = data.get("message","")
        if not isinstance(text,str) or not 3 <= len(text.strip()) <= 1000:
            raise StoreError("Escreva de 3 a 1.000 caracteres.")
        sent = 0
        for admin in settings.admin_ids:
            try:
                await bot.send_message(admin,f"Atendimento VendaBot (Mini App)\nUsuário: {uid}\n\n{text.strip()}\n\nPara responder: /responder {uid} sua resposta")
                sent += 1
            except TelegramAPIError as exc:
                logger.warning("Suporte da Mini App indisponível (%s).",type(exc).__name__)
        if not sent:
            raise StoreError("Não foi possível encaminhar agora. Use /paysupport no bot ou tente novamente.")
        return web.json_response({"sent":True})

    app.add_routes([
        web.get("/",index),web.get("/assets/{filename}",asset),
        web.get("/api/store",store),web.get("/api/catalog",catalog),web.get("/api/me",me),web.get("/api/orders",orders),
        web.post("/api/orders",create_order),web.post("/api/orders/{order_id}/invoice",resume_invoice),
        web.post("/api/orders/{order_id}/simulate",simulate),web.post("/api/orders/{order_id}/cancel",cancel),
        web.get("/api/orders/{order_id}/delivery",delivery),web.post("/api/reseller",reseller),web.post("/api/support",support),
    ])
    return app


async def start_webapp(database,settings,bot,bot_username=""):
    runner = web.AppRunner(create_webapp(database,settings,bot,bot_username),access_log=None)
    try:
        await runner.setup()
        await web.TCPSite(runner,settings.webapp_host,settings.webapp_port).start()
    except BaseException:
        await runner.cleanup()
        raise
    return runner


def preview_main(port):
    """Prévia independente: só produtos fictícios, banco temporário, sem login/cobrança."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="vendabot-preview-") as folder:
        database = Database(Path(folder)/"preview.sqlite3")
        database.initialize()
        examples = [("Licenças","Licença de demonstração","Uma unidade fictícia para conhecer a entrega digital.",25,18,"DEMO-LICENCA-001"),
                    ("Materiais digitais","Guia de demonstração","Exemplo de material autorizado. Conteúdo fictício, sem valor comercial.",40,30,"DEMO-GUIA-001")]
        for category,name,description,price,reseller,stock in examples:
            pid = database.create_product(category,name,description,price,reseller,"demo")
            database.add_stock(pid,[stock])
        settings = Settings("123456:preview_token_not_for_telegram",frozenset({99}),True,"","Abra /support no bot para atendimento.",database.path,
                            webapp_port=port)
        bot = Bot(settings.bot_token)
        app = create_webapp(database,settings,bot,preview=True)
        async def close_bot(app):
            await bot.session.close()
        app.on_cleanup.append(close_bot)
        print(f"Prévia local: http://127.0.0.1:{port} — dados fictícios; compras e login desativados.")
        web.run_app(app,host="127.0.0.1",port=port,access_log=None,print=None)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Prévia local da Mini App do VendaBot")
    parser.add_argument("--preview",action="store_true",required=True)
    parser.add_argument("--port",type=int,default=8080)
    args = parser.parse_args()
    preview_main(args.port)
