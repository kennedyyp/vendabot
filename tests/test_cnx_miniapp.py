import hashlib,hmac,json,sqlite3,unittest
from contextlib import contextmanager
from urllib.parse import urlencode
from services.webapp import validate_init_data,snapshot,create_webapp
from aiohttp.test_utils import AioHTTPTestCase
from types import SimpleNamespace

TOKEN="123:fake"
def signed(uid=123,auth_date=1000):
    fields={"user":json.dumps({"id":uid,"first_name":"Teste"}),"auth_date":str(auth_date)}
    key=hmac.new(b"WebAppData",TOKEN.encode(),hashlib.sha256).digest()
    fields["hash"]=hmac.new(key,"\n".join(f"{k}={v}" for k,v in sorted(fields.items())).encode(),hashlib.sha256).hexdigest()
    return urlencode(fields)

class FakeDB:
    def __init__(self):
        self.c=sqlite3.connect(":memory:")
        self.c.row_factory=sqlite3.Row
        self.c.executescript("""
          CREATE TABLE users(telegram_id,first_name,is_reseller);
          INSERT INTO users VALUES(123,'A',1),(456,'B',0);
          CREATE TABLE wallet_entries(user_id,mode,amount_cents);
          INSERT INTO wallet_entries VALUES(123,'brl',3000),(123,'brl',-500),(456,'brl',8000),(123,'demo',5000);
          CREATE TABLE categories(id,name);
          INSERT INTO categories VALUES(1,'Root'),(2,'Root > Child'),(3,'Hidden');
          CREATE TABLE category_tree(category_id,label,parent_id,description);
          INSERT INTO category_tree VALUES(2,'Child',1,'Desc');
          CREATE TABLE products(id,category_id,name,description,is_active);
          INSERT INTO products VALUES(1,2,'Example','Desc',1),(2,3,'Inactive','Desc',0),(3,3,'Digital','Desc',1);
          CREATE TABLE wallet_physical_products(product_id,stock,normal,reseller);
          INSERT INTO wallet_physical_products VALUES(1,4,2000,1500),(2,2,1000,900);
          CREATE TABLE wallet_physical_orders(id,user_id,product_name,cents,fulfilled,created_at);
          INSERT INTO wallet_physical_orders VALUES(1,123,'Example',500,1,'2026-01-01'),(2,456,'Other',2000,0,'2026-01-01');
        """)
    @contextmanager
    def _connect(self):
        try: yield self.c
        finally: self.c.rollback()

class TestMiniApp(unittest.TestCase):
    def test_signature(self):
        self.assertEqual(validate_init_data(signed(),TOKEN,1000)["id"],123)
        for raw in (signed().replace("123","456"),signed()+"&auth_date=1000"):
            with self.assertRaises(ValueError): validate_init_data(raw,TOKEN,1000)
        with self.assertRaises(ValueError): validate_init_data(signed(auth_date=1),TOKEN,5000)
    def test_data_isolation(self):
        db=FakeDB()
        a=snapshot(db,123); b=snapshot(db,456)
        self.assertEqual(a["balance"],2500)
        self.assertEqual(b["balance"],8000)
        self.assertEqual([p["cents"] for p in a["products"]],[1500])
        self.assertEqual([p["cents"] for p in b["products"]],[2000])
        self.assertEqual({c["id"] for c in a["categories"]},{1,2})
        self.assertEqual([o["id"] for o in a["orders"]],[1])
        self.assertEqual([o["id"] for o in b["orders"]],[2])
        db.c.close()

class TestPreview(AioHTTPTestCase):
    async def get_application(self): return create_webapp(None,None,None,preview=True)
    async def test_preview(self):
        self.assertEqual((await self.client.get("/")).status,200)
        self.assertTrue((await (await self.client.get("/api/store")).json())["preview"])
        self.assertEqual((await self.client.post("/api/store")).status,405)

class TestPrivate(AioHTTPTestCase):
    async def get_application(self):
        return create_webapp(None,SimpleNamespace(webapp_url="https://example.org",bot_token=TOKEN),None)
    async def test_auth(self):
        for headers in ({},{"Authorization":"tma fake"}):
            self.assertEqual((await self.client.get("/api/store",headers=headers)).status,401)
