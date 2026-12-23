import json
import tempfile
import unittest
from pathlib import Path
from threading import Thread
from urllib.request import Request, urlopen

from b4pn.paths import prepare
from b4pn.storage.release_data import BUNDLED_RULES, merge_rules
from b4pn.web import server as webapp


def rule(series, value="100"):
    return {
        "manufacturer": "Example",
        "series": series,
        "kind": "Резистор",
        "enabled": True,
        "revision": "fixture",
        "mode": "lookup",
        "entries": {"001": {"resistance": value}},
    }


def write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


class ReleaseDataTests(unittest.TestCase):
    def test_update_adds_rules_to_active_shared_library_without_overwriting_user_data(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            local = root / "local"
            shared = root / "shared"
            catalog = prepare(local)
            prepare(shared)
            write(local / "data/preferences/storage.json", {"folder": str(shared)})
            preferences = local / "data/preferences/interface.json"
            write(preferences, {"theme": "dark"})
            library = shared / "data/decoders/decoders.json"
            existing = {"mine": rule("Manual"), "edited": rule("Edited", "220")}
            write(library, existing)
            write(
                local / BUNDLED_RULES,
                {
                    "new": rule("New"),
                    "edited": rule("Edited"),
                    "same-series": rule("manual"),
                },
            )
            with webapp.server(local_path=catalog) as server:
                thread = Thread(target=server.serve_forever, daemon=True)
                thread.start()
                try:
                    request = Request(
                        server.url + "/api",
                        data=b'{"action":"decoders","op":"list"}',
                        headers={"Content-Type": "application/json", "Origin": server.url},
                    )
                    with urlopen(request, timeout=5) as response:
                        rules = json.load(response)["rules"]
                finally:
                    server.shutdown()
                    thread.join()
            self.assertEqual(rules, {**existing, "new": rule("New")})
            self.assertEqual(json.loads(preferences.read_text()), {"theme": "dark"})
            self.assertFalse((local / "data/decoders/decoders.json").exists())

            write(library, existing)
            write(local / BUNDLED_RULES, {"new": rule("New"), "another": rule("Another")})
            merge_rules(local / BUNDLED_RULES, library)
            self.assertEqual(
                json.loads(library.read_text(encoding="utf-8")), {**existing, "another": rule("Another")}
            )

    def test_invalid_bundle_keeps_library_intact(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            library = root / "decoders.json"
            bundle = root / "release-rules.json"
            write(library, {"mine": rule("Manual")})
            write(bundle, {"new": rule("New"), "broken": {"enabled": True}})
            before = library.read_bytes()
            with self.assertRaises(ValueError):
                merge_rules(bundle, library)
            self.assertEqual(library.read_bytes(), before)
            self.assertFalse((root / "release-rules-applied.json").exists())
