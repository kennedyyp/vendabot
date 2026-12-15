"""Hierarquia de categorias, sem alterar os IDs ou preços existentes."""
from database import StoreError

SEP = ' > '


class CategoryTree:
    def __init__(self, db):
        self.db = db
        with db._transaction() as c:
            c.execute('''CREATE TABLE IF NOT EXISTS category_tree (
                category_id INTEGER PRIMARY KEY REFERENCES categories(id),
                parent_id INTEGER REFERENCES categories(id),
                label TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
                CHECK(parent_id IS NULL OR parent_id != category_id))''')
            c.execute('CREATE INDEX IF NOT EXISTS category_tree_parent ON category_tree(parent_id)')

    @staticmethod
    def _all(c):
        return [dict(r) for r in c.execute('''SELECT c.id,c.name AS path,
            COALESCE(t.label,c.name) AS name,t.parent_id,
            COALESCE(t.description,'') AS description
            FROM categories c LEFT JOIN category_tree t ON t.category_id=c.id
            ORDER BY name COLLATE NOCASE,c.id''')]

    def get(self, cid):
        with self.db._connect() as c:
            return next((r for r in self._all(c) if r['id']==cid), None)

    @staticmethod
    def _validate_label(label):
        label = label.strip()
        if not 1 <= len(label) <= 80 or any(x in label for x in ('>', '\n', '\r', '|')):
            raise StoreError('Nome inválido. Use de 1 a 80 caracteres, sem > ou |.')
        return label

    @staticmethod
    def _validate_description(description):
        description = description.strip()
        if len(description) > 500:
            raise StoreError('A descrição deve ter até 500 caracteres.')
        return description

    def _create(self,c,parent_id,label,description=None,require_new=False):
        label=self._validate_label(label)
        if parent_id is not None:
            parent=c.execute('SELECT name FROM categories WHERE id=?',(parent_id,)).fetchone()
            if not parent:
                raise StoreError('Categoria superior não encontrada.')
            path=parent['name']+SEP+label
        else:
            path=label
        if len(path)>80:
            raise StoreError('O caminho completo deve ter até 80 caracteres. Use nomes mais curtos.')
        existing=c.execute('SELECT id FROM categories WHERE name=?',(path,)).fetchone()
        if existing:
            if require_new:
                raise StoreError('Categoria já existente. Use Gerenciar categorias para editar a descrição.')
            cid=existing['id']
            meta=c.execute('SELECT * FROM category_tree WHERE category_id=?',(cid,)).fetchone()
            if (meta['parent_id'] if meta else None)!=parent_id:
                raise StoreError('Já existe uma categoria antiga com este nome completo. Escolha outro nome.')
            if description is not None:
                c.execute('''INSERT INTO category_tree(category_id,parent_id,label,description) VALUES(?,?,?,?)
                    ON CONFLICT(category_id) DO UPDATE SET description=excluded.description''',
                    (cid,parent_id,label,self._validate_description(description)))
            return cid
        cid=c.execute('INSERT INTO categories(name) VALUES(?)',(path,)).lastrowid
        c.execute('INSERT INTO category_tree(category_id,parent_id,label,description) VALUES(?,?,?,?)',
                  (cid,parent_id,label,self._validate_description(description or '')))
        return cid

    def create(self,parent_id,label,description=''):
        with self.db._transaction() as c:
            cid=self._create(c,parent_id,label,description,require_new=True)
            return next(r for r in self._all(c) if r['id']==cid)

    def ensure_path(self,path):
        # Preserve exactly named legacy categories, including names with >.
        path=path.strip()
        with self.db._transaction() as c:
            found=c.execute('SELECT name FROM categories WHERE name=?',(path,)).fetchone()
            if found:
                return found['name']
            cid=None
            for label in path.split('>'):
                cid=self._create(c,cid,label)
            return c.execute('SELECT name FROM categories WHERE id=?',(cid,)).fetchone()['name']

    def describe(self,cid,description):
        description=self._validate_description(description)
        with self.db._transaction() as c:
            row=next((r for r in self._all(c) if r['id']==cid),None)
            if not row:
                raise StoreError('Categoria não encontrada.')
            c.execute('''INSERT INTO category_tree(category_id,parent_id,label,description) VALUES(?,?,?,?)
                ON CONFLICT(category_id) DO UPDATE SET description=excluded.description''',
                (cid,row['parent_id'],row['name'],description))

    def children(self,parent_id=None, *, mode=None, physical=False):
        with self.db._connect() as c:
            nodes=self._all(c)
            if mode is not None:
                # Exclude physical items in legacy Stars/DEMO mode and vice versa.
                if physical:
                    query='SELECT DISTINCT p.category_id FROM products p JOIN wallet_physical_products w ON w.product_id=p.id WHERE p.is_active=1'
                    active={r[0] for r in c.execute(query)}
                else:
                    query='''SELECT DISTINCT p.category_id FROM products p WHERE p.is_active=1 AND p.mode=?
                        AND NOT EXISTS(SELECT 1 FROM wallet_physical_products w WHERE w.product_id=p.id)'''
                    active={r[0] for r in c.execute(query,(mode,))}
                parents={r['id']:r['parent_id'] for r in nodes}
                visible=set(active)
                for cid in active:
                    seen={cid}
                    while parents.get(cid) is not None and parents[cid] not in seen:
                        cid=parents[cid]
                        seen.add(cid)
                        visible.add(cid)
                nodes=[r for r in nodes if r['id'] in visible]
            return [r for r in nodes if r['parent_id']==parent_id]

    def product_page(self,cid,mode,physical,offset,limit):
        # Query only products of this node, not its descendants.
        with self.db._connect() as c:
            if physical:
                sql='''SELECT p.*,w.stock AS stock_count FROM products p
                    JOIN wallet_physical_products w ON w.product_id=p.id
                    WHERE p.category_id=? AND p.is_active=1 ORDER BY p.id DESC LIMIT ? OFFSET ?'''
                args=(cid,limit,offset)
            else:
                sql='''SELECT p.*, (SELECT COUNT(*) FROM stock_items s WHERE s.product_id=p.id AND s.status='available') AS stock_count
                    FROM products p WHERE p.category_id=? AND p.is_active=1 AND p.mode=?
                    AND NOT EXISTS(SELECT 1 FROM wallet_physical_products w WHERE w.product_id=p.id)
                    ORDER BY p.id DESC LIMIT ? OFFSET ?'''
                args=(cid,mode,limit,offset)
            return [dict(r) for r in c.execute(sql,args)]
