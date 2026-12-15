import secrets
from decimal import Decimal
from database import StoreError

class PixStore:
    def __init__(self, db): self.db = db
    def add(self, name, price, reseller, stock):
        if not 1 <= len(name) <= 100 or min(price,reseller)<=0 or stock<0: raise StoreError('Dados inválidos.')
        with self.db._transaction() as c:
            return c.execute('INSERT INTO pix_products(name,price_cents,reseller_price_cents,stock) VALUES(?,?,?,?)',(name,price,reseller,stock)).lastrowid
    def products(self):
        with self.db._connect() as c: return [dict(r) for r in c.execute('SELECT * FROM pix_products WHERE active=1 ORDER BY id LIMIT 30')]
    def reserve(self, uid, pid):
        with self.db._transaction() as c:
            old=c.execute("SELECT * FROM pix_orders WHERE user_id=? AND product_id=? AND status IN ('creating','pending','review')",(uid,pid)).fetchone()
            if old: return dict(old),False
            p=c.execute('SELECT * FROM pix_products WHERE id=? AND active=1 AND stock>0',(pid,)).fetchone()
            u=c.execute('SELECT * FROM users WHERE telegram_id=?',(uid,)).fetchone()
            if not p or not u: raise StoreError('Produto indisponível.')
            if c.execute("SELECT COUNT(*) FROM pix_orders WHERE user_id=? AND status IN ('creating','pending','review')",(uid,)).fetchone()[0]>=5: raise StoreError('Limite de pedidos abertos.')
            price=p['reseller_price_cents'] if u['is_reseller'] else p['price_cents']
            oid=c.execute('INSERT INTO pix_orders(user_id,product_id,product_name,amount_cents,request_id) VALUES(?,?,?,?,?)',(uid,pid,p['name'],price,secrets.token_hex(16))).lastrowid
            c.execute('UPDATE pix_products SET stock=stock-1 WHERE id=?',(pid,))
            return dict(c.execute('SELECT * FROM pix_orders WHERE id=?',(oid,)).fetchone()),True
    def attach(self, oid, ref, code):
        with self.db._transaction() as c:
            o=c.execute("SELECT * FROM pix_orders WHERE id=? AND status='creating'",(oid,)).fetchone()
            if not o: raise StoreError('Pedido indisponível.')
            c.execute('INSERT INTO pix_charges(order_id,reference_id,pix_code,amount_cents) VALUES(?,?,?,?)',(oid,ref,code,o['amount_cents']))
            c.execute("UPDATE pix_orders SET status='pending' WHERE id=?",(oid,))
    def order(self, uid, oid):
        with self.db._connect() as c:
            r=c.execute('SELECT o.*,p.reference_id,p.pix_code FROM pix_orders o LEFT JOIN pix_charges p ON p.order_id=o.id WHERE o.id=? AND o.user_id=?',(oid,uid)).fetchone()
            if not r: raise StoreError('Pedido não encontrado.')
            return dict(r)
    def confirm(self, uid, oid, response):
        with self.db._transaction() as c:
            o=c.execute('SELECT o.*,p.reference_id FROM pix_orders o JOIN pix_charges p ON p.order_id=o.id WHERE o.id=? AND o.user_id=?',(oid,uid)).fetchone()
            if not o: raise StoreError('Pedido não encontrado.')
            d=response['data']
            if d['reference_id']!=o['reference_id'] or d['currency']!='BRL' or Decimal(str(d['amount']))!=Decimal(o['amount_cents'])/100: raise StoreError('Dados divergentes. Contate o suporte.')
            status=d['status']
            c.execute("UPDATE pix_charges SET gateway_status=?,verified_at=datetime('now') WHERE order_id=?",(status,oid))
            if status=='completed' and o['status']=='pending':
                c.execute("UPDATE pix_orders SET status='paid',paid_at=datetime('now') WHERE id=?",(oid,))
                return 'paid',True
            return o['status'],False
    def orders(self, uid):
        with self.db._connect() as c: return [dict(r) for r in c.execute('SELECT * FROM pix_orders WHERE user_id=? ORDER BY id DESC LIMIT 30',(uid,))]
