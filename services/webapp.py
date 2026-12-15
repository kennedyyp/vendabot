"""CNX Store Mini App: authenticated read-only view of the existing bot."""
from __future__ import annotations
import argparse
import asyncio
import hashlib
import hmac
import json
import logging
import os
import time
from pathlib import Path
from urllib.parse import parse_qsl, urlsplit
from aiohttp import web

STATIC = Path(__file__).resolve().parents[1] / "webapp"
LOG = logging.getLogger(__name__)

def validate_init_data(raw, token, now=None):
    if not raw or len(raw) > 16384:
        raise ValueError("Sessão inválida")
    pairs = parse_qsl(raw, strict_parsing=True, max_num_fields=40)
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Campos duplicados")
    fields = dict(pairs)
    signature = fields.pop("hash", "")
    check = "\n".join(f"{k}={v}" for k,v in sorted(fields.items()))
    secret = hmac.new(b"WebAppData", token.encode(), hashlib.sha256).digest()
    expected = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(signature, expected):
        raise ValueError("Assinatura inválida")
    age = (time.time() if now is None else now) - int(fields["auth_date"])
    user = json.loads(fields["user"])
    if not isinstance(user, dict) or type(user.get("id")) is not int or not 0 < user["id"] < 2**63 or user.get("is_bot") or not -30 <= age <= 3600:
        raise ValueError("Sessão inválida ou expirada")
    return user

def snapshot(db, uid):
    # All queries use the verified Telegram ID, never an ID from the browser.
    with db._connect() as c:
        c.execute("PRAGMA query_only=ON")
        c.execute("BEGIN")
        u = c.execute("SELECT first_name,is_reseller FROM users WHERE telegram_id=?", (uid,)).fetchone()
        reseller = bool(u and u["is_reseller"])
        balance = c.execute("SELECT COALESCE(SUM(amount_cents),0) FROM wallet_entries WHERE user_id=? AND mode='brl'",(uid,)).fetchone()[0]
        categories = [dict(r) for r in c.execute("""SELECT c.id,COALESCE(t.label,c.name) name,t.parent_id,
            COALESCE(t.description,'') description FROM categories c LEFT JOIN category_tree t ON t.category_id=c.id
            ORDER BY name COLLATE NOCASE""")]
        products = [dict(r) for r in c.execute("""SELECT p.id,p.category_id,p.name,p.description,w.stock,
            CASE WHEN ? THEN w.reseller ELSE w.normal END cents FROM products p
            JOIN wallet_physical_products w ON w.product_id=p.id WHERE p.is_active=1
            ORDER BY p.name COLLATE NOCASE,p.id""",(reseller,))]
        active={p["category_id"] for p in products}
        parents={r["id"]:r["parent_id"] for r in categories}
        for cid in list(active):
            seen={cid}
            while parents.get(cid) is not None and parents[cid] not in seen:
                cid=parents[cid]; seen.add(cid); active.add(cid)
        orders=[dict(r) for r in c.execute("""SELECT id,product_name,cents,fulfilled,created_at
            FROM wallet_physical_orders WHERE user_id=? ORDER BY id DESC LIMIT 50""",(uid,))]
        return {"balance":balance,"reseller":reseller,"categories":[r for r in categories if r["id"] in active],
                "products":products,"orders":orders}

def create_webapp(database,settings,bot,bot_username="",*,preview=False):
    origin = None
    if settings and settings.webapp_url:
        url=urlsplit(settings.webapp_url); origin=f"{url.scheme}://{url.netloc}"

    @web.middleware
    async def guards(request,handler):
        try:
            if request.path.startswith("/api/") and request.headers.get("Origin") not in (None,origin):
                raise web.HTTPForbidden()
            response=await handler(request)
        except web.HTTPException as exc:
            response=web.json_response({"error":"Abra a loja pelo Telegram novamente." if exc.status==401 else "Solicitação indisponível."},status=exc.status)
        except Exception as exc:
            LOG.warning("Mini App: %s",type(exc).__name__)
            response=web.json_response({"error":"Loja temporariamente indisponível."},status=503)
        response.headers.update({
            "Cache-Control":"no-store", "X-Content-Type-Options":"nosniff",
            "Referrer-Policy":"no-referrer",
            "Content-Security-Policy":"default-src 'self'; script-src 'self' https://telegram.org; style-src 'self'; img-src 'self' data:; connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'self' https://*.telegram.org https://telegram.org",
            "Permissions-Policy":"camera=(), microphone=(), geolocation=()"})
        return response

    async def index(request):
        return web.FileResponse(STATIC/"index.html")
    async def asset(request):
        filename=request.match_info["filename"]
        if filename not in {"app.js","style.css"}: raise web.HTTPNotFound()
        return web.FileResponse(STATIC/filename)
    async def data(request):
        if preview:
            return web.json_response({"preview":True,"name":"Visitante","bot_username":"","support_username":"",
                "balance":12500,"reseller":False,
                "categories":[{"id":1,"name":"Acessórios","parent_id":None,"description":"Itens de demonstração"},
                              {"id":2,"name":"Organização","parent_id":1,"description":"Para sua mesa"}],
                "products":[{"id":1,"category_id":2,"name":"Organizador de mesa","description":"Produto fictício para visualizar o catálogo.","stock":8,"cents":2990},
                           {"id":2,"category_id":2,"name":"Suporte de notebook","description":"Exemplo de produto.","stock":5,"cents":6990}],
                "orders":[]})
        auth=request.headers.get("Authorization","")
        try:
            if not auth.startswith("tma "): raise ValueError()
            user=validate_init_data(auth[4:],settings.bot_token)
        except (ValueError,KeyError,TypeError,OverflowError):
            raise web.HTTPUnauthorized() from None
        if settings.demo_mode or os.getenv("PIX_ELIGIBLE_ONLY","false").lower() != "true":
            return web.json_response({"error":"Esta edição da Mini App exige o modo de catálogo físico BRL do bot."},status=503)
        result=await asyncio.to_thread(snapshot,database,user["id"])
        return web.json_response(result | {"preview":False,"name":str(user.get("first_name","Cliente"))[:100],
                    "bot_username":bot_username,"support_username":settings.support_username})

    app=web.Application(middlewares=[guards],client_max_size=4096)
    app.add_routes([web.get("/",index),web.get("/assets/{filename}",asset),web.get("/api/store",data)])
    return app

async def start_webapp(database,settings,bot,bot_username=""):
    runner=web.AppRunner(create_webapp(database,settings,bot,bot_username),access_log=None)
    await runner.setup()
    try:
        await web.TCPSite(runner,settings.webapp_host,settings.webapp_port).start()
    except BaseException:
        await runner.cleanup(); raise
    return runner

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--preview",action="store_true",required=True)
    parser.add_argument("--port",type=int,default=8080)
    args=parser.parse_args()
    web.run_app(create_webapp(None,None,None,preview=True),host="127.0.0.1",port=args.port,access_log=None)
