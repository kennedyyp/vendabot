import logging
import asyncio
import secrets
import os
from io import BytesIO
from services.wallet_pix import PixWallet
from aiogram.types import BufferedInputFile
from services.wallet import Wallet, format_brl
from keyboards.menus import keyboard

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from keyboards.menus import back_button, main_menu
from services.states import SupportRequest
from services.ui import edit
from services.content import HOW_TO_TEXT, PAYMENT_TEXT, TERMS_TEXT, home_text

logger = logging.getLogger(__name__)


def create_router(database, settings):
    router = Router(name="common")
    wallet = Wallet(database)

    def pix_enabled():
        return (not settings.demo_mode and os.getenv("PIX_ENABLED", "false").lower() == "true"
                and os.getenv("PIX_ELIGIBLE_ONLY", "false").lower() == "true")

    def pix_store():
        return PixWallet(database)

    async def balance(user_id):
        return await asyncio.to_thread(wallet.balance, user_id, "demo" if settings.demo_mode else "brl")

    async def home(user):
        return home_text(user, settings, await balance(user.id))

    @router.message(CommandStart())
    @router.message(Command("menu", "cancel"))
    async def start(message: Message, state: FSMContext):
        await state.clear()
        await message.answer(await home(message.from_user),parse_mode="HTML",
                             reply_markup=main_menu(message.from_user.id in settings.admin_ids,
                                 settings.webapp_url if settings.webapp_enabled else ""))

    @router.message(Command("id"))
    async def show_id(message: Message):
        await message.answer(f"Seu ID do Telegram: {message.from_user.id}")

    @router.callback_query(F.data == "main")
    async def menu(callback: CallbackQuery, state: FSMContext):
        await state.clear()
        await edit(callback, await home(callback.from_user),
                   main_menu(callback.from_user.id in settings.admin_ids,
                       settings.webapp_url if settings.webapp_enabled else ""),parse_mode="HTML")
        await callback.answer()

    @router.callback_query(F.data.in_({"rules","how","payments_info","profile","app"}))
    async def info_page(callback: CallbackQuery, state: FSMContext):
        await state.clear()
        if callback.data == "profile":
            user = await database.run("get_user",callback.from_user.id)
            summary = await database.run("customer_summary",callback.from_user.id)
            text = (f"Meu perfil\n\nNome: {user['first_name']}\nID: {user['telegram_id']}\n"
                    f"Conta: {'@'+user['username'] if user['username'] else 'sem username público'}\n"
                    f"Acesso: {'revendedor' if user['is_reseller'] else 'cliente'}\n\n"
                    f"Pedidos: {summary['orders']}\nPagos: {summary['paid']}\nEm aberto: {summary['open']}\n"
                    "O histórico inclui pedidos DEMO, identificados individualmente.")
        elif callback.data == "payments_info":
            amount = await balance(callback.from_user.id)
            text = f"💰 Pagamentos\n\nSaldo {'simulado' if settings.demo_mode else 'em reais'}: {format_brl(amount)}\n\n"
            rows = [[("📜 Histórico de saldo", "wallet:history")]]
            if settings.demo_mode:
                text += "DEMO — sem cobrança real. Selecione Adicionar saldo para testar a carteira."
                rows.insert(0, [("➕ Adicionar saldo", "wallet:add")])
            else:
                text += "Saldo em reais exclusivo para compras elegíveis a Pix. Não utilizável em produtos digitais."
                if pix_enabled():
                    rows.insert(0, [("➕ Adicionar saldo", "wallet:add")])
                    rows.insert(1, [("Recargas Pix", "wallet:pixlist")])
            rows.append([("Voltar", "main")])
            await edit(callback, text, keyboard(*rows))
            await callback.answer()
            return
        elif callback.data == "app":
            text = ("App da Loja\n\nO app ainda não está conectado a uma URL HTTPS. "
                    "O administrador precisa configurar WEBAPP_URL e reiniciar o bot. "
                    "Enquanto isso, o catálogo e as compras continuam disponíveis pelos botões desta conversa.")
        else:
            text = {"rules":TERMS_TEXT,"how":HOW_TO_TEXT,"payments_info":PAYMENT_TEXT}[callback.data]
        await edit(callback,text,back_button())
        await callback.answer()

    @router.callback_query(F.data == "wallet:add")
    async def wallet_add(callback: CallbackQuery):
        if not settings.demo_mode and not pix_enabled():
            await callback.answer("Recarga indisponível.", show_alert=True)
            return
        nonce = secrets.token_hex(8)
        action = "credit" if settings.demo_mode else "pixnew"
        await edit(callback, "Adicionar saldo DEMO — nenhum dinheiro será cobrado." if settings.demo_mode else "Adicionar saldo via Pix real (somente compras elegíveis).", keyboard(
            *[[(format_brl(n), f"wallet:{action}:{n}:{nonce}")] for n in (500,1000,2500,5000)],
            [("Voltar", "payments_info")]))
        await callback.answer()

    @router.callback_query(F.data.startswith("wallet:credit:"))
    async def wallet_credit(callback: CallbackQuery):
        if not settings.demo_mode:
            await callback.answer("Recarga indisponível.", show_alert=True)
            return
        _, _, raw, nonce = callback.data.split(":")
        cents = int(raw)
        if len(nonce) != 16 or any(ch not in "0123456789abcdef" for ch in nonce):
            raise ValueError("Referência inválida")
        amount = await asyncio.to_thread(wallet.demo_credit, callback.from_user.id, cents, f"{callback.from_user.id}:{nonce}")
        await edit(callback, f"Recarga simulada processada.\nSaldo DEMO: {format_brl(amount)}", back_button("payments_info"))
        await callback.answer()

    @router.callback_query(F.data.startswith("wallet:pixnew:"))
    async def pix_new(callback: CallbackQuery):
        if not pix_enabled():
            await callback.answer("Pix indisponível.", show_alert=True)
            return
        await callback.answer()
        from services.syncpay import SyncPay
        import qrcode
        _, _, raw, nonce = callback.data.split(":")
        if len(nonce)!=16 or any(ch not in "0123456789abcdef" for ch in nonce):
            return
        store = await asyncio.to_thread(pix_store)
        row, new = await asyncio.to_thread(store.reserve, callback.from_user.id, int(raw), nonce)
        if new:
            try:
                result = await SyncPay().create_pix(row['cents'], f"VendaBot recarga #{row['id']} {nonce}")
                await asyncio.to_thread(store.attach, row['id'], result)
            except Exception:
                await callback.message.answer(f"Recarga #{row['id']} em análise. Não repita a cobrança; use /paysupport.")
                return
        row = await asyncio.to_thread(store.get, callback.from_user.id, row['id'])
        if row['status'] != 'pending':
            await callback.message.answer(f"Recarga #{row['id']}: {row['status']}. Consulte Pagamentos.")
            return
        image=BytesIO()
        qrcode.make(row['pix_code']).save(image, format='PNG')
        await callback.message.answer_photo(BufferedInputFile(image.getvalue(), filename='pix.png'), caption=f"Recarga #{row['id']} · {format_brl(row['cents'])}")
        await callback.message.answer("Pix Copia e Cola:\n"+row['pix_code'], reply_markup=keyboard([("Verificar pagamento",f"wallet:pixcheck:{row['id']}")],[('Voltar','payments_info')]))

    @router.callback_query(F.data == "wallet:pixlist")
    async def pix_list(callback: CallbackQuery):
        if settings.demo_mode or not pix_enabled():
            await callback.answer("Pix indisponível.",show_alert=True); return
        store=await asyncio.to_thread(pix_store)
        rows=await asyncio.to_thread(store.list,callback.from_user.id)
        await edit(callback,"Recargas Pix",keyboard(*[[(f"#{r['id']} · {format_brl(r['cents'])} · {r['status']}",f"wallet:pixcheck:{r['id']}")] for r in rows],[('Voltar','payments_info')]))
        await callback.answer()

    @router.callback_query(F.data.startswith("wallet:pixcheck:"))
    async def pix_check(callback: CallbackQuery):
        if not pix_enabled():
            await callback.answer("Pix indisponível.",show_alert=True); return
        await callback.answer()
        from services.syncpay import SyncPay
        store=await asyncio.to_thread(pix_store)
        oid=int(callback.data.rsplit(':',1)[1]); uid=callback.from_user.id
        row=await asyncio.to_thread(store.get,uid,oid)
        status=row['status']
        if status=='pending':
            response=await SyncPay().get_transaction(row['reference'])
            status=await asyncio.to_thread(store.confirm,uid,oid,response)
        text={'credited':'Pagamento confirmado e saldo creditado.','pending':'Aguardando pagamento.','creating':'Recarga em análise.','review':'Recarga em análise. Use /paysupport.'}.get(status,'Recarga em análise.')
        await callback.message.answer(text+"\nSaldo: "+format_brl(await balance(uid)),reply_markup=keyboard([('Verificar novamente',f'wallet:pixcheck:{oid}')],[('Voltar','payments_info')]))

    @router.callback_query(F.data == "wallet:history")
    async def wallet_history(callback: CallbackQuery):
        rows = await asyncio.to_thread(wallet.history, callback.from_user.id, "demo" if settings.demo_mode else "brl")
        text = "Histórico de saldo\n\n" + ("\n".join(f"{r['created_at']} · {format_brl(r['amount_cents'])}" for r in rows) or "Nenhuma movimentação.")
        await edit(callback, text, back_button("payments_info"))
        await callback.answer()

    def support_text():
        contact = f"\nContato direto: @{settings.support_username}" if settings.support_username else ""
        return ("Suporte ao cliente e a pagamentos\n\n" + settings.support_text + contact +
                "\n\nEnvie nesta conversa o número do pedido e explique o problema (até 1.000 caracteres). "
                "A mensagem será encaminhada aos administradores. Não envie senhas, token ou códigos de produtos. "
                "Use /cancel para voltar.")

    @router.message(Command("support", "paysupport"))
    async def support_command(message: Message, state: FSMContext):
        await state.set_state(SupportRequest.message)
        await message.answer(support_text(), reply_markup=back_button())

    @router.callback_query(F.data == "support")
    async def support_callback(callback: CallbackQuery, state: FSMContext):
        await state.set_state(SupportRequest.message)
        await edit(callback, support_text(), back_button())
        await callback.answer()

    @router.message(Command("terms"))
    async def terms(message: Message):
        await message.answer(TERMS_TEXT)

    @router.message(SupportRequest.message, F.text, ~F.text.startswith("/"))
    async def submit_support(message: Message, state: FSMContext):
        text = message.text.strip()
        if not 3 <= len(text) <= 1000:
            await message.answer("Escreva de 3 a 1.000 caracteres.")
            return
        sent = 0
        for admin in settings.admin_ids:
            try:
                await message.bot.send_message(admin,
                    f"Atendimento VendaBot\nUsuário: {message.from_user.id}\n\n{text}\n\n"
                    f"Para responder: /responder {message.from_user.id} sua resposta")
                sent += 1
            except Exception as exc:
                logger.warning("Notificação de suporte indisponível (%s).", type(exc).__name__)
        if not sent:
            await message.answer("Não foi possível encaminhar agora. Tente novamente mais tarde. " +
                                 (f"Contato: @{settings.support_username}" if settings.support_username else ""))
            return
        await state.clear()
        await message.answer("Mensagem enviada ao suporte. Aguarde a resposta por aqui.", reply_markup=back_button())

    return router
