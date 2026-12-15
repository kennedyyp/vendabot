import hashlib
import hmac
import json
import tempfile
import time
import unittest
from dataclasses import replace
from pathlib import Path
from urllib.parse import urlencode

from aiohttp.test_utils import TestClient, TestServer
from aiogram import Bot
from aiogram.methods import CreateInvoiceLink

from config import Settings
from database import Database
from services.webapp import create_webapp, validate_init_data
from tests.fakes import RecordingSession


def signed_data(token, uid=1, timestamp=None, **extra):
    data = {"auth_date":str(int(time.time() if timestamp is None else timestamp)),
            "user":json.dumps({"id":uid,"first_name":f"Cliente {uid}","is_bot":False},ensure_ascii=False)}
    data.update(extra)
    check = "\n".join(f"{k}={v}" for k,v in sorted(data.items()))
    secret = hmac.new(b"WebAppData",token.encode(),hashlib.sha256).digest()
    data["hash"] = hmac.new(secret,check.encode(),hashlib.sha256).hexdigest()
    return urlencode(data)


class SignatureTests(unittest.TestCase):
    token = "123456:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"

    def test_telegram_signature_matches_valid_user(self):
        self.assertEqual(validate_init_data(signed_data(self.token,7),self.token).id,7)

    def test_forged_identity_rejected(self):
        signed = signed_data(self.token,1)
        with self.assertRaises(ValueError):
            validate_init_data(signed.replace('Cliente+1','Cliente+2'),self.token)
        with self.assertRaises(ValueError):
            validate_init_data(signed,'different-token')

    def test_expired_and_future_signatures_rejected(self):
        for timestamp in [time.time()-901,time.time()+100]:
            with self.assertRaises(ValueError):
                validate_init_data(signed_data(self.token,timestamp=timestamp),self.token)

    def test_duplicate_query_keys_rejected(self):
        with self.assertRaises(ValueError):
            validate_init_data(signed_data(self.token)+'&auth_date=0',self.token)


class WebAppTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name)/"store.sqlite3")
        self.db.initialize()
        self.settings = Settings("123456:xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",frozenset({99}),True,"","Descreva o problema.",self.db.path,
                                 webapp_url="https://loja.example.com")
        self.session = RecordingSession()
        self.bot = Bot(self.settings.bot_token,session=self.session)
        self.client = TestClient(TestServer(create_webapp(self.db,self.settings,self.bot)))
        await self.client.start_server()
        self.pid = self.db.create_product("Demo","Produto DEMO","Conteúdo fictício",25,18,"demo")
        self.db.add_stock(self.pid,["DEMO-UNIDADE-001"])
        self.real_pid = self.db.create_product("Real","Produto real","Digital autorizado",30,20)
        self.db.add_stock(self.real_pid,["CHAVE-REAL-SECRETA"])

    async def asyncTearDown(self):
        await self.client.close()
        await self.bot.session.close()
        self.temp.cleanup()

    def auth(self,uid=1):
        return {"Authorization":"tma "+signed_data(self.settings.bot_token,uid)}

    async def post(self,path,data,uid=1):
        return await self.client.post(path,json=data,headers=self.auth(uid))

    async def new_order(self):
        response = await self.post('/api/orders',{"product_id":self.pid,"accepted_terms":True})
        self.assertEqual(response.status,200,await response.text())
        return (await response.json())["order"]

    async def test_static_assets_and_security_headers(self):
        response = await self.client.get('/')
        self.assertEqual(response.status,200)
        self.assertIn('App da Loja',await response.text())
        self.assertIn("script-src 'self' https://telegram.org",response.headers['Content-Security-Policy'])
        self.assertEqual(response.headers['Referrer-Policy'],'no-referrer')
        for path in ['/assets/app.js','/assets/style.css']:
            asset = await self.client.get(path)
            self.assertEqual(asset.status,200)
        for path in ['/assets/.env','/assets/../config.py','/.env','/database.py']:
            response = await self.client.get(path)
            self.assertEqual(response.status,404)

    async def test_public_catalog_has_no_secret_or_personal_data(self):
        response = await self.client.get('/api/catalog?user_id=99')
        self.assertEqual(response.status,200)
        data = await response.json()
        self.assertEqual(len(data['products']),1)
        self.assertEqual(data['products'][0]['price'],25)
        self.assertNotIn('content',data['products'][0])
        self.assertNotIn('CHAVE-REAL-SECRETA',await response.text())
        self.assertNotIn('invoice_payload',await response.text())
        self.assertEqual(response.headers['Cache-Control'],'no-store')

    async def test_private_endpoints_require_telegram_auth(self):
        for method,path in [('get','/api/me'),('get','/api/orders'),('post','/api/orders'),
                            ('post','/api/orders/1/simulate'),('get','/api/orders/1/delivery'),('post','/api/support')]:
            response = await getattr(self.client,method)(path,json={})
            self.assertEqual(response.status,401,path)
        response = await self.client.get('/api/me',headers={"Authorization":"tma user=forjado&hash=xxx"})
        self.assertEqual(response.status,401)

    async def test_verified_profile_ignores_client_identity(self):
        response = await self.client.get('/api/me?user_id=99',headers=self.auth(1))
        self.assertEqual(response.status,200)
        self.assertEqual((await response.json())['telegram_id'],1)
        self.assertEqual(self.db.get_user(1)['first_name'],'Cliente 1')

    async def test_reseller_price_based_on_signed_identity(self):
        await self.client.get('/api/me',headers=self.auth(1))
        self.db.set_reseller(1,True)
        response = await self.client.get('/api/catalog',headers=self.auth(1))
        self.assertEqual((await response.json())['products'][0]['price'],18)
        public = await self.client.get('/api/catalog?user_id=1')
        self.assertEqual((await public.json())['products'][0]['price'],25)

    async def test_demo_order_confirmation_and_unique_delivery(self):
        order = await self.new_order()
        again = await self.new_order()
        self.assertEqual(order['id'],again['id'])
        self.assertIsNone(self.db.get_delivery(order['id'],1))
        response = await self.post(f"/api/orders/{order['id']}/simulate",{})
        self.assertEqual(response.status,400)
        for _ in range(2):
            response = await self.post(f"/api/orders/{order['id']}/simulate",{"confirm":True})
            self.assertEqual(response.status,200)
        delivery = await self.client.get(f"/api/orders/{order['id']}/delivery",headers=self.auth(1))
        self.assertEqual((await delivery.json())['content'],'DEMO-UNIDADE-001')
        self.assertEqual(self.db.revenue_summary()['demo'],25)
        self.assertEqual(self.db.revenue_summary()['stars'],0)
        self.assertEqual(self.db.get_inventory_count(self.real_pid),1)

    async def test_cross_user_order_actions_and_delivery_blocked(self):
        order = await self.new_order()
        for action in ['simulate','cancel','invoice']:
            response = await self.post(f"/api/orders/{order['id']}/{action}",{"confirm":True},uid=2)
            self.assertEqual(response.status,404)
        response = await self.client.get(f"/api/orders/{order['id']}/delivery",headers=self.auth(2))
        self.assertEqual(response.status,404)
        response = await self.client.get('/api/orders',headers=self.auth(2))
        self.assertEqual((await response.json())['orders'],[])

    async def test_terms_and_product_mode_enforced(self):
        response = await self.post('/api/orders',{"product_id":self.pid})
        self.assertEqual(response.status,400)
        response = await self.post('/api/orders',{"product_id":self.real_pid,"accepted_terms":True,"mode":"demo","total_amount":1})
        self.assertEqual(response.status,400)
        self.assertEqual(self.db.get_inventory_count(self.real_pid),1)

    async def test_real_app_only_creates_invoice_and_waits_for_bot_event(self):
        await self.client.close()
        self.client = TestClient(TestServer(create_webapp(self.db,replace(self.settings,demo_mode=False),self.bot)))
        await self.client.start_server()
        response = await self.post('/api/orders',{"product_id":self.real_pid,"accepted_terms":True,"total_amount":1,"status":"paid"})
        self.assertEqual(response.status,200)
        result = await response.json()
        order = result['order']
        self.assertEqual(order['total_stars'],30)
        self.assertEqual(order['status'],'pending')
        self.assertEqual(result['invoice_url'],'https://t.me/$fake_invoice_for_tests')
        invoice = next(c for c in self.session.calls if isinstance(c,CreateInvoiceLink))
        self.assertEqual(invoice.currency,'XTR')
        self.assertEqual(invoice.prices[0].amount,30)
        self.assertEqual(invoice.payload,self.db.get_order(order['id'])['invoice_payload'])
        response = await self.post(f"/api/orders/{order['id']}/simulate",{"confirm":True})
        self.assertEqual(response.status,400)
        self.assertIsNone(self.db.get_delivery(order['id'],1))
        self.assertEqual(self.db.revenue_summary()['payments'],0)

    async def test_cancel_releases_only_pending_reservation(self):
        order = await self.new_order()
        response = await self.post(f"/api/orders/{order['id']}/cancel",{})
        self.assertEqual(response.status,200)
        self.assertEqual(self.db.get_inventory_count(self.pid),1)

    async def test_support_and_reseller_use_existing_admin_workflow(self):
        response = await self.post('/api/reseller',{"message":"Quero trabalhar com revendas."})
        self.assertEqual(response.status,200)
        self.assertEqual(len(self.db.list_reseller_requests()),1)
        response = await self.post('/api/support',{"message":"Pedido 1 está em análise."})
        self.assertEqual(response.status,200)
        self.assertTrue((await response.json())['sent'])

    async def test_cross_origin_rejected(self):
        response = await self.client.get('/api/me',headers={**self.auth(1),'Origin':'https://malicioso.example'})
        self.assertEqual(response.status,403)
        response = await self.client.get('/api/me',headers={**self.auth(1),'Origin':'https://loja.example.com'})
        self.assertEqual(response.status,200)

    async def test_invalid_inputs_fail_without_mutation(self):
        for pid in [True,0,-1,1.5,"1; DROP TABLE users",None]:
            response = await self.post('/api/orders',{"product_id":pid,"accepted_terms":True})
            self.assertEqual(response.status,400)
        self.assertEqual(self.db.get_inventory_count(self.pid),1)
        for path in ['/api/catalog?page=-1','/api/catalog?category=invalid']:
            response = await self.client.get(path)
            self.assertEqual(response.status,400)

    async def test_preview_rejects_even_valid_authentication(self):
        await self.client.close()
        self.client = TestClient(TestServer(create_webapp(self.db,self.settings,self.bot,preview=True)))
        await self.client.start_server()
        response = await self.client.get('/api/me',headers=self.auth(1))
        self.assertEqual(response.status,401)


if __name__ == '__main__':
    unittest.main()
