"""Closed-loop credits for eligible purchases only. No external transfers."""
from decimal import Decimal
from uuid import UUID
from database import StoreError
from services.wallet import Wallet

class PixWallet:
    def __init__(self, db):
        self.db = db
        Wallet(db).initialize()
        with db._transaction() as c:
            c.execute('''CREATE TABLE IF NOT EXISTS wallet_pix_charges (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(telegram_id),
                cents INTEGER NOT NULL CHECK(cents > 0), nonce TEXT NOT NULL,
                reference TEXT UNIQUE, pix_code TEXT,
                status TEXT NOT NULL CHECK(status IN ('creating','pending','credited','review')),
                UNIQUE(user_id,nonce))''')
    def reserve(self, uid, cents, nonce):
        if cents not in (500,1000,2500,5000): raise StoreError('Valor inválido.')
        with self.db._transaction() as c:
            row=c.execute('SELECT * FROM wallet_pix_charges WHERE user_id=? AND nonce=?',(uid,nonce)).fetchone()
            if row: return dict(row),False
            if c.execute("SELECT COUNT(*) FROM wallet_pix_charges WHERE user_id=? AND status IN ('creating','pending','review')",(uid,)).fetchone()[0]>=5:
                raise StoreError('Limite de recargas abertas. Consulte o suporte.')
            oid=c.execute("INSERT INTO wallet_pix_charges(user_id,cents,nonce,status) VALUES(?,?,?,'creating')",(uid,cents,nonce)).lastrowid
            return dict(c.execute('SELECT * FROM wallet_pix_charges WHERE id=?',(oid,)).fetchone()),True
    def attach(self, oid, result):
        ref=str(UUID(result['identifier'])); code=result['pix_code']
        if not isinstance(code,str) or not code.startswith('000201') or len(code)>2000: raise ValueError('Pix inválido')
        with self.db._transaction() as c:
            if not c.execute("UPDATE wallet_pix_charges SET reference=?,pix_code=?,status='pending' WHERE id=? AND status='creating'",(ref,code,oid)).rowcount: raise StoreError('Recarga inválida.')
    def get(self, uid, oid):
        with self.db._connect() as c:
            row=c.execute('SELECT * FROM wallet_pix_charges WHERE user_id=? AND id=?',(uid,oid)).fetchone()
            if not row: raise StoreError('Recarga não encontrada.')
            return dict(row)
    def list(self, uid):
        with self.db._connect() as c:
            return [dict(r) for r in c.execute('SELECT * FROM wallet_pix_charges WHERE user_id=? ORDER BY id DESC LIMIT 10',(uid,))]
    def confirm(self, uid, oid, response, *, report_new=False):
        d=response['data']
        with self.db._transaction() as c:
            r=c.execute('SELECT * FROM wallet_pix_charges WHERE user_id=? AND id=?',(uid,oid)).fetchone()
            if not r or not r['reference']: raise StoreError('Recarga não encontrada.')
            if r['status']=='credited': return 'credited'
            if r['status']!='pending': raise StoreError('Recarga em análise.')
            if (str(d['reference_id'])!=r['reference'] or d['currency']!='BRL' or Decimal(str(d['amount']))!=Decimal(r['cents'])/100):
                c.execute("UPDATE wallet_pix_charges SET status='review' WHERE id=?",(oid,))
                return 'review'
            if d['status']!='completed': return 'pending' if d['status']=='pending' else 'review'
            c.execute("INSERT INTO wallet_entries(user_id,amount_cents,mode,reference) VALUES(?,?,'brl',?)",(uid,r['cents'],'syncpay:'+r['reference']))
            c.execute("UPDATE wallet_pix_charges SET status='credited' WHERE id=?",(oid,))
            return 'credited_now' if report_new else 'credited'

    def pending_after(self, cursor=0, limit=20):
        with self.db._connect() as c:
            return [dict(r) for r in c.execute("SELECT id,user_id,reference,cents FROM wallet_pix_charges WHERE status='pending' AND reference IS NOT NULL AND id>? ORDER BY id LIMIT ?", (cursor,limit))]
