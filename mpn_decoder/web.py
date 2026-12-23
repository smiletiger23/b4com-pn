"""Локальный веб-интерфейс дешифратора без каталога PN."""
import argparse
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path

from . import process

ASSETS = Path(__file__).parent


def panel():
    return (ASSETS / "panel.html").read_text(encoding="utf-8")


def make_server(library, port):
    class Handler(BaseHTTPRequestHandler):
        def send_content(self, status, content_type, body):
            self.send_response(status)
            self.send_header("Content-Type", content_type + "; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            if self.path == "/":
                page = (ASSETS / "standalone.html").read_text(encoding="utf-8")
                body = page.replace("<!-- MPN_DECODER_PANEL -->", panel()).encode("utf-8")
                self.send_content(200, "text/html", body)
            elif self.path == "/editor.js":
                self.send_content(200, "text/javascript", (ASSETS / "editor.js").read_bytes())
            else:
                self.send_error(404)

        def do_POST(self):
            if self.path != "/api":
                self.send_error(404)
                return
            if self.headers.get_content_type() != "application/json":
                self.send_error(415)
                return
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 16 * 1024 * 1024:
                    raise ValueError("Недопустимый размер запроса.")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise ValueError("Ожидается объект JSON.")
                result = process(library, data)
                status = 200
            except (ValueError, KeyError, TypeError) as exc:
                result, status = {"error": str(exc)}, 400
            except OSError:
                result, status = {"error": "Не удалось открыть или записать библиотеку."}, 500
            self.send_content(status, "application/json", json.dumps(result, ensure_ascii=False).encode("utf-8"))

    return HTTPServer(("127.0.0.1", port), Handler)


def main():
    parser = argparse.ArgumentParser(description="Локальный дешифратор MPN")
    parser.add_argument("--library", required=True, type=Path, help="Путь к decoders.json")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    args.library.parent.mkdir(parents=True, exist_ok=True)
    with make_server(args.library, args.port) as server:
        print(f"http://127.0.0.1:{server.server_port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
