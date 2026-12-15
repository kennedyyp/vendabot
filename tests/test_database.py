import sqlite3
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from database import Database, StoreError


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.db = Database(Path(self.temp.name)/"test.sqlite3")
        self.db.initialize()
        for uid in range(1,21):
            self.db.upsert_user(uid,None,f"Usuário {uid}")

    def tearDown(self):
        self.temp.cleanup()

    def product(self,stock=("unidade-1",),mode="stars"):
        pid = self.db.create_product("Digital","Produto autorizado","Descrição",25,18,mode)
        if stock:
            self.db.add_stock(pid,list(stock))
        return pid

    def paid_order(self,uid=1,pid=None,charge="charge-1"):
        order = self.db.create_order(uid,pid or self.product())
        self.assertTrue(self.db.validate_checkout(order["id"],uid,"XTR",order["total_stars"],f"checkout-{order['id']}"))
        result = self.db.complete_payment(order["id"],uid,"XTR",order["total_stars"],charge)
        return order,result

    def test_registration_preserves_role(self):
        self.db.set_reseller(1,True)
        self.db.upsert_user(1,"novo","Novo nome")
        user = self.db.get_user(1)
        self.assertEqual(user["username"],"novo")
        self.assertTrue(user["is_reseller"])

    def test_duplicate_order_reuses_reservation(self):
        pid = self.product()
        a,b = self.db.create_order(1,pid),self.db.create_order(1,pid)
        self.assertEqual(a["id"],b["id"])
        self.assertEqual(self.db.get_inventory_count(pid),0)
        with self.assertRaises(StoreError):
            self.db.create_order(2,pid)
        self.assertEqual(len(self.db.list_orders()),1)

    def test_concurrent_last_unit_has_one_winner(self):
        pid = self.product()
        def buy(uid):
            try:
                return self.db.create_order(uid,pid)["id"]
            except StoreError:
                return None
        with ThreadPoolExecutor(max_workers=12) as pool:
            outcomes = list(pool.map(buy,range(1,13)))
        self.assertEqual(sum(x is not None for x in outcomes),1)
        self.assertEqual(self.db.get_inventory_count(pid),0)
        self.assertEqual(len(self.db.list_orders()),1)

    def test_concurrent_clicks_same_user_reuse_order(self):
        pid = self.product([f"codigo-{i}" for i in range(12)])
        with ThreadPoolExecutor(max_workers=8) as pool:
            orders = list(pool.map(lambda _: self.db.create_order(1,pid),range(8)))
        self.assertEqual(len({o["id"] for o in orders}),1)
        self.assertEqual(self.db.get_inventory_count(pid),11)

    def test_reseller_snapshot_survives_price_and_role_changes(self):
        pid = self.product()
        self.db.set_reseller(1,True)
        order = self.db.create_order(1,pid)
        self.db.update_product(pid,"reseller_price_stars","70")
        self.db.set_reseller(1,False)
        self.assertEqual(order["total_stars"],18)
        self.assertTrue(self.db.validate_checkout(order["id"],1,"XTR",18,"query"))

    def test_checkout_validates_identity_currency_amount_and_stock(self):
        pid = self.product()
        order = self.db.create_order(1,pid)
        for uid,currency,amount in [(2,"XTR",25),(1,"USD",25),(1,"XTR",24)]:
            self.assertFalse(self.db.validate_checkout(order["id"],uid,currency,amount,"q"))
        self.db.deactivate_product(pid)
        self.assertFalse(self.db.validate_checkout(order["id"],1,"XTR",25,"q"))
        self.assertEqual(self.db.get_order(order["id"])["status"],"pending")

    def test_checkout_locks_cancellation_and_second_query(self):
        order = self.db.create_order(1,self.product())
        self.assertTrue(self.db.validate_checkout(order["id"],1,"XTR",25,"q1"))
        self.assertTrue(self.db.validate_checkout(order["id"],1,"XTR",25,"q1"))
        self.assertFalse(self.db.validate_checkout(order["id"],1,"XTR",25,"q2"))
        self.assertFalse(self.db.cancel_order(order["id"],1))
        self.assertIsNone(self.db.get_delivery(order["id"],1))

    def test_checkout_never_expires_and_late_payment_keeps_unit(self):
        pid = self.product()
        order = self.db.create_order(1,pid)
        self.db.validate_checkout(order["id"],1,"XTR",25,"q")
        with patch("database.time.time",return_value=time.time()+86400):
            self.db.expire_orders()
            self.assertEqual(self.db.get_order(order["id"])["status"],"checkout")
            result = self.db.complete_payment(order["id"],1,"XTR",25,"late-charge")
        self.assertEqual(result["content"],"unidade-1")

    def test_checkout_and_cancel_race_has_only_one_winner(self):
        pid = self.product()
        order = self.db.create_order(1,pid)
        with ThreadPoolExecutor(max_workers=2) as pool:
            approved = pool.submit(self.db.validate_checkout,order["id"],1,"XTR",25,"q")
            cancelled = pool.submit(self.db.cancel_order,order["id"],1)
            outcomes = approved.result(),cancelled.result()
        self.assertEqual(sum(outcomes),1)
        self.assertEqual(self.db.get_inventory_count(pid),int(outcomes[1]))

    def test_product_deactivation_does_not_drop_approved_payment(self):
        pid = self.product()
        order = self.db.create_order(1,pid)
        self.db.validate_checkout(order["id"],1,"XTR",25,"q")
        self.db.deactivate_product(pid)
        result = self.db.complete_payment(order["id"],1,"XTR",25,"approved-charge")
        self.assertEqual(result["content"],"unidade-1")
        self.assertEqual(self.db.get_order(order["id"])["status"],"paid")

    def test_pending_expiry_releases_stock(self):
        pid = self.product()
        order = self.db.create_order(1,pid)
        with patch("database.time.time",return_value=time.time()+901):
            self.db.expire_orders()
            self.assertFalse(self.db.validate_checkout(order["id"],1,"XTR",25,"q"))
        self.assertEqual(self.db.get_inventory_count(pid),1)
        self.assertIsNone(self.db.get_order(order["id"])["stock_item_id"])
        self.assertEqual(self.db.create_order(2,pid)["stock_item_id"],order["stock_item_id"])

    def test_other_user_cannot_cancel_order(self):
        order = self.db.create_order(1,self.product())
        self.assertFalse(self.db.cancel_order(order["id"],2))
        self.assertTrue(self.db.cancel_order(order["id"],1))
        self.assertFalse(self.db.cancel_order(order["id"],1))

    def test_payment_duplicate_no_second_allocation_or_revenue(self):
        order,result = self.paid_order()
        duplicate = self.db.complete_payment(order["id"],1,"XTR",25,"charge-1")
        self.assertIsNone(duplicate)
        self.assertEqual(result["content"],"unidade-1")
        self.assertEqual(self.db.revenue_summary()["stars"],25)
        self.assertEqual(len(self.db.list_payments()),1)
        self.assertIsNone(self.db.get_delivery(order["id"],2))
        self.assertEqual(self.db.get_delivery(order["id"],1)["content"],"unidade-1")

    def test_payment_without_checkout_is_recorded_for_review(self):
        order = self.db.create_order(1,self.product())
        result = self.db.complete_payment(order["id"],1,"XTR",25,"unexpected")
        self.assertTrue(result["review"])
        self.assertEqual(self.db.get_payment(result["payment_id"])["status"],"review")
        self.assertEqual(self.db.get_order(order["id"])["status"],"pending")
        self.assertIsNone(self.db.get_delivery(order["id"],1))

    def test_invalid_payment_is_recorded_without_delivery(self):
        order = self.db.create_order(1,self.product())
        self.db.validate_checkout(order["id"],1,"XTR",25,"q")
        for i,(uid,currency,amount,payload) in enumerate([(2,"XTR",25,order["invoice_payload"]),
            (1,"USD",25,order["invoice_payload"]),(1,"XTR",24,order["invoice_payload"]),(1,"XTR",25,"forjado")]):
            result = self.db.complete_payment(order["id"],uid,currency,amount,f"invalid-{i}",payload=payload)
            self.assertTrue(result["review"])
        self.assertIsNone(self.db.claim_delivery())
        self.assertEqual(self.db.revenue_summary()["stars"],0)

    def test_unknown_payment_record_preserves_transaction(self):
        result = self.db.complete_payment(None,1,"XTR",25,"unknown",payload="desconhecido")
        payment = self.db.get_payment(result["payment_id"])
        self.assertIsNone(payment["order_id"])
        self.assertEqual(payment["telegram_payment_charge_id"],"unknown")
        self.assertEqual(payment["invoice_payload"],"desconhecido")

    def test_second_charge_for_same_order_is_reviewed(self):
        order,_ = self.paid_order()
        result = self.db.complete_payment(order["id"],1,"XTR",25,"extra-charge")
        self.assertTrue(result["review"])
        self.assertEqual(self.db.revenue_summary()["stars"],25)
        self.db.request_refund(result["payment_id"])
        self.db.finish_refund(result["payment_id"])
        self.assertEqual(self.db.get_order(order["id"])["status"],"paid")
        self.assertIsNotNone(self.db.get_delivery(order["id"],1))

    def test_charge_collision_rejected(self):
        order,_ = self.paid_order()
        with self.assertRaises(StoreError):
            self.db.complete_payment(order["id"],2,"XTR",25,"charge-1")

    def test_parallel_payment_events_are_idempotent(self):
        order = self.db.create_order(1,self.product())
        self.db.validate_checkout(order["id"],1,"XTR",25,"q")
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: self.db.complete_payment(order["id"],1,"XTR",25,"same"),range(8)))
        self.assertEqual(sum(r is not None for r in results),1)
        self.assertEqual(self.db.revenue_summary()["stars"],25)

    def test_stock_duplicate_batch_rolls_back_all_units(self):
        pid = self.product()
        with self.assertRaises(StoreError):
            self.db.add_stock(pid,["nova-unidade","unidade-1"])
        self.assertEqual(self.db.get_inventory_count(pid),1)
        second = self.product(stock=[])
        with self.assertRaises(StoreError):
            self.db.add_stock(second,["unidade-1"])
        with self.assertRaises(StoreError):
            self.db.add_stock(second,["repetida","repetida"])
        self.assertEqual(self.db.get_inventory_count(second),0)

    def test_stock_text_limit_accounts_for_non_bmp_characters(self):
        pid = self.product(stock=[])
        with self.assertRaises(StoreError):
            self.db.add_stock(pid,[chr(0x1F600)*1600])
        self.assertEqual(self.db.get_inventory_count(pid),0)

    def test_demo_cannot_purchase_or_consume_real_product(self):
        pid = self.product()
        with self.assertRaises(StoreError):
            self.db.create_order(1,pid,"demo")
        order = self.db.create_order(1,pid)
        with self.assertRaises(StoreError):
            self.db.complete_payment(order["id"],1,"DEMO",25,"demo:fake",mode="demo")
        self.assertEqual(self.db.get_order(order["id"])["status"],"pending")

    def test_demo_stock_and_revenue_separated(self):
        demo = self.product(["DADO FICTÍCIO"],"demo")
        real = self.product(["real-secreto"])
        order = self.db.create_order(1,demo,"demo")
        self.assertFalse(self.db.validate_checkout(order["id"],1,"XTR",25,"q"))
        result = self.db.complete_payment(order["id"],1,"DEMO",25,"demo:charge",mode="demo")
        self.assertEqual(result["mode"],"demo")
        self.assertEqual(self.db.revenue_summary()["stars"],0)
        self.assertEqual(self.db.revenue_summary()["demo"],25)
        self.assertEqual(self.db.get_inventory_count(real),1)
        self.assertEqual(len(self.db.list_products(mode="stars")),1)
        self.assertEqual(len(self.db.list_products(mode="demo")),1)

    def test_delivery_lease_recovers_after_restart(self):
        order,_ = self.paid_order()
        first = self.db.claim_delivery()
        self.assertEqual(first["id"],order["id"])
        restarted = Database(self.db.path)
        self.assertIsNone(restarted.claim_delivery())
        with patch("database.time.time",return_value=time.time()+121):
            retried = restarted.claim_delivery()
        self.assertEqual(retried["content"],first["content"])
        restarted.finish_delivery(order["id"])
        self.assertIsNone(restarted.claim_delivery())

    def test_refund_disables_delivery_and_never_restocks(self):
        order,result = self.paid_order()
        self.db.request_refund(result["payment_id"])
        self.assertIsNone(self.db.claim_delivery())
        self.db.finish_refund(result["payment_id"])
        self.db.finish_refund(result["payment_id"])
        self.assertEqual(self.db.get_order(order["id"])["status"],"refunded")
        self.assertIsNone(self.db.get_delivery(order["id"],1))
        self.assertEqual(self.db.get_inventory_count(order["product_id"]),0)
        self.assertEqual(self.db.revenue_summary()["stars"],0)
        self.assertEqual(self.db.revenue_summary()["refunded"],25)

    def test_refund_rejects_active_delivery(self):
        _,result = self.paid_order()
        self.db.claim_delivery()
        with self.assertRaises(StoreError):
            self.db.request_refund(result["payment_id"])

    def test_reseller_request_approval_is_transactional(self):
        rid = self.db.add_reseller_request(1,"Quero revender")
        with self.assertRaises(StoreError):
            self.db.add_reseller_request(1,"Novamente")
        self.assertEqual(self.db.review_reseller_request(rid,True,99),1)
        self.assertTrue(self.db.get_user(1)["is_reseller"])
        self.assertEqual(self.db.get_reseller_request(rid)["reviewed_by"],99)
        with self.assertRaises(StoreError):
            self.db.review_reseller_request(rid,False,99)

    def test_sql_input_remains_data(self):
        payload = "'); DROP TABLE users; --"
        pid = self.db.create_product(payload,payload,payload,25,18)
        self.assertEqual(self.db.get_product(pid)["name"],payload)
        self.assertEqual(len(self.db.list_users(limit=100)),20)
        with self.assertRaises(StoreError):
            self.db.update_product(pid,"name = ''; DROP TABLE users; --","x")

    def test_integrity_constraints_and_foreign_keys(self):
        order,_ = self.paid_order()
        with self.db._connect() as c:
            self.assertEqual(c.execute("PRAGMA integrity_check").fetchone()[0],"ok")
            self.assertEqual(c.execute("PRAGMA foreign_key_check").fetchall(),[])
            with self.assertRaises(sqlite3.IntegrityError):
                c.execute("UPDATE stock_items SET status='available' WHERE order_id=?",(order["id"],))


if __name__ == "__main__":
    unittest.main()
