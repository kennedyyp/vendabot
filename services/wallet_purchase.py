"""Demo only: explicit BRL test prices, isolated from real money."""
import time
from database import StoreError
from services.wallet import Wallet

class DemoPurchase:
    def __init__(self, db):
        self.db = db
        Wallet(db).initialize()
        with db._transaction() as c:
            c.execute('CREATE TABLE IF NOT EXISTS demo_wallet_prices (product_id INTEGER PRIMARY KEY REFERENCES products(id), normal INTEGER NOT NULL CHECK(normal>0), reseller INTEGER NOT NULL CHECK(reseller>0))')
            c.execute('CREATE TABLE IF NOT EXISTS demo_wallet_orders (order_id INTEGER PRIMARY KEY REFERENCES orders(id), cents INTEGER NOT NULL CHECK(cents>0))')

    def set_price(self, pid, normal, reseller):
        if any(type(v) is not int or not 1 <= v <= 10000000 for v in (normal,reseller)):
            raise StoreError('Preço de teste inválido.')
        with self.db._transaction() as c:
            if not c.execute("SELECT 1 FROM products WHERE id=? AND mode='demo'",(pid,)).fetchone():
                raise StoreError('Produto DEMO não encontrado.')
            c.execute('INSERT INTO demo_wallet_prices VALUES(?,?,?) ON CONFLICT(product_id) DO UPDATE SET normal=excluded.normal,reseller=excluded.reseller',(pid,normal,reseller))

    def price(self, pid, uid):
        with self.db._connect() as c:
            r=c.execute('SELECT CASE WHEN u.is_reseller THEN p.reseller ELSE p.normal END FROM demo_wallet_prices p CROSS JOIN users u WHERE p.product_id=? AND u.telegram_id=?',(pid,uid)).fetchone()
            return r[0] if r else None

    def quote(self, oid, uid):
        with self.db._transaction() as c:
            o=c.execute("SELECT * FROM orders WHERE id=? AND user_id=? AND mode='demo'",(oid,uid)).fetchone()
            if not o: raise StoreError('Pedido inválido.')
            r=c.execute('SELECT cents FROM demo_wallet_orders WHERE order_id=?',(oid,)).fetchone()
            if r: return r[0]
            if o['status']!='pending': return None
            p=c.execute('SELECT CASE WHEN u.is_reseller THEN p.reseller ELSE p.normal END FROM demo_wallet_prices p CROSS JOIN users u WHERE p.product_id=? AND u.telegram_id=?',(o['product_id'],uid)).fetchone()
            if not p: return None
            c.execute('INSERT INTO demo_wallet_orders VALUES(?,?)',(oid,p[0]))
            return p[0]

    def pay(self, oid, uid):
        with self.db._transaction() as c:
            o=c.execute("SELECT * FROM orders WHERE id=? AND user_id=? AND mode='demo'",(oid,uid)).fetchone()
            if not o: raise StoreError('Pedido inválido.')
            ref=f'demo-purchase:{oid}'
            if c.execute('SELECT 1 FROM wallet_entries WHERE reference=?',(ref,)).fetchone(): return False
            q=c.execute('SELECT cents FROM demo_wallet_orders WHERE order_id=?',(oid,)).fetchone()
            s=c.execute("SELECT id FROM stock_items WHERE order_id=? AND status='reserved'",(oid,)).fetchone()
            if not q or o['status']!='pending' or o['expires_at']<=int(time.time()) or not s or s[0]!=o['stock_item_id']:
                raise StoreError('Pedido inválido ou expirado.')
            cents=q[0]
            bal=c.execute("SELECT COALESCE(SUM(amount_cents),0) FROM wallet_entries WHERE user_id=? AND mode='demo'",(uid,)).fetchone()[0]
            if bal<cents: raise StoreError('Saldo insuficiente. Acesse Pagamentos para adicionar saldo DEMO.')
            c.execute("INSERT INTO wallet_entries(user_id,amount_cents,mode,reference) VALUES(?,?,'demo',?)",(uid,-cents,ref))
            # Legacy payment record retains the original simulated units, not BRL.
            c.execute("INSERT INTO payments(order_id,user_id,invoice_payload,telegram_payment_charge_id,currency,total_amount,mode,status) VALUES(?,?,?,?,'DEMO',?,'demo','confirmed')",(oid,uid,o['invoice_payload'],ref,o['total_stars']))
            c.execute("UPDATE orders SET status='paid',updated_at=datetime('now') WHERE id=?",(oid,))
            c.execute("UPDATE stock_items SET status='delivered' WHERE id=?",(s[0],))
            return True
