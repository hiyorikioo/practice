import http.server
import socketserver
import sqlite3
import json
import os

PORT = 8000

class MyHandler(http.server.SimpleHTTPRequestHandler):
    def do_GET(self):
        # Если запрос к API (получить товары)
        if self.path == '/api/products':
            conn = sqlite3.connect('shop.db')
            cur = conn.cursor()
            cur.execute("""
                SELECT p.id, p.name, p.price, p.image, p.description 
                FROM Products p
            """)
            products = []
            for row in cur.fetchall():
                products.append({
                    'id': row[0], 'name': row[1], 'price': row[2], 
                    'image': row[3], 'description': row[4]
                })
            conn.close()
            
            self.send_response(200)
            self.send_header('Content-type', 'application/json; charset=utf-8')
            self.end_headers()
            self.wfile.write(json.dumps(products, ensure_ascii=False).encode('utf-8'))
            return

        # Для всех остальных запросов отдаем файлы (картинки, html)
        super().do_GET()

# Запуск сервера
os.chdir(os.path.dirname(os.path.abspath(__file__)))
with socketserver.TCPServer(("", PORT), MyHandler) as httpd:
    print(f"Сервер запущен! Откройте в браузере: http://localhost:{PORT}")
    httpd.serve_forever()