"""Carteira demonstrativa independente de pagamentos reais."""
from database import StoreError


def format_brl(cents):
    sign = '-' if cents < 0 else ''
    cents = abs(cents)
    return sign + 'R$ ' + f'{cents // 100:,}'.replace(',', '.') + f',{cents % 100:02d}'


class Wallet:
    def __init__(self, database):
        self.db = database

    def initialize(self):
        with self.db._transaction() as c:
            c.execute('''CREATE TABLE IF NOT EXISTS wallet_entries (
                id INTEGER PRIMARY KEY,
                user_id INTEGER NOT NULL REFERENCES users(telegram_id),
                amount_cents INTEGER NOT NULL CHECK(amount_cents != 0),
                mode TEXT NOT NULL CHECK(mode IN ('demo','brl')),
                reference TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            )''')
            c.execute('CREATE INDEX IF NOT EXISTS wallet_user_mode ON wallet_entries(user_id,mode,id)')

    def balance(self, user_id, mode='demo'):
        self.initialize()
        with self.db._connect() as c:
            return c.execute('SELECT COALESCE(SUM(amount_cents),0) FROM wallet_entries WHERE user_id=? AND mode=?', (user_id,mode)).fetchone()[0]

    def demo_credit(self, user_id, cents, reference):
        if type(cents) is not int or cents not in (500,1000,2500,5000):
            raise StoreError('Valor de demonstração inválido.')
        self.initialize()
        with self.db._transaction() as c:
            c.execute('INSERT INTO wallet_entries(user_id,amount_cents,mode,reference) VALUES(?,?,?,?) ON CONFLICT(reference) DO NOTHING', (user_id,cents,'demo','demo:'+reference))
            return c.execute("SELECT COALESCE(SUM(amount_cents),0) FROM wallet_entries WHERE user_id=? AND mode='demo'", (user_id,)).fetchone()[0]

    def history(self, user_id, mode='demo'):
        self.initialize()
        with self.db._connect() as c:
            return [dict(r) for r in c.execute('SELECT amount_cents,created_at FROM wallet_entries WHERE user_id=? AND mode=? ORDER BY id DESC LIMIT 10',(user_id,mode))]
