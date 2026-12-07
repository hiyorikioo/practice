import sqlite3
import zipfile
import xml.etree.ElementTree as ET
import os
import re
import sys
from datetime import datetime

NS = {'a': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'}
DB_PATH = 'shop.db'
DATA_DIR = '.'

def col_to_idx(col: str) -> int:
    idx = 0
    for ch in col:
        idx = idx * 26 + (ord(ch) - ord('A') + 1)
    return idx - 1

def read_xlsx(path: str):
    with zipfile.ZipFile(path) as z:
        shared = []
        if 'xl/sharedStrings.xml' in z.namelist():
            root = ET.fromstring(z.read('xl/sharedStrings.xml'))
            for si in root.findall('a:si', NS):
                text = ''.join(t.text or '' for t in si.iter('{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t'))
                shared.append(text)

        wb = ET.fromstring(z.read('xl/workbook.xml'))
        sheets = wb.findall('.//a:sheet', NS)
        if not sheets: return []

        rels = ET.fromstring(z.read('xl/_rels/workbook.xml.rels'))
        rel_map = {r.get('Id'): r.get('Target') for r in rels}

        first_sheet_rid = sheets[0].get('{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id')
        target = rel_map.get(first_sheet_rid)
        if target is None: return []

        if not target.startswith('xl/'):
            target = 'xl/' + target.lstrip('/')

        root = ET.fromstring(z.read(target))
        rows = []
        for row in root.findall('.//a:sheetData/a:row', NS):
            cells = {}
            for c in row.findall('a:c', NS):
                ref = c.get('r', '')
                m = re.match(r'[A-Z]+', ref)
                if not m: continue
                idx = col_to_idx(m.group())
                t = c.get('t')
                v = c.find('a:v', NS)
                if v is None: val = ''
                elif t == 's': val = shared[int(v.text)]
                else: val = v.text
                cells[idx] = val
            if cells:
                max_idx = max(cells.keys())
                rows.append([cells.get(i, '') for i in range(max_idx + 1)])
        return rows

def parse_date(s: str) -> str:
    if not s: return ''
    s = s.strip()
    for fmt in ('%Y-%m-%d %H:%M:%S', '%Y-%m-%d', '%d.%m.%Y'):
        try: return datetime.strptime(s, fmt).strftime('%Y-%m-%d')
        except ValueError: continue
    return s

def get_or_create(cur, table: str, name: str) -> int:
    name = name.strip()
    cur.execute(f"SELECT id FROM {table} WHERE name = ?", (name,))
    row = cur.fetchone()
    if row: return row[0]
    cur.execute(f"INSERT INTO {table}(name) VALUES (?)", (name,))
    return cur.lastrowid

def import_sizes(cur):
    rows = read_xlsx(os.path.join(DATA_DIR, 'Sizes_import.xlsx'))
    for row in rows[1:]:
        if row and str(row[0]).strip():
            cur.execute("INSERT OR IGNORE INTO Sizes(value) VALUES (?)", (str(row[0]).strip(),))

def import_users(cur):
    rows = read_xlsx(os.path.join(DATA_DIR, 'Users_import.xlsx'))
    for row in rows[1:]:
        if len(row) < 5 or not row[3]: continue
        cur.execute("INSERT OR IGNORE INTO Users (last_name, first_name, middle_name, login, role) VALUES (?,?,?,?,?)",
                    (row[0].strip(), row[1].strip(), row[2].strip() if len(row)>2 else '', row[3].strip(), row[4].strip()))

def import_products(cur):
    rows = read_xlsx(os.path.join(DATA_DIR, 'Products_import.xlsx'))
    for row in rows[1:]:
        if len(row) < 8 or not row[3]: continue
        cat_id = get_or_create(cur, 'Categories', row[0].strip())
        man_id = get_or_create(cur, 'Manufacturers', row[4].strip())
        cur.execute("INSERT OR IGNORE INTO Products (category_id, manufacturer_id, name, subcategory, description, composition, price, image) VALUES (?,?,?,?,?,?,?,?)",
                    (cat_id, man_id, row[3].strip(), row[1].strip(), row[5].strip(), row[6].strip(), float(row[7]), row[2].strip()))

def import_stock(cur):
    rows = read_xlsx(os.path.join(DATA_DIR, 'Stock_Items_import.xlsx'))
    for row in rows[1:]:
        if len(row) < 4: continue
        cur.execute("SELECT p.id FROM Products p JOIN Manufacturers m ON m.id = p.manufacturer_id WHERE p.name = ? AND m.name = ?", (row[0].strip(), row[1].strip()))
        p = cur.fetchone()
        if not p: continue
        cur.execute("SELECT id FROM Sizes WHERE value = ?", (str(row[2]).strip(),))
        s = cur.fetchone()
        size_id = s[0] if s else cur.execute("INSERT INTO Sizes(value) VALUES (?)", (str(row[2]).strip(),)).lastrowid
        cur.execute("INSERT INTO Stock(product_id, size_id, quantity) VALUES (?,?,?) ON CONFLICT(product_id, size_id) DO UPDATE SET quantity = excluded.quantity",
                    (p[0], size_id, int(float(row[3]))))

def import_orders(cur):
    rows = read_xlsx(os.path.join(DATA_DIR, 'Orders_import.xlsx'))
    order_cache = {}
    for row in rows[1:]:
        if len(row) < 9 or not str(row[0]).strip(): continue
        order_num = str(row[0]).strip()
        fio = row[2].strip().split()
        cur.execute("SELECT id FROM Users WHERE last_name = ? AND first_name = ?", (fio[0] if len(fio)>0 else '', fio[1] if len(fio)>1 else ''))
        u = cur.fetchone()
        user_id = u[0] if u else cur.execute("INSERT INTO Users (last_name, first_name, login, role) VALUES (?,?,?,'Авторизованный пользователь')",
                                             (fio[0] if len(fio)>0 else '', fio[1] if len(fio)>1 else '', 'guest_'+order_num)).lastrowid
        
        if order_num not in order_cache:
            cur.execute("INSERT INTO Orders(order_date, user_id) VALUES (?,?)", (parse_date(row[1]), user_id))
            order_cache[order_num] = cur.lastrowid
        order_id = order_cache[order_num]

        cur.execute("SELECT s.id FROM Stock s JOIN Products p ON p.id = s.product_id JOIN Manufacturers m ON m.id = p.manufacturer_id JOIN Sizes sz ON sz.id = s.size_id WHERE p.name = ? AND m.name = ? AND sz.value = ?",
                    (row[4].strip(), row[5].strip(), str(row[6]).strip()))
        st = cur.fetchone()
        if st:
            cur.execute("INSERT INTO OrderItems(order_id, stock_id, quantity, unit_price) VALUES (?,?,?,?)",
                        (order_id, st[0], int(float(row[7])), float(row[8])))

def main():
    if not os.path.exists(DB_PATH): sys.exit("Сначала запустите create_db.py")
    conn = sqlite3.connect(DB_PATH)
    conn.execute("PRAGMA foreign_keys = ON")
    cur = conn.cursor()
    import_sizes(cur)
    import_users(cur)
    import_products(cur)
    import_stock(cur)
    import_orders(cur)
    conn.commit()
    conn.close()
    print("Импорт завершен успешно!")

if __name__ == '__main__':
    main()