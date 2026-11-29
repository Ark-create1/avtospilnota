"""Локальний сервер сайту: віддає html/css/js БЕЗ кешу і проксує /api/* на бекенд (порт 8000).
Завдяки проксі сайт і API мають одну адресу: так працює і з телефона по Wi-Fi, і через тунель (Cloudflare Tunnel тощо).
Запуск: py -3.12 serve.py 5500"""
import sys
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

API = "http://127.0.0.1:8000"
PASS_HEADERS = ("authorization", "content-type", "accept")


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, max-age=0")
        super().end_headers()

    def _is_api(self):
        return self.path.startswith("/api/")

    def _proxy(self):
        path = self.path[4:]  # прибираємо префікс /api
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else None
        headers = {k: v for k, v in self.headers.items() if k.lower() in PASS_HEADERS}
        headers["X-Forwarded-For"] = self.client_address[0]
        req = urllib.request.Request(API + path, data=body, method=self.command, headers=headers)
        try:
            resp = urllib.request.urlopen(req, timeout=30)
        except urllib.error.HTTPError as e:  # 4xx/5xx від бекенду віддаємо як є
            resp = e
        except Exception:
            self.send_error(502, "Backend is not running on port 8000")
            return
        data = resp.read()
        status = getattr(resp, "status", None) or resp.code
        self.send_response(status)
        for h in ("Content-Type", "Retry-After"):
            v = resp.headers.get(h)
            if v:
                self.send_header(h, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._proxy() if self._is_api() else super().do_GET()

    def do_HEAD(self):
        self._proxy() if self._is_api() else super().do_HEAD()

    def _write(self):
        if self._is_api():
            self._proxy()
        else:
            self.send_error(405, "Method not allowed")

    do_POST = do_PUT = do_PATCH = do_DELETE = do_OPTIONS = _write


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 5500
    print(f"Site on http://127.0.0.1:{port}/  (API proxy: /api -> {API}, no cache)")
    ThreadingHTTPServer(("", port), Handler).serve_forever()
