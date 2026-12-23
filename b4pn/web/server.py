"""Локальный интерфейс каталога. Данные остаются на компьютере."""

import json
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
from urllib.parse import unquote
from xml.etree.ElementTree import ParseError
from zipfile import BadZipFile

from app_version import VERSION
from b4pn.catalog import consolidation
from b4pn.catalog.import_catalog import update_catalog
from b4pn.catalog.integrity import ImportWarning
from b4pn.knowledge import service
from b4pn.knowledge.mappings import load_mappings, remember
from b4pn.paths import DB, RESOURCE_ROOT, prepare, sibling
from b4pn.storage import shared as shared_storage
from b4pn.storage.json_io import read as read_json
from b4pn.storage.release_data import BUNDLED_RULES, merge_rules
from b4pn.supply import session
from b4pn.supply.jobs import start_supply
from b4pn.supply.matching import explain
from b4pn.web.actions import process

PAGE = RESOURCE_ROOT / "index.html"
# Отдаём только перечисленные файлы. В каталоге проекта также лежат рабочие JSON.
ASSETS = {"/": (PAGE, "text/html"), "/static/icon.ico": (PAGE.parent / "static/icon.ico", "image/x-icon")}
for asset in (
    "app.css",
    "decoders.js",
    "catalog.js",
    "supply.js",
    "database.js",
    "decisions.js",
    "settings.js",
    "app.js",
    "session.js",
    "review.js",
    "knowledge.js",
    "consolidation.js",
):
    mime = "text/css" if asset.endswith(".css") else "text/javascript"
    ASSETS["/static/" + asset] = (PAGE.parent / "static" / asset, mime)
DECODER_PANEL = RESOURCE_ROOT / "resources" / "decoder_panel.html"
LOCK = threading.Lock()


def catalog_date(path):
    # Отчёт импорта сохраняется при загрузке Excel и не меняется при перепарсинге.
    if not path.exists():
        return "база не загружена"
    report = sibling(path, "review.json")
    if not report.exists():
        return "дата неизвестна"
    return datetime.fromtimestamp(report.stat().st_mtime).strftime("%d.%m.%Y")


class BrowserTabs:
    """Соединение живёт вместе со вкладкой. Небольшая пауза позволяет нажать F5."""

    def __init__(self):
        self.lock = threading.Lock()
        self.count = 0
        self.deadline = time.monotonic() + 120

    def watch(self, server):
        while True:
            time.sleep(0.5)
            with self.lock:
                if not self.count and time.monotonic() >= self.deadline:
                    break
        server.shutdown()


