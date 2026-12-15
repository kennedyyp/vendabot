"""Migração aditiva do VendaBot: catálogo físico e pedidos Pix separados."""
import argparse
import sqlite3
from pathlib import Path

SCHEMA = (
    """CREATE TABLE IF NOT EXISTS pix_products (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
        price_cents INTEGER NOT NULL CHECK(price_cents > 0),
        reseller_price_cents INTEGER NOT NULL CHECK(reseller_price_cents > 0),
        stock INTEGER NOT NULL DEFAULT 0 CHECK(stock >= 0),
        active INTEGER NOT NULL DEFAULT 1 CHECK(active IN (0,1)),
        created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""",
    """CREATE TABLE IF NOT EXISTS pix_orders (
        id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(telegram_id),
        product_id INTEGER NOT NULL REFERENCES pix_products(id),
        product_name TEXT NOT NULL, amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
        request_id TEXT NOT NULL UNIQUE,
        status TEXT NOT NULL DEFAULT 'creating' CHECK(status IN ('creating','pending','paid','review','cancelled','expired','refunded')),
        created_at TEXT NOT NULL DEFAULT (datetime('now')), paid_at TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS pix_charges (
        id INTEGER PRIMARY KEY, order_id INTEGER NOT NULL UNIQUE REFERENCES pix_orders(id),
        reference_id TEXT NOT NULL UNIQUE, pix_code TEXT NOT NULL,
        currency TEXT NOT NULL DEFAULT 'BRL' CHECK(currency='BRL'),
        amount_cents INTEGER NOT NULL CHECK(amount_cents > 0),
        gateway_status TEXT NOT NULL DEFAULT 'pending',
        verified_at TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""",
    "CREATE INDEX IF NOT EXISTS idx_pix_orders_user ON pix_orders(user_id,id DESC)",
    "CREATE INDEX IF NOT EXISTS idx_pix_orders_status ON pix_orders(status)",
    """CREATE TABLE IF NOT EXISTS vendabot_migrations (
        name TEXT PRIMARY KEY, applied_at TEXT NOT NULL DEFAULT (datetime('now'))
    )""",
)


def migrate(path: Path):
    if not path.is_file():
        raise RuntimeError('Banco existente não encontrado; nenhum banco será criado.')
    with sqlite3.connect(path.resolve().as_uri() + '?mode=rw', uri=True, timeout=10) as c:
        c.execute('PRAGMA foreign_keys=ON')
        c.execute('BEGIN IMMEDIATE')
        for table in ('users','products','orders','payments','stock_items'):
            if not c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)).fetchone():
                raise RuntimeError(f'Banco incompatível: tabela {table} ausente.')
        for sql in SCHEMA:
            c.execute(sql)
        c.execute("INSERT OR IGNORE INTO vendabot_migrations(name) VALUES ('pix_physical_v1')")
        if c.execute('PRAGMA foreign_key_check').fetchone():
            raise RuntimeError('Falha de integridade referencial; migração revertida.')
        if c.execute('PRAGMA quick_check').fetchone()[0] != 'ok':
            raise RuntimeError('Falha de integridade do SQLite; migração revertida.')
        c.commit()


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('database', type=Path)
    args = parser.parse_args()
    try:
        migrate(args.database)
    except (RuntimeError, sqlite3.Error) as exc:
        parser.exit(1, f'[ERRO] {exc}\n')
    print('[OK] Migração Pix aplicada. Tabelas originais preservadas.')
