"""Closed-loop BRL purchases for physical goods, with manual fulfillment."""
import os
from decimal import Decimal, InvalidOperation
from database import StoreError
from services.wallet import Wallet


def enabled(settings):
    return not settings.demo_mode and os.getenv('PIX_ELIGIBLE_ONLY','false').lower() == 'true'


def parse_price(text):
    try:
        n = Decimal(text.strip().replace(',', '.')) * 100
        if not n.is_finite() or n != n.to_integral_value() or not 1 <= n <= 10000000:
            raise ValueError
        return int(n)
    except (InvalidOperation, ValueError, OverflowError):
        raise StoreError('Informe um preço em reais, por exemplo 10,00.') from None


class PhysicalWallet:
    def __init__(self, db):
        self.db = db
        Wallet(db).initialize()
        with db._transaction() as c:
            c.execute('''CREATE TABLE IF NOT EXISTS wallet_physical_products (
                product_id INTEGER PRIMARY KEY REFERENCES products(id),
                normal INTEGER NOT NULL CHECK(normal>0), reseller INTEGER NOT NULL CHECK(reseller>0),
                stock INTEGER NOT NULL DEFAULT 0 CHECK(stock>=0))''')
            c.execute('''CREATE TABLE IF NOT EXISTS wallet_physical_orders (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(telegram_id),
                product_id INTEGER NOT NULL REFERENCES products(id), product_name TEXT NOT NULL,
                cents INTEGER NOT NULL CHECK(cents>0), nonce TEXT NOT NULL UNIQUE,
                fulfilled INTEGER NOT NULL DEFAULT 0 CHECK(fulfilled IN (0,1)),
                created_at TEXT NOT NULL DEFAULT (datetime('now')))''')

            c.execute("""CREATE TRIGGER IF NOT EXISTS physical_no_legacy_order BEFORE INSERT ON orders
                WHEN EXISTS(SELECT 1 FROM wallet_physical_products WHERE product_id=NEW.product_id)
                BEGIN SELECT RAISE(ABORT,'Produto físico: utilize a carteira BRL'); END""")

    def create(self, category, name, description, normal, reseller):
        if not 1 <= len(name.strip()) <= 100 or len(description)>1000: raise StoreError('Produto inválido.')
        cid = self.db.get_or_create_category(category)
        with self.db._transaction() as c:
            # Legacy columns are inert compatibility placeholders, never BRL prices.
            pid=c.execute("INSERT INTO products(category_id,name,description,price_stars,reseller_price_stars,mode) VALUES(?,?,?,1,1,'stars')",(cid,name.strip(),description)).lastrowid
            c.execute('INSERT INTO wallet_physical_products(product_id,normal,reseller) VALUES(?,?,?)',(pid,normal,reseller))
            return pid

    def info(self,pid):
        with self.db._connect() as c:
            r=c.execute('SELECT * FROM wallet_physical_products WHERE product_id=?',(pid,)).fetchone()
            return dict(r) if r else None

    def categories(self):
        with self.db._connect() as c:
            return [dict(r) for r in c.execute('SELECT DISTINCT c.* FROM categories c JOIN products p ON p.category_id=c.id JOIN wallet_physical_products w ON w.product_id=p.id WHERE p.is_active=1 ORDER BY c.name')]

    def products(self,cid,offset,limit):
        with self.db._connect() as c:
            return [dict(r) for r in c.execute('SELECT p.*, w.stock AS stock_count FROM products p JOIN wallet_physical_products w ON w.product_id=p.id WHERE p.category_id=? AND p.is_active=1 ORDER BY p.id DESC LIMIT ? OFFSET ?',(cid,limit,offset))]

    def edit(self,pid,field,value):
        if field not in ('normal','reseller','stock') or type(value) is not int or value < (0 if field=='stock' else 1): raise StoreError('Valor inválido.')
        with self.db._transaction() as c:
            if not c.execute(f'UPDATE wallet_physical_products SET {field}=? WHERE product_id=?',(value,pid)).rowcount: raise StoreError('Produto físico não encontrado.')

    def buy(self,pid,uid,nonce,expected):
        with self.db._transaction() as c:
            old=c.execute('SELECT * FROM wallet_physical_orders WHERE nonce=?',(nonce,)).fetchone()
            if old:
                if old['user_id']!=uid or old['product_id']!=pid: raise StoreError('Compra inválida.')
                return dict(old),False
            p=c.execute('SELECT p.name,p.is_active,w.*,u.is_reseller FROM wallet_physical_products w JOIN products p ON p.id=w.product_id CROSS JOIN users u WHERE p.id=? AND u.telegram_id=?',(pid,uid)).fetchone()
            if not p or not p['is_active'] or p['stock']<1: raise StoreError('Produto indisponível.')
            cents=p['reseller'] if p['is_reseller'] else p['normal']
            if cents!=expected: raise StoreError('Preço alterado. Abra o produto novamente.')
            bal=c.execute("SELECT COALESCE(SUM(amount_cents),0) FROM wallet_entries WHERE user_id=? AND mode='brl'",(uid,)).fetchone()[0]
            if bal<cents: raise StoreError('Saldo insuficiente. Acesse Pagamentos.')
            oid=c.execute('INSERT INTO wallet_physical_orders(user_id,product_id,product_name,cents,nonce) VALUES(?,?,?,?,?)',(uid,pid,p['name'],cents,nonce)).lastrowid
            c.execute("INSERT INTO wallet_entries(user_id,amount_cents,mode,reference) VALUES(?,?,'brl',?)",(uid,-cents,f'physical-purchase:{oid}'))
            c.execute('UPDATE wallet_physical_products SET stock=stock-1 WHERE product_id=?',(pid,))
            return dict(c.execute('SELECT * FROM wallet_physical_orders WHERE id=?',(oid,)).fetchone()),True

    def orders(self,uid=None):
        with self.db._connect() as c:
            return [dict(r) for r in c.execute('SELECT * FROM wallet_physical_orders '+('WHERE user_id=? ' if uid is not None else '')+'ORDER BY id DESC LIMIT 30', (uid,) if uid is not None else ())]

    def fulfill(self,oid):
        with self.db._transaction() as c:
            return bool(c.execute('UPDATE wallet_physical_orders SET fulfilled=1 WHERE id=? AND fulfilled=0',(oid,)).rowcount)
