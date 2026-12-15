import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramBadRequest, TelegramNetworkError
from aiogram.fsm.storage.base import StorageKey
from aiogram.methods import AnswerPreCheckoutQuery, EditMessageText, RefundStarPayment, SendInvoice, SendMessage
from aiogram.types import CallbackQuery, Chat, Message, PreCheckoutQuery, SuccessfulPayment, Update, User

from config import Settings
from main import create_dispatcher
from services.delivery import deliver_pending, process_refunds
from services.states import ProductCreate
from tests.fakes import BOT_USER, RecordingSession


class HandlerTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        from database import Database
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name)/"test.sqlite3")
        self.db.initialize()
        self.settings = Settings("123456:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",frozenset({99}),False,"","Descreva o problema.",self.db.path)
        self.session = RecordingSession()
        self.bot = Bot(self.settings.bot_token,session=self.session)
        self.dp = create_dispatcher(self.db,self.settings)
        self.counter = 0
        self.db.upsert_user(1,"cliente","Cliente")
        self.pid = self.db.create_product("Digital","Produto autorizado","Descrição",25,18)
        self.db.add_stock(self.pid,["segredo-do-cliente"])

    async def asyncTearDown(self):
        await self.dp.storage.close()
        await self.bot.session.close()
        self.temp.cleanup()

    def user(self,uid):
        return User(id=uid,is_bot=False,first_name=f"Pessoa {uid}")

    def message(self,uid=1,text=None,chat_type="private",**extra):
        return Message(message_id=1,date=1700000000,chat=Chat(id=uid,type=chat_type),
                       from_user=self.user(uid),text=text,**extra)

    async def feed(self,**kwargs):
        self.counter += 1
        return await self.dp.feed_update(self.bot,Update(update_id=self.counter,**kwargs))

    async def callback(self,data,uid=1):
        return await self.feed(callback_query=CallbackQuery(id=str(self.counter+1),from_user=self.user(uid),
            chat_instance="test",data=data,message=Message(message_id=10,date=1700000000,
            chat=Chat(id=uid,type="private"),from_user=BOT_USER,text="Menu")))

    async def send(self,text,uid=1,chat_type="private"):
        return await self.feed(message=self.message(uid,text,chat_type))

    async def checkout(self,order,uid=1,amount=25,currency="XTR",query_id="q1"):
        return await self.feed(pre_checkout_query=PreCheckoutQuery(id=query_id,from_user=self.user(uid),
             currency=currency,total_amount=amount,invoice_payload=order["invoice_payload"]))

    async def pay(self,order,uid=1,amount=25,payload=None,charge="real-charge"):
        await self.feed(message=self.message(uid,successful_payment=SuccessfulPayment(currency="XTR",total_amount=amount,
            invoice_payload=payload or order["invoice_payload"],telegram_payment_charge_id=charge,provider_payment_charge_id="")))

    def messages(self):
        return [m.text for m in self.session.calls if isinstance(m,SendMessage)]

    async def test_start_registers_numeric_id_and_private_only(self):
        await self.send("/start",uid=7)
        self.assertIsNotNone(self.db.get_user(7))
        await self.send("/start",uid=8,chat_type="group")
        self.assertIsNone(self.db.get_user(8))
        self.assertEqual(len(self.messages()),1)
        self.assertIn("VendaBot",self.messages()[0])

    async def test_home_matches_reference_layout_with_functional_shortcuts(self):
        self.dp = create_dispatcher(self.db,replace(self.settings,webapp_url="https://loja.example.com"))
        await self.send("/start")
        message = next(c for c in self.session.calls if isinstance(c,SendMessage))
        self.assertEqual(message.parse_mode,"HTML")
        self.assertIn("<blockquote>",message.text)
        self.assertIn("COMO FUNCIONA",message.text)
        rows = message.reply_markup.inline_keyboard
        self.assertEqual([len(row) for row in rows],[1,1,2,1,2,2,1])
        self.assertEqual(rows[0][0].web_app.url,"https://loja.example.com")
        self.assertEqual(rows[0][0].style,"primary")
        self.assertEqual(rows[1][0].style,"success")
        self.assertEqual(rows[-1][0].style,"danger")
        self.assertNotIn("/pix",message.text)

    async def test_home_escapes_html_in_telegram_name(self):
        message = self.message(1,"/start")
        message = message.model_copy(update={"from_user":message.from_user.model_copy(
            update={"first_name":"<b>Nome</b> & teste"})})
        await self.feed(message=message)
        self.assertIn("&lt;b&gt;Nome&lt;/b&gt; &amp; teste",self.messages()[0])

    async def test_home_info_buttons_show_real_profile_and_payment_policy(self):
        await self.callback("profile")
        profile = next(c for c in reversed(self.session.calls) if isinstance(c,EditMessageText))
        self.assertIn("ID: 1",profile.text)
        await self.callback("payments_info")
        payment = next(c for c in reversed(self.session.calls) if isinstance(c,EditMessageText))
        self.assertIn("não recebe PIX",payment.text)
        await self.callback("rules")
        rules = next(c for c in reversed(self.session.calls) if isinstance(c,EditMessageText))
        self.assertIn("Condições de compra",rules.text)

    async def test_unconfigured_app_explains_setup_without_breaking_catalog(self):
        await self.send("/start")
        first = next(c for c in self.session.calls if isinstance(c,SendMessage))
        self.assertEqual(first.reply_markup.inline_keyboard[0][0].callback_data,"app")
        await self.callback("app")
        result = next(c for c in reversed(self.session.calls) if isinstance(c,EditMessageText))
        self.assertIn("WEBAPP_URL",result.text)

    async def test_non_admin_cannot_forge_admin_callback(self):
        for data in ["adm:home",f"adm:active:{self.pid}:0","adm:reseller:1:1","adm:new"]:
            await self.callback(data)
        self.assertTrue(self.db.get_product(self.pid)["is_active"])
        self.assertFalse(self.db.get_user(1)["is_reseller"])
        self.assertFalse(any(isinstance(c,EditMessageText) for c in self.session.calls))

    async def test_all_admin_fsm_steps_check_permission(self):
        for state in [ProductCreate.category,ProductCreate.name,ProductCreate.description,ProductCreate.price,ProductCreate.reseller_price]:
            key = StorageKey(bot_id=self.bot.id,chat_id=1,user_id=1)
            await self.dp.storage.set_state(key,state)
            await self.send("Produto clandestino")
        self.assertEqual(len(self.db.list_products(active_only=False)),1)
        self.assertEqual(sum("Acesso restrito" in s for s in self.messages()),5)

    async def test_admin_can_complete_product_fsm(self):
        await self.callback("adm:new",uid=99)
        for text in ["Cursos","Manual autorizado","Conteúdo de teste","40","30"]:
            await self.send(text,uid=99)
        products = self.db.list_products(active_only=False)
        self.assertEqual(len(products),2)
        self.assertEqual(products[0]["name"],"Manual autorizado")
        self.assertEqual(products[0]["reseller_price_stars"],30)

    async def test_destructive_operation_requires_bound_one_use_confirmation(self):
        await self.callback(f"adm:active:{self.pid}:0",uid=99)
        self.assertTrue(self.db.get_product(self.pid)["is_active"])
        edit = next(c for c in reversed(self.session.calls) if isinstance(c,EditMessageText))
        confirm = edit.reply_markup.inline_keyboard[0][0].callback_data
        await self.callback(confirm,uid=1)
        self.assertTrue(self.db.get_product(self.pid)["is_active"])
        await self.callback(confirm,uid=99)
        self.assertFalse(self.db.get_product(self.pid)["is_active"])
        self.db.update_product(self.pid,"is_active",1)
        await self.callback(confirm,uid=99)
        self.assertTrue(self.db.get_product(self.pid)["is_active"])

    async def test_invoice_uses_official_stars_fields(self):
        await self.callback(f"buy:{self.pid}")
        invoice = next(c for c in self.session.calls if isinstance(c,SendInvoice))
        order = self.db.list_orders(1)[0]
        self.assertEqual(invoice.chat_id,1)
        self.assertEqual(invoice.currency,"XTR")
        self.assertEqual(invoice.provider_token,"")
        self.assertEqual(len(invoice.prices),1)
        self.assertEqual(invoice.prices[0].amount,25)
        self.assertEqual(invoice.payload,order["invoice_payload"])
        self.assertTrue(invoice.start_parameter)
        self.assertIsNone(self.db.get_delivery(order["id"],1))

    async def test_checkout_validates_buyer_and_does_not_deliver(self):
        order = self.db.create_order(1,self.pid)
        await self.checkout(order,uid=2)
        self.assertFalse([c for c in self.session.calls if isinstance(c,AnswerPreCheckoutQuery)][-1].ok)
        await self.checkout(order)
        self.assertTrue([c for c in self.session.calls if isinstance(c,AnswerPreCheckoutQuery)][-1].ok)
        self.assertIsNone(self.db.get_delivery(order["id"],1))
        self.assertNotIn("segredo-do-cliente","\n".join(self.messages()))

    async def test_successful_payment_persists_then_worker_delivers_once(self):
        order = self.db.create_order(1,self.pid)
        await self.checkout(order)
        await self.pay(order)
        self.assertEqual(self.db.get_order(order["id"])["status"],"paid")
        await deliver_pending(self.bot,self.db)
        await self.pay(order)
        await deliver_pending(self.bot,self.db)
        deliveries = [s for s in self.messages() if "segredo-do-cliente" in s]
        self.assertEqual(len(deliveries),1)
        self.assertIn("Pagamento confirmado pelo Telegram Stars",deliveries[0])
        self.assertEqual(self.db.revenue_summary()["stars"],25)

    async def test_receipt_or_text_cannot_confirm_payment(self):
        order = self.db.create_order(1,self.pid)
        await self.send("Paguei! Comprovante: PIX 25 reais")
        self.assertEqual(self.db.get_order(order["id"])["status"],"pending")
        self.assertIsNone(self.db.get_delivery(order["id"],1))

    async def test_tampered_success_is_logged_as_review(self):
        order = self.db.create_order(1,self.pid)
        await self.checkout(order)
        await self.pay(order,amount=24)
        self.assertEqual(self.db.list_payments()[0]["status"],"review")
        self.assertIsNone(self.db.get_delivery(order["id"],1))
        self.assertTrue(any("requer análise" in s for s in self.messages()))

    async def test_unknown_success_preserves_charge_for_refund(self):
        order = self.db.create_order(1,self.pid)
        await self.pay(order,payload="payload-desconhecido")
        payment = self.db.list_payments()[0]
        self.assertEqual(payment["status"],"review")
        self.assertEqual(payment["telegram_payment_charge_id"],"real-charge")
        self.assertIsNone(payment["order_id"])

    async def test_production_disables_demo_button(self):
        order = self.db.create_order(1,self.pid)
        await self.callback(f"demo:{order['id']}")
        self.assertEqual(self.db.get_order(order["id"])["status"],"pending")
        self.assertEqual(self.db.revenue_summary()["payments"],0)

    async def test_demo_flow_only_delivers_fictional_stock_and_never_invoices(self):
        self.dp = create_dispatcher(self.db,replace(self.settings,demo_mode=True))
        demo_pid = self.db.create_product("Demo","Fictício","Não é produto real",25,18,"demo")
        self.db.add_stock(demo_pid,["DEMO-CODIGO-FICTICIO"])
        await self.callback(f"buy:{demo_pid}")
        order = self.db.list_orders(1)[0]
        await self.callback(f"demo:{order['id']}")
        await deliver_pending(self.bot,self.db)
        self.assertTrue(any("SIMULADO" in s and "DEMO-CODIGO-FICTICIO" in s for s in self.messages()))
        self.assertFalse(any(isinstance(c,SendInvoice) for c in self.session.calls))
        self.assertEqual(self.db.get_inventory_count(self.pid),1)
        self.assertEqual(self.db.revenue_summary()["stars"],0)

    async def test_demo_mode_rejects_old_real_checkout(self):
        order = self.db.create_order(1,self.pid)
        self.dp = create_dispatcher(self.db,replace(self.settings,demo_mode=True))
        await self.checkout(order)
        answer = next(c for c in self.session.calls if isinstance(c,AnswerPreCheckoutQuery))
        self.assertFalse(answer.ok)

    async def test_valid_old_success_still_processed_after_mode_change(self):
        order = self.db.create_order(1,self.pid)
        await self.checkout(order)
        self.dp = create_dispatcher(self.db,replace(self.settings,demo_mode=True))
        await self.pay(order)
        self.assertEqual(self.db.get_order(order["id"])["status"],"paid")

    async def test_other_user_cannot_retrieve_delivery(self):
        order = self.db.create_order(1,self.pid)
        await self.checkout(order)
        await self.pay(order)
        await self.callback(f"delivery:{order['id']}",uid=2)
        self.assertNotIn("segredo-do-cliente","\n".join(self.messages()))
        await self.callback(f"delivery:{order['id']}",uid=1)
        self.assertIn("segredo-do-cliente","\n".join(self.messages()))

    async def test_delivery_network_failure_keeps_durable_retry(self):
        order = self.db.create_order(1,self.pid)
        await self.checkout(order)
        await self.pay(order)
        self.session.fail = (SendMessage,TelegramNetworkError(method=SendMessage(chat_id=1,text=""),message="offline"))
        await deliver_pending(self.bot,self.db)
        self.assertIsNone(self.db.get_order(order["id"])["delivered_at"])
        self.db.retry_delivery_later(order["id"],-1)
        await deliver_pending(self.bot,self.db)
        self.assertIsNotNone(self.db.get_order(order["id"])["delivered_at"])
        self.assertEqual(self.db.get_inventory_count(self.pid),0)

    async def test_refund_retries_with_same_charge_and_no_restock(self):
        order = self.db.create_order(1,self.pid)
        await self.checkout(order)
        await self.pay(order)
        payment = self.db.list_payments()[0]
        self.db.request_refund(payment["id"])
        self.session.fail = (RefundStarPayment,TelegramNetworkError(method=RefundStarPayment(user_id=1,telegram_payment_charge_id="real-charge"),message="offline"))
        await process_refunds(self.bot,self.db)
        self.assertEqual(self.db.get_payment(payment["id"])["status"],"refund_pending")
        await process_refunds(self.bot,self.db)
        self.assertEqual(self.db.get_payment(payment["id"])["status"],"refunded")
        calls = [c for c in self.session.calls if isinstance(c,RefundStarPayment)]
        self.assertEqual([c.telegram_payment_charge_id for c in calls],["real-charge","real-charge"])
        self.assertEqual(self.db.get_inventory_count(self.pid),0)

    async def test_refund_recovers_when_telegram_already_refunded(self):
        order = self.db.create_order(1,self.pid)
        await self.checkout(order)
        await self.pay(order)
        payment = self.db.list_payments()[0]
        self.db.request_refund(payment["id"])
        self.session.fail = (RefundStarPayment,TelegramBadRequest(method=RefundStarPayment(user_id=1,telegram_payment_charge_id="real-charge"),message="CHARGE_ALREADY_REFUNDED"))
        await process_refunds(self.bot,self.db)
        self.assertEqual(self.db.get_payment(payment["id"])["status"],"refunded")

    async def test_paysupport_routes_to_admin_and_reply_to_user(self):
        await self.send("/paysupport")
        await self.send("Pedido 12 não foi entregue")
        self.assertTrue(any("Atendimento VendaBot" in s and "Pedido 12" in s for s in self.messages()))
        await self.send("/responder 1 Estamos verificando o pedido.",uid=99)
        self.assertTrue(any("Resposta do suporte" in s for s in self.messages()))

    async def test_cancel_command_escapes_admin_fsm(self):
        await self.callback("adm:new",uid=99)
        await self.send("/cancel",uid=99)
        key = StorageKey(bot_id=self.bot.id,chat_id=99,user_id=99)
        self.assertIsNone(await self.dp.storage.get_state(key))
        self.assertEqual(len(self.db.list_products()),1)


if __name__ == "__main__":
    unittest.main()
