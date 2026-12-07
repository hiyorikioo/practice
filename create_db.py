import sqlite3
import os
import sys

def create_database(db_path='shop.db', schema_path='schema.sql'):
    if not os.path.exists(schema_path):
        print(f'[ОШИБКА] Файл схемы не найден: {schema_path}')
        sys.exit(1)

    if os.path.exists(db_path):
        print(f'[ИНФО] Файл {db_path} уже существует. Удаляем...')
        os.remove(db_path)

    with open(schema_path, 'r', encoding='utf-8') as f:
        schema_sql = f.read()

    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(schema_sql)
        conn.commit()
        print(f'[OK] База данных создана: {db_path}')
    except sqlite3.Error as e:
        print(f'[ОШИБКА SQL] {e}')
        sys.exit(1)
    finally:
        conn.close()

if __name__ == '__main__':
    create_database()