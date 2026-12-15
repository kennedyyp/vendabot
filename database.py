"""SQLite transacional. Uma conexão curta por operação, executada fora do event loop."""
from __future__ import annotations

import asyncio
import hashlib
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator


class StoreError(Exception):
    """Regra de negócio; a mensagem pode ser exibida ao usuário."""


class Database:
    def __init__(self, path: str | Path):
        self.path = Path(path)

    async def run(self, method: str, *args, **kwargs):
        return await asyncio.to_thread(getattr(self, method), *args, **kwargs)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        connection = sqlite3.connect(self.path, timeout=3)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        connection.execute("PRAGMA busy_timeout = 3000")
        try:
            yield connection
        finally:
            connection.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        with self._connect() as connection:
            try:
                connection.execute("BEGIN IMMEDIATE")
                yield connection
                connection.commit()
            except Exception:
                connection.rollback()
                raise

    def initialize(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with self._connect() as c:
            # Não alterar silenciosamente um banco de outra versão.
            existing = c.execute("PRAGMA table_info(orders)").fetchall()
            if existing and "invoice_payload" not in {r["name"] for r in existing}:
                raise StoreError("Banco de versão anterior incompatível. Preserve o backup e configure outro DATABASE_PATH.")
            c.execute("PRAGMA journal_mode = WAL")
            c.executescript("""
            CREATE TABLE IF NOT EXISTS users (
                telegram_id INTEGER PRIMARY KEY CHECK(telegram_id > 0),
                username TEXT, first_name TEXT NOT NULL DEFAULT '',
                is_reseller INTEGER NOT NULL DEFAULT 0 CHECK(is_reseller IN (0,1)),
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS categories (
                id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE
            );
            CREATE TABLE IF NOT EXISTS products (
                id INTEGER PRIMARY KEY, category_id INTEGER NOT NULL REFERENCES categories(id),
                name TEXT NOT NULL, description TEXT NOT NULL,
                price_stars INTEGER NOT NULL CHECK(price_stars BETWEEN 1 AND 100000),
                reseller_price_stars INTEGER NOT NULL CHECK(reseller_price_stars BETWEEN 1 AND 100000),
                mode TEXT NOT NULL CHECK(mode IN ('stars','demo')),
                is_active INTEGER NOT NULL DEFAULT 1 CHECK(is_active IN (0,1)),
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS orders (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(telegram_id),
                product_id INTEGER NOT NULL REFERENCES products(id), product_name TEXT NOT NULL,
                stock_item_id INTEGER UNIQUE REFERENCES stock_items(id),
                total_stars INTEGER NOT NULL CHECK(total_stars > 0),
                mode TEXT NOT NULL CHECK(mode IN ('stars','demo')),
                invoice_payload TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL CHECK(status IN ('pending','checkout','paid','cancelled','expired','refunded')),
                checkout_query_id TEXT UNIQUE,
                expires_at INTEGER NOT NULL, delivered_at INTEGER,
                delivery_lease_until INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS stock_items (
                id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL REFERENCES products(id),
                content TEXT NOT NULL, content_hash TEXT NOT NULL UNIQUE,
                status TEXT NOT NULL CHECK(status IN ('available','reserved','delivered')),
                order_id INTEGER UNIQUE REFERENCES orders(id),
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                CHECK((status = 'available' AND order_id IS NULL) OR
                      (status IN ('reserved','delivered') AND order_id IS NOT NULL))
            );
            CREATE TABLE IF NOT EXISTS payments (
                id INTEGER PRIMARY KEY, order_id INTEGER REFERENCES orders(id),
                user_id INTEGER NOT NULL, invoice_payload TEXT NOT NULL,
                telegram_payment_charge_id TEXT NOT NULL UNIQUE,
                provider_payment_charge_id TEXT,
                currency TEXT NOT NULL, total_amount INTEGER NOT NULL,
                mode TEXT NOT NULL CHECK(mode IN ('stars','demo')),
                status TEXT NOT NULL CHECK(status IN ('confirmed','review','refund_pending','refunded')),
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                refunded_at TEXT
            );
            CREATE TABLE IF NOT EXISTS reseller_requests (
                id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL REFERENCES users(telegram_id),
                message TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'pending'
                    CHECK(status IN ('pending','approved','rejected')),
                reviewed_by INTEGER, reviewed_at TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE INDEX IF NOT EXISTS idx_stock ON stock_items(product_id,status);
            CREATE INDEX IF NOT EXISTS idx_orders_user ON orders(user_id,id DESC);
            CREATE INDEX IF NOT EXISTS idx_products ON products(mode,category_id,is_active);
            CREATE UNIQUE INDEX IF NOT EXISTS one_open_order
                ON orders(user_id,product_id) WHERE status IN ('pending','checkout');
            CREATE UNIQUE INDEX IF NOT EXISTS one_confirmed_payment
                ON payments(order_id) WHERE status = 'confirmed';
            CREATE UNIQUE INDEX IF NOT EXISTS one_reseller_request
                ON reseller_requests(user_id) WHERE status = 'pending';
            PRAGMA user_version = 1;
            """)
        self.path.chmod(0o600)
        self.get_or_create_category("Geral")

    @staticmethod
    def _dict(row):
        return dict(row) if row else None

    @staticmethod
    def _mode(mode: str):
        if mode not in {"stars", "demo"}:
            raise StoreError("Modo inválido.")

    def upsert_user(self, telegram_id: int, username: str | None, first_name: str):
        with self._transaction() as c:
            c.execute("""INSERT INTO users(telegram_id,username,first_name) VALUES(?,?,?)
                ON CONFLICT(telegram_id) DO UPDATE SET username=excluded.username,first_name=excluded.first_name""",
                (telegram_id, username, first_name[:128]))

    def get_user(self, telegram_id: int):
        with self._connect() as c:
            return self._dict(c.execute("SELECT * FROM users WHERE telegram_id=?", (telegram_id,)).fetchone())

    def customer_summary(self, telegram_id: int):
        with self._connect() as c:
            return dict(c.execute("""SELECT COUNT(*) AS orders,
                COALESCE(SUM(CASE WHEN status='paid' THEN 1 ELSE 0 END),0) AS paid,
                COALESCE(SUM(CASE WHEN status IN ('pending','checkout') THEN 1 ELSE 0 END),0) AS open
                FROM orders WHERE user_id=?""", (telegram_id,)).fetchone())

    def set_reseller(self, telegram_id: int, enabled: bool):
        with self._transaction() as c:
            if not c.execute("UPDATE users SET is_reseller=? WHERE telegram_id=?", (int(enabled),telegram_id)).rowcount:
                raise StoreError("Usuário não encontrado.")

    def get_or_create_category(self, name: str) -> int:
        name = name.strip()
        if not 1 <= len(name) <= 80:
            raise StoreError("A categoria deve ter entre 1 e 80 caracteres.")
        with self._transaction() as c:
            c.execute("INSERT INTO categories(name) VALUES(?) ON CONFLICT(name) DO NOTHING", (name,))
            return c.execute("SELECT id FROM categories WHERE name=?", (name,)).fetchone()[0]

    def list_categories(self, mode: str = "stars"):
        with self._connect() as c:
            return [dict(r) for r in c.execute("""SELECT c.*,COUNT(p.id) AS product_count FROM categories c
                JOIN products p ON p.category_id=c.id AND p.is_active=1 AND p.mode=?
                GROUP BY c.id ORDER BY c.name""", (mode,))]

    def list_products(self, category_id: int | None = None, active_only: bool = True,
                      mode: str | None = None, offset: int = 0, limit: int = 10, search: str = ""):
        clauses, params = [], []
        if active_only:
            clauses.append("p.is_active=1")
        if category_id is not None:
            clauses.append("p.category_id=?")
            params.append(category_id)
        if mode is not None:
            clauses.append("p.mode=?")
            params.append(mode)
        if search:
            clauses.append("(p.name LIKE ? OR p.description LIKE ? OR c.name LIKE ?)")
            params.extend([f"%{search[:80]}%"]*3)
        where = "WHERE " + " AND ".join(clauses) if clauses else ""
        with self._connect() as c:
            return [dict(r) for r in c.execute(f"""SELECT p.*,c.name AS category_name,
                (SELECT COUNT(*) FROM stock_items s WHERE s.product_id=p.id AND s.status='available') AS stock_count
                FROM products p JOIN categories c ON c.id=p.category_id {where}
                ORDER BY p.id DESC LIMIT ? OFFSET ?""", (*params, limit, offset))]

    def get_product(self, product_id: int):
        with self._connect() as c:
            return self._dict(c.execute("""SELECT p.*,c.name AS category_name,
                (SELECT COUNT(*) FROM stock_items s WHERE s.product_id=p.id AND s.status='available') AS stock_count
                FROM products p JOIN categories c ON c.id=p.category_id WHERE p.id=?""", (product_id,)).fetchone())

    @staticmethod
    def _price(value):
        try:
            price = int(value)
        except (ValueError, TypeError) as exc:
            raise StoreError("Informe um preço inteiro de 1 a 100.000 Stars.") from exc
        if not 1 <= price <= 100000:
            raise StoreError("Informe um preço inteiro de 1 a 100.000 Stars.")
        return price

    def create_product(self, category_name, name, description, price_stars, reseller_price_stars, mode="stars"):
        self._mode(mode)
        name, description = name.strip(), description.strip()
        if not 1 <= len(name) <= 100 or len(description) > 1000:
            raise StoreError("Nome: 1 a 100 caracteres; descrição: até 1.000 caracteres.")
        price, reseller = self._price(price_stars), self._price(reseller_price_stars)
        category_id = self.get_or_create_category(category_name)
        with self._transaction() as c:
            return c.execute("""INSERT INTO products(category_id,name,description,price_stars,reseller_price_stars,mode)
                VALUES(?,?,?,?,?,?)""", (category_id,name,description,price,reseller,mode)).lastrowid

    def update_product(self, product_id, field, value):
        if field not in {"name","description","price_stars","reseller_price_stars","category_id","is_active"}:
            raise StoreError("Campo inválido.")
        if field in {"price_stars","reseller_price_stars"}:
            value = self._price(value)
        elif field == "category_id":
            value = self.get_or_create_category(value)
        elif field == "is_active":
            if value not in {0,1}:
                raise StoreError("Status inválido.")
        else:
            value = value.strip()
            if (field == "name" and not 1 <= len(value) <= 100) or len(value) > 1000:
                raise StoreError("Texto fora do limite permitido.")
        with self._transaction() as c:
            # O identificador é interpolado exclusivamente após a lista de campos permitidos.
            if not c.execute(f"UPDATE products SET {field}=? WHERE id=?", (value,product_id)).rowcount:
                raise StoreError("Produto não encontrado.")

    def deactivate_product(self, product_id):
        self.update_product(product_id, "is_active", 0)

    def add_stock(self, product_id, items):
        items = [s.strip() for s in items if s.strip()]
        # O Telegram mede posições de texto em UTF-16; símbolos fora do BMP
        # ocupam duas unidades. Reservar espaço para o cabeçalho da entrega.
        if not items or len(items) > 100 or any(len(s.encode("utf-16-le"))//2 > 3000 for s in items):
            raise StoreError("Envie de 1 a 100 unidades, até 3.000 caracteres por unidade.")
        with self._transaction() as c:
            if not c.execute("SELECT id FROM products WHERE id=?", (product_id,)).fetchone():
                raise StoreError("Produto não encontrado.")
            try:
                c.executemany("INSERT INTO stock_items(product_id,content,content_hash,status) VALUES(?,?,?,'available')",
                    [(product_id,s,hashlib.sha256(s.encode()).hexdigest()) for s in items])
            except sqlite3.IntegrityError as exc:
                raise StoreError("Há conteúdo repetido neste lote ou já cadastrado. Nenhuma unidade foi adicionada.") from exc
        return len(items)

    def get_inventory_count(self, product_id):
        with self._connect() as c:
            return c.execute("SELECT COUNT(*) FROM stock_items WHERE product_id=? AND status='available'", (product_id,)).fetchone()[0]

    @staticmethod
    def _release(c, order_id, status):
        c.execute("UPDATE stock_items SET status='available',order_id=NULL WHERE order_id=? AND status='reserved'", (order_id,))
        c.execute("UPDATE orders SET stock_item_id=NULL,status=?,updated_at=datetime('now') WHERE id=?", (status,order_id))

    def _expire(self, c):
        for r in c.execute("SELECT id FROM orders WHERE status='pending' AND expires_at<=?", (int(time.time()),)).fetchall():
            self._release(c, r["id"], "expired")

    def expire_orders(self):
        with self._transaction() as c:
            self._expire(c)

    def create_order(self, user_id, product_id, mode="stars"):
        self._mode(mode)
        with self._transaction() as c:
            self._expire(c)
            product = c.execute("SELECT * FROM products WHERE id=? AND is_active=1 AND mode=?", (product_id,mode)).fetchone()
            user = c.execute("SELECT * FROM users WHERE telegram_id=?", (user_id,)).fetchone()
            if not user or not product:
                raise StoreError("Produto indisponível neste modo ou usuário não cadastrado.")
            existing = c.execute("SELECT * FROM orders WHERE user_id=? AND product_id=? AND status IN ('pending','checkout')", (user_id,product_id)).fetchone()
            if existing:
                return dict(existing)
            if c.execute("SELECT COUNT(*) FROM orders WHERE user_id=? AND status IN ('pending','checkout')", (user_id,)).fetchone()[0] >= 5:
                raise StoreError("Você já tem 5 pedidos abertos. Conclua ou cancele os pedidos pendentes.")
            stock = c.execute("SELECT id FROM stock_items WHERE product_id=? AND status='available' ORDER BY id LIMIT 1", (product_id,)).fetchone()
            if not stock:
                raise StoreError("Produto sem estoque.")
            price = product["reseller_price_stars"] if user["is_reseller"] else product["price_stars"]
            oid = c.execute("""INSERT INTO orders(user_id,product_id,product_name,total_stars,mode,invoice_payload,status,expires_at)
                VALUES(?,?,?,?,?,?,'pending',?)""", (user_id,product_id,product["name"],price,mode,secrets.token_urlsafe(24),int(time.time())+900)).lastrowid
            c.execute("UPDATE stock_items SET status='reserved',order_id=? WHERE id=?", (oid,stock["id"]))
            c.execute("UPDATE orders SET stock_item_id=? WHERE id=?", (stock["id"],oid))
            return dict(c.execute("SELECT * FROM orders WHERE id=?", (oid,)).fetchone())

    def get_order(self, order_id):
        with self._connect() as c:
            return self._dict(c.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone())

    def get_order_by_payload(self, payload):
        with self._connect() as c:
            return self._dict(c.execute("SELECT * FROM orders WHERE invoice_payload=?", (payload,)).fetchone())

    def validate_checkout(self, order_id, user_id, currency, total_amount, query_id):
        """Aprovação persiste a reserva antes de responder ao Telegram. Nunca expira checkout."""
        with self._transaction() as c:
            self._expire(c)
            row = c.execute("""SELECT o.*,p.is_active,s.status AS stock_status,s.order_id AS stock_order_id
                FROM orders o JOIN products p ON p.id=o.product_id
                LEFT JOIN stock_items s ON s.id=o.stock_item_id WHERE o.id=?""", (order_id,)).fetchone()
            valid = bool(row and row["status"] in {"pending","checkout"} and row["mode"] == "stars"
                and row["user_id"] == user_id and row["total_stars"] == total_amount and currency == "XTR"
                and row["is_active"] and row["stock_status"] == "reserved" and row["stock_order_id"] == order_id
                and (row["checkout_query_id"] is None or row["checkout_query_id"] == query_id))
            if valid:
                c.execute("UPDATE orders SET status='checkout',checkout_query_id=?,updated_at=datetime('now') WHERE id=?", (query_id,order_id))
            return valid

    def complete_payment(self, order_id, user_id, currency, total_amount, telegram_charge_id,
                         provider_charge_id=None, mode="stars", payload=None):
        """Só o handler successful_payment chama mode=stars. DEMO é um fluxo explícito separado."""
        self._mode(mode)
        if not telegram_charge_id:
            raise StoreError("Identificador de pagamento ausente.")
        with self._transaction() as c:
            order = c.execute("SELECT * FROM orders WHERE id=?", (order_id,)).fetchone()
            actual_payload = payload if payload is not None else (order["invoice_payload"] if order else "")
            previous = c.execute("SELECT * FROM payments WHERE telegram_payment_charge_id=?", (telegram_charge_id,)).fetchone()
            if previous:
                if (previous["user_id"],previous["invoice_payload"],previous["currency"],previous["total_amount"],previous["mode"]) != (user_id,actual_payload,currency,total_amount,mode):
                    raise StoreError("Identificador de pagamento conflitante. Procure /paysupport.")
                return None
            stock = c.execute("SELECT * FROM stock_items WHERE order_id=? AND status='reserved'", (order_id,)).fetchone()
            valid = bool(order and order["user_id"] == user_id and order["mode"] == mode
                and order["total_stars"] == total_amount and order["invoice_payload"] == actual_payload
                and order["status"] == ("checkout" if mode == "stars" else "pending")
                and stock and stock["id"] == order["stock_item_id"] and currency == ("XTR" if mode == "stars" else "DEMO")
                and (mode == "stars" or order["expires_at"] > int(time.time())))
            if mode == "demo" and not valid:
                raise StoreError("Pedido de demonstração inválido, expirado ou já processado.")
            pid = c.execute("""INSERT INTO payments(order_id,user_id,invoice_payload,telegram_payment_charge_id,
                provider_payment_charge_id,currency,total_amount,mode,status) VALUES(?,?,?,?,?,?,?,?,?)""",
                (order["id"] if order else None,user_id,actual_payload,telegram_charge_id,provider_charge_id,
                 currency,total_amount,mode,"confirmed" if valid else "review")).lastrowid
            if not valid:
                return {"review": True,"payment_id": pid,"order_id": order_id}
            c.execute("UPDATE orders SET status='paid',updated_at=datetime('now') WHERE id=?", (order_id,))
            c.execute("UPDATE stock_items SET status='delivered' WHERE id=?", (stock["id"],))
            return {"order_id":order_id,"product_name":order["product_name"],"content":stock["content"],
                    "mode":mode,"total_stars":total_amount,"payment_id":pid}

    def cancel_order(self, order_id, user_id):
        with self._transaction() as c:
            row = c.execute("SELECT * FROM orders WHERE id=? AND user_id=?", (order_id,user_id)).fetchone()
            if not row or row["status"] != "pending":
                return False
            self._release(c,order_id,"cancelled")
            return True

    def list_orders(self, user_id=None, limit=10, offset=0):
        with self._connect() as c:
            where = "WHERE user_id=?" if user_id is not None else ""
            params = (user_id,limit,offset) if user_id is not None else (limit,offset)
            return [dict(r) for r in c.execute(f"SELECT * FROM orders {where} ORDER BY id DESC LIMIT ? OFFSET ?", params)]

    def get_delivery(self, order_id, user_id):
        with self._connect() as c:
            return self._dict(c.execute("""SELECT o.*,s.content FROM orders o
                JOIN stock_items s ON s.id=o.stock_item_id AND s.order_id=o.id AND s.status='delivered'
                JOIN payments pay ON pay.order_id=o.id AND pay.status='confirmed'
                WHERE o.id=? AND o.user_id=? AND o.status='paid'""", (order_id,user_id)).fetchone())

    def claim_delivery(self):
        with self._transaction() as c:
            row = c.execute("""SELECT o.*,s.content FROM orders o
                JOIN stock_items s ON s.id=o.stock_item_id AND s.order_id=o.id
                JOIN payments pay ON pay.order_id=o.id AND pay.status='confirmed'
                WHERE o.status='paid' AND o.delivered_at IS NULL AND o.delivery_lease_until<? ORDER BY o.id LIMIT 1""",
                (int(time.time()),)).fetchone()
            if not row:
                return None
            c.execute("UPDATE orders SET delivery_lease_until=? WHERE id=?", (int(time.time())+120,row["id"]))
            return dict(row)

    def finish_delivery(self, order_id):
        with self._transaction() as c:
            c.execute("UPDATE orders SET delivered_at=?,delivery_lease_until=0 WHERE id=?", (int(time.time()),order_id))

    def retry_delivery_later(self, order_id, seconds=60):
        with self._transaction() as c:
            c.execute("UPDATE orders SET delivery_lease_until=? WHERE id=?", (int(time.time())+seconds,order_id))

    def add_reseller_request(self, user_id, message):
        with self._transaction() as c:
            user = c.execute("SELECT * FROM users WHERE telegram_id=?", (user_id,)).fetchone()
            if not user or user["is_reseller"]:
                raise StoreError("Você já é revendedor ou precisa iniciar o bot.")
            if c.execute("SELECT id FROM reseller_requests WHERE user_id=? AND status='pending'", (user_id,)).fetchone():
                raise StoreError("Sua solicitação já aguarda análise.")
            if not 3 <= len(message.strip()) <= 500:
                raise StoreError("Escreva de 3 a 500 caracteres.")
            return c.execute("INSERT INTO reseller_requests(user_id,message) VALUES(?,?)", (user_id,message.strip())).lastrowid

    def list_reseller_requests(self, status="pending", offset=0, limit=10):
        with self._connect() as c:
            return [dict(r) for r in c.execute("""SELECT r.*,u.first_name,u.username FROM reseller_requests r
                JOIN users u ON u.telegram_id=r.user_id WHERE r.status=? ORDER BY r.id LIMIT ? OFFSET ?""", (status,limit,offset))]

    def get_reseller_request(self, request_id):
        with self._connect() as c:
            return self._dict(c.execute("""SELECT r.*,u.first_name,u.username FROM reseller_requests r
                JOIN users u ON u.telegram_id=r.user_id WHERE r.id=?""", (request_id,)).fetchone())

    def review_reseller_request(self, request_id, approve, admin_id=None):
        with self._transaction() as c:
            row = c.execute("SELECT * FROM reseller_requests WHERE id=? AND status='pending'", (request_id,)).fetchone()
            if not row:
                raise StoreError("Solicitação já analisada ou inexistente.")
            c.execute("UPDATE reseller_requests SET status=?,reviewed_by=?,reviewed_at=datetime('now') WHERE id=?",
                      ("approved" if approve else "rejected",admin_id,request_id))
            if approve:
                c.execute("UPDATE users SET is_reseller=1 WHERE telegram_id=?", (row["user_id"],))
            return row["user_id"]

    def list_users(self, limit=10, offset=0):
        with self._connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM users ORDER BY telegram_id LIMIT ? OFFSET ?", (limit,offset))]

    def get_payment(self, payment_id):
        with self._connect() as c:
            return self._dict(c.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone())

    def list_payments(self, limit=10, offset=0):
        with self._connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM payments ORDER BY id DESC LIMIT ? OFFSET ?", (limit,offset))]

    def request_refund(self, payment_id):
        with self._transaction() as c:
            row = c.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
            if not row or row["mode"] != "stars" or row["currency"] != "XTR":
                raise StoreError("Somente pagamentos reais em Stars podem ser reembolsados.")
            if row["status"] == "refunded":
                raise StoreError("Pagamento já reembolsado.")
            if row["order_id"] is not None:
                delivery = c.execute("SELECT delivered_at,delivery_lease_until FROM orders WHERE id=?", (row["order_id"],)).fetchone()
                if delivery and not delivery["delivered_at"] and delivery["delivery_lease_until"] > int(time.time()):
                    raise StoreError("Há uma tentativa de entrega em andamento. Aguarde alguns minutos e tente novamente.")
            c.execute("UPDATE payments SET status='refund_pending' WHERE id=?", (payment_id,))

    def pending_refunds(self):
        with self._connect() as c:
            return [dict(r) for r in c.execute("SELECT * FROM payments WHERE status='refund_pending' LIMIT 10")]

    def finish_refund(self, payment_id):
        with self._transaction() as c:
            pay = c.execute("SELECT * FROM payments WHERE id=?", (payment_id,)).fetchone()
            if not pay:
                raise StoreError("Pagamento não encontrado.")
            c.execute("UPDATE payments SET status='refunded',refunded_at=datetime('now') WHERE id=?", (payment_id,))
            if pay["order_id"] is not None:
                # Uma cobrança extra não pode invalidar a entrega de uma cobrança legítima.
                other = c.execute("SELECT id FROM payments WHERE order_id=? AND status='confirmed' AND id<>?", (pay["order_id"],payment_id)).fetchone()
                if not other:
                    row = c.execute("SELECT * FROM orders WHERE id=?", (pay["order_id"],)).fetchone()
                    if row and row["user_id"] == pay["user_id"]:
                        # Não recolocar unidades no estoque, mesmo quando a entrega falhou.
                        c.execute("UPDATE orders SET status='refunded',updated_at=datetime('now') WHERE id=?", (row["id"],))
                        c.execute("UPDATE stock_items SET status='delivered' WHERE order_id=?", (row["id"],))

    def record_refunded_event(self, charge_id, user_id, payload, amount, currency):
        with self._connect() as c:
            row = c.execute("""SELECT id FROM payments WHERE telegram_payment_charge_id=? AND user_id=?
                AND invoice_payload=? AND total_amount=? AND currency=? AND mode='stars'""", (charge_id,user_id,payload,amount,currency)).fetchone()
        if row:
            self.finish_refund(row["id"])

    def revenue_summary(self):
        with self._connect() as c:
            return dict(c.execute("""SELECT
                COALESCE(SUM(CASE WHEN mode='stars' AND status='confirmed' THEN total_amount ELSE 0 END),0) AS stars,
                COALESCE(SUM(CASE WHEN mode='demo' AND status='confirmed' THEN total_amount ELSE 0 END),0) AS demo,
                COALESCE(SUM(CASE WHEN mode='stars' AND status='refunded' THEN total_amount ELSE 0 END),0) AS refunded,
                SUM(CASE WHEN status='review' THEN 1 ELSE 0 END) AS review,
                COUNT(*) AS payments FROM payments""").fetchone())
