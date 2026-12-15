import asyncio
import os
from decimal import Decimal
from uuid import UUID
from aiogram import Router,F
from aiogram.filters import Command
from database import StoreError
from keyboards.menus import keyboard
from services.pix_store import PixStore
from services.syncpay import SyncPay

def money(n): return f'R$ {n/100:.2f}'.replace('.',',')
def cents(v):
    n=Decimal(v.replace(',','.'))*100
    if not n.is_finite() or n!=n.to_integral_value() or not 1<=n<=10000000: raise ValueError('Preço inválido')
    return int(n)

def create_router(database,settings):
    r=Router(name='pix_physical'); store=PixStore(database); gateway=SyncPay()
    enabled=lambda: not settings.demo_mode and os.getenv('PIX_ENABLED','false').lower()=='true'
    @r.message(Command('pixadd'))
    async def add(m):
        if m.from_user.id not in settings.admin_ids: return
        try:
            name,p,rp,stock=m.text.split(maxsplit=1)[1].split('|')
            oid=await asyncio.to_thread(store.add,name.strip(),cents(p),cents(rp),int(stock))
        except (ValueError,IndexError,ArithmeticError):
            await m.answer('Uso: /pixadd Nome do produto físico | 10,00 | 8,00 | 5'); return
        await m.answer(f'Produto físico #{oid} cadastrado.')
    async def catalog(m):
        products=await asyncio.to_thread(store.products)
        await m.answer('Catálogo físico — Pix\n'+('Cobranças desativadas.' if not enabled() else 'Escolha o produto.'),reply_markup=keyboard(*[[(f"{p['name']} · {money(p['price_cents'])} · estoque {p['stock']}",f"px:product:{p['id']}")] for p in products], [('Meus pedidos Pix','px:orders')],[('Menu principal','main')]))
    @r.message(Command('pix'))
    async def open_pix(m): await catalog(m)
    @r.callback_query(F.data=='px:home')
    async def home(q): await q.answer(); await catalog(q.message)
    @r.callback_query(F.data=='px:orders')
    async def orders(q):
        rows=await asyncio.to_thread(store.orders,q.from_user.id)
        await q.answer(); await q.message.answer('Pedidos Pix',reply_markup=keyboard(*[[(f"#{o['id']} · {o['status']}",f"px:check:{o['id']}")] for o in rows],[('Voltar','px:home')]))
    @r.callback_query(F.data.startswith('px:product:'))
    async def product(q):
        pid=int(q.data.rsplit(':',1)[1]); p=next((p for p in await asyncio.to_thread(store.products) if p['id']==pid),None)
        if not p: raise StoreError('Produto indisponível.')
        u=await database.run('get_user',q.from_user.id); price=p['reseller_price_cents'] if u['is_reseller'] else p['price_cents']
        await q.answer(); await q.message.answer(f"{p['name']}\n{money(price)}\nProduto físico. Entrega combinada com o suporte.\nConsulte /terms.",reply_markup=keyboard(*([[('Gerar Pix real',f'px:buy:{pid}')]] if enabled() and p['stock'] else []),[('Voltar','px:home')]))
    async def show(q,o):
        if not o['pix_code']:
            await q.message.answer(f"Pedido #{o['id']} em análise. Não repita a cobrança; use /paysupport."); return
        if o['status']=='paid': await q.message.answer(f"Pedido físico #{o['id']} pago. Combine a entrega com /support."); return
        await q.message.answer(f"Pedido #{o['id']} · {money(o['amount_cents'])}\nPix Copia e Cola:\n{o['pix_code']}",reply_markup=keyboard([('Verificar pagamento',f"px:check:{o['id']}")]))
    @r.callback_query(F.data.startswith('px:buy:'))
    async def buy(q):
        if not enabled(): raise StoreError('Cobranças Pix desativadas.')
        await q.answer(); uid=q.from_user.id; pid=int(q.data.rsplit(':',1)[1]); o,new=await asyncio.to_thread(store.reserve,uid,pid)
        if new:
            try:
                result=await gateway.create_pix(o['amount_cents'],f"VendaBot físico #{o['id']} {o['request_id']}")
                ref=str(UUID(result['identifier'])); code=result['pix_code']
                if not isinstance(code,str) or not code.startswith('000201') or len(code)>2000: raise ValueError('Código inválido')
                await asyncio.to_thread(store.attach,o['id'],ref,code)
            except Exception:
                await q.message.answer(f"Pedido #{o['id']} em análise. Não tente gerar outra cobrança; use /paysupport."); return
        await show(q,await asyncio.to_thread(store.order,uid,o['id']))
    @r.callback_query(F.data.startswith('px:check:'))
    async def check(q):
        await q.answer(); uid=q.from_user.id; oid=int(q.data.rsplit(':',1)[1]); o=await asyncio.to_thread(store.order,uid,oid)
        if o['status']=='pending' and o['reference_id']:
            response=await gateway.get_transaction(o['reference_id']); status,new=await asyncio.to_thread(store.confirm,uid,oid,response)
            if new:
                for admin in settings.admin_ids:
                    try: await q.bot.send_message(admin,f'Pedido físico Pix #{oid} pago. Organize a entrega com o cliente {uid}.')
                    except Exception: pass
        await show(q,await asyncio.to_thread(store.order,uid,oid))
    return r