class Handler(BaseHTTPRequestHandler):
    # В сборке без консоли нет stderr для стандартного журнала HTTP.
    def log_message(self, *args):
        if sys.stderr is not None:
            super().log_message(*args)

    def track_tab(self):
        tabs = self.server.tabs
        with tabs.lock:
            tabs.count += 1
        try:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            while True:
                self.wfile.write(b"retry: 700\n: connected\n\n")
                time.sleep(1)
        except OSError:
            pass
        finally:
            with tabs.lock:
                tabs.count -= 1
                tabs.deadline = time.monotonic() + 5

    def reply(self, body, content_type="application/json", status=200):
        self.send_response(status)
        self.send_header("Content-Type", content_type + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def reply_json(self, result, status=200):
        # Длина HTTP-ответа должна совпадать с количеством байтов UTF-8.
        self.reply(json.dumps(result, ensure_ascii=False).encode("utf-8"), status=status)

    def do_GET(self):
        if self.path == "/tab" and self.headers.get("Sec-Fetch-Site") == "same-origin":
            return self.track_tab()
        if self.path in ASSETS:
            file, mime = ASSETS[self.path]
            body = file.read_bytes()
            if file == PAGE:
                body = body.replace(b"<!-- MPN_DECODER_PANEL -->", DECODER_PANEL.read_bytes())
            if file == PAGE:
                body = body.replace(b"{{version}}", VERSION.encode())
                try:
                    updated = catalog_date(self.server.path)
                except OSError:
                    updated = "общая база недоступна"
                body = body.replace(b"{{updated}}", updated.encode())
            self.reply(body, mime)
        else:
            self.send_error(404)

    def report(self, current, total, title):
        # Статус доступен без блокировки, которую держит импорт.
        self.server.progress = dict(current=current, total=total, title=title)

    def excel(self):
        if self.headers.get("Origin") != self.server.url or self.headers.get("X-PN") != "xlsx":
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 32 * 1024 * 1024:
                raise ValueError("Выберите непустой XLSX до 32 МБ")
            data = self.rfile.read(size)
            with LOCK, shared_storage.access(self.server.local_path, self.server.path):
                path = self.server.path
                self.report(0, None, "Чтение файла")
                if self.path == "/consolidate":
                    content = consolidation.export(path, json.loads(data))
                    return self.reply(
                        content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
                if self.path == "/sheets":
                    from b4pn.excel_io import text, workbook

                    book = workbook(BytesIO(data), True)
                    try:
                        result = {
                            s.title: [
                                [text(v)[:150] for v in row[:100]]
                                for row in s.iter_rows(max_row=min(s.max_row or 30, 30), values_only=True)
                            ]
                            for s in book.worksheets
                        }
                    finally:
                        book.close()
                elif self.path == "/update":
                    filename = unquote(self.headers.get("X-Name", ""))
                    old = {r["pn"] for r in read_json(path)}
                    try:
                        result = update_catalog(
                            BytesIO(data),
                            path,
                            progress=self.report,
                            confirmation=self.headers.get("X-Confirm-Import"),
                        )
                    except ImportWarning as exc:
                        return self.reply_json({"error": str(exc), "preview": exc.preview}, status=400)
                    except ValueError as exc:
                        service.log(path, "Импорт отклонён", file=filename, error=str(exc))
                        raise
                    service.log(
                        path,
                        "Импорт",
                        file=filename,
                        before=len(old),
                        backup=result["backup"],
                        removed=result["removed"],
                        renamed=result["renamed"],
                        codes=[r["pn"] for r in read_json(path) if r["pn"] not in old],
                    )
                    result["updated"] = catalog_date(path)
                elif self.path == "/match":
                    column = unquote(self.headers.get("X-Column", ""))
                    mode = self.headers.get("X-Virtual")
                    job, result = start_supply(
                        path,
                        data,
                        column,
                        mode == "yes",
                        mode == "real",
                        progress=self.report,
                        exact_name=self.headers.get("X-Exact-Name", "yes") == "yes",
                        pool_preference={"prefer-virtual": "virtual", "prefer-real": "real"}.get(mode),
                    )
                    session.snapshot(path, job, unquote(self.headers.get("X-Name", "supply.xlsx")), result)
                    self.server.job = job
                else:
                    request = json.loads(data)
                    job = getattr(self.server, "job", None)
                    if (
                        not job
                        or job.token != request["token"]
                        or path.stat().st_mtime_ns != job.catalog_version
                    ):
                        raise ValueError("Файл или база изменились. Загрузите поставку повторно.")
                    if self.path == "/remember":
                        if request["name"] not in job.review_names:
                            raise ValueError("Нет такой строки в поставке")
                        name = request["name"]
                        if self.server.local_path and path != self.server.local_path:
                            actual = load_mappings(path).get(name, {}).get("pn")
                            expected = getattr(job, "remembered_edits", {})
                            previous = expected.get(name, job.mappings.get(name, {}).get("pn"))
                            if actual not in (previous, request["pn"]):
                                raise ValueError("Решение изменено коллегой. Запустите подбор повторно.")
                        remember(path, name, request["pn"])
                        if self.server.local_path and path != self.server.local_path:
                            job.remembered_edits = {**expected, name: request["pn"]}
                        return self.reply(b"{}")
                    content = job.export(path, request["choices"], request.get("report"))
                    return self.reply(
                        content, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
                    )
            self.reply_json(result)
        except (BadZipFile, ParseError, KeyError, IndexError, TypeError, AttributeError):
            self.reply_json({"error": "Не удалось прочитать структуру XLSX."}, status=400)
        except (OSError, ValueError) as e:
            self.reply_json({"error": str(e)}, status=400)

    def do_POST(self):
        if self.path in ("/consolidate", "/sheets", "/match", "/update", "/export", "/remember"):
            return self.excel()
        if (
            self.path != "/api"
            or self.headers.get("Origin") != self.server.url
            or self.headers.get_content_type() != "application/json"
        ):
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", 0))
            if not 0 < size <= 32 * 1024 * 1024:
                raise ValueError("Недопустимый размер запроса")
            data = json.loads(self.rfile.read(size))
            if data.get("action") == "meter":
                return self.reply_json(getattr(self.server, "progress", {}))
            action = data.get("action")
            if action == "storage":
                with LOCK:
                    result = shared_storage.settings(self.server.local_path, data)
                    if "folder" in data:
                        self.server.path = shared_storage.catalog(self.server.local_path, result["folder"])
                        self.server.job = None
                return self.reply_json(result)
            local_actions = (
                "interface",
                "preferences",
                "export_settings",
                "import_settings",
                "discard",
                "session",
            )
            with LOCK:
                path = self.server.path
                local = self.server.local_path
                if action in local_actions:
                    if action in ("discard", "session"):
                        with shared_storage.local_files(local):
                            result = session.session_api(self.server, data, start_supply)
                    else:
                        result = process(data, local or path)
                    return self.reply_json(result)
                with shared_storage.access(local, path):
                    result = self.catalog_api(data, action, path)
            self.reply_json(result)
        except ConnectionError:
            return
        except (ValueError, OSError, KeyError, AttributeError, TypeError, OverflowError) as e:
            self.reply_json({"error": str(e)}, status=400)

    def catalog_api(self, data, action, path):
        if action == "decoders" and self.server.local_path:
            root = self.server.local_path.parents[2]
            merge_rules(root / BUNDLED_RULES, sibling(path, "decoders.json"))
        if action in ("progress", "resume"):
            result = session.session_api(self.server, data, start_supply)
        elif action == "explain":
            job = getattr(self.server, "job", None)
            if (
                not job
                or job.token != data["token"]
                or job.catalog_version != self.server.path.stat().st_mtime_ns
            ):
                raise ValueError("Поставка или база изменились.")
            result = explain(path, job, data["name"])
        else:
            result = process(data, path)
        return result


def server(port=0, path=DB, *, local_path=None):
    http = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    http.url = "http://127.0.0.1:" + str(http.server_port)
    http.local_path = local_path
    http.path = (
        shared_storage.catalog(local_path, shared_storage.selected(local_path)) if local_path else path
    )
    http.tabs = BrowserTabs()
    return http


def run():
    with server(local_path=prepare()) as http:
        if sys.stdout:
            print(f"Подбор PN {VERSION}  " + http.url + "\nДля остановки нажмите Ctrl+C")
        if getattr(sys, "frozen", False):
            threading.Thread(target=http.tabs.watch, args=(http,), daemon=True).start()
        if "--no-browser" not in sys.argv:
            webbrowser.open(http.url)
        try:
            http.serve_forever()
        except KeyboardInterrupt:
            pass
