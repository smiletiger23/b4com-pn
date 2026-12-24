import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from b4pn.paths import prepare, sibling
from b4pn.storage import shared as shared_storage
from b4pn.storage.json_io import save_json
from b4pn.web import server as webapp


class SharedStorageTest(unittest.TestCase):
    def test_two_clients_and_local_preferences(self):
        with TemporaryDirectory() as folder, ExitStack() as stack:
            root = Path(folder).resolve()  # Windows TEMP может содержать короткое имя 8.3.
            first, second = (prepare(root / name) for name in ("first", "second"))
            share = root / "share"
            share.mkdir()

            def serve(local):
                server = stack.enter_context(webapp.server(local_path=local))
                Thread(target=server.serve_forever, daemon=True).start()
                stack.callback(server.shutdown)
                return server

            def api(server, action, **values):
                req = Request(
                    server.url + "/api",
                    json.dumps(dict(action=action, **values)).encode(),
                    {"Origin": server.url, "Content-Type": "application/json"},
                )
                with urlopen(req, timeout=15) as response:
                    return json.load(response)

            a, b = serve(first), serve(second)
            for server in (a, b):
                api(server, "storage", folder=str(share))
            shared = a.path
            save_json(shared, [{"pn": "240001", "name": "Резистор 4K7"}])
            with shared_storage.access(first, shared):
                self.assertEqual(sibling(shared, "session.json"), sibling(first, "session.json"))
                self.assertEqual(sibling(shared, "mappings.json").parent, share / "data" / "knowledge")
                with ThreadPoolExecutor() as workers:
                    retry = workers.submit(self.try_busy, second, shared)
                    retry.result()

            with ThreadPoolExecutor() as workers:
                jobs = [
                    workers.submit(api, server, "create_mapping", name=name, pn="240001")
                    for server, name in [(a, "A"), (b, "B")]
                ]
                for job in jobs:
                    job.result()
            self.assertEqual(set(api(a, "export_memory")), {"A", "B"})
            rule = dict(
                manufacturer="Demo",
                kind="Резистор",
                series="RX",
                example="RX4K7",
                enabled=True,
                segments=[
                    dict(type="literal", length=2, value="RX"),
                    dict(type="decimal", length=3, field="resistance"),
                ],
                tests=[dict(code="RX4R7", expected={"resistance": "4.7"})],
            )
            key = api(a, "decoders", op="save", rule=rule)["id"]
            old = api(b, "decoders", op="list")["rules"][key]
            (result,) = api(b, "decoders", op="search", input="SMD RX4K7")
            self.assertEqual(result["specs"]["resistance"]["value"], "4700")
            api(a, "decoders", op="save", id=key, revision=old["revision"], rule=dict(rule, enabled=False))
            with self.assertRaises(HTTPError):
                api(b, "decoders", op="save", id=key, revision=old["revision"], rule=rule)
            self.assertFalse(api(b, "decoders", op="search", input="RX4K7"))
            self.assertTrue((share / "data/decoders/decoders.json").is_file())
            self.assertFalse(sibling(first, "decoders.json").exists())
            with self.assertRaises(HTTPError):
                api(b, "create_mapping", name="A", pn="240001")
            api(a, "interface", options={"dark": True})
            self.assertEqual(api(b, "interface"), {})
            self.assertFalse((share / "data" / "preferences").exists())
            api(a, "storage", folder="")
            self.assertEqual(api(a, "search")["total"], 0)
            self.assertEqual(api(b, "search")["total"], 1)
            self.assertEqual(shared_storage.selected(second), str(share))

    def try_busy(self, local, shared):
        with self.assertRaises(ValueError):
            with shared_storage.access(local, shared, timeout=0):
                self.fail("Общая блокировка уже занята")
