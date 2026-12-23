"""Проверки на отдельной временной базе, без изменений рабочих файлов."""

import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace

from b4pn import domain as pn
from b4pn.catalog.search import matches
from b4pn.domain.knowledge import normalized
from b4pn.excel_io import Workbook, load_workbook
from b4pn.knowledge.mappings import load_mappings, remember
from b4pn.storage.catalog import reference
from b4pn.storage.json_io import save_json
from b4pn.storage.preferences import settings, weights
from b4pn.supply import session as sessions
from b4pn.supply.matching import explain
from b4pn.web import server as webapp
from b4pn.web import transfer as exchange


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "components.json"
        self.query = "Резистор 10 кОм 1% 0402"
        rows = [
            dict(pn=code, name=name, specs=pn.parse(name)["specs"])
            for code, name in [
                ("240002", self.query),
                ("240001", "Резистор 10 кОм 0402"),
                ("240003", "Резистор 10 кОм 5% 0402"),
                ("100001", "Резистор 2 кОм 0402"),
            ]
        ]
        save_json(self.path, rows)
        save_json(reference(self.path), rows)
        book = Workbook()
        for name in ["Название", self.query, "Резистор 10 кОм 1% 0603", "2k 0402"]:
            book.active.append([name])
        source = BytesIO()
        book.save(source)
        self.source = source.getvalue()

    def start(self):
        return webapp.start_supply(self.path, self.source, "", False)

    def test_ranking_and_diagnostics(self):
        job, result = self.start()
        a, b, c = result["groups"]
        self.assertEqual(a["hits"], ["240002", "240001"])
        self.assertEqual(a["scores"], {"240002": 100, "240001": 80})
        self.assertFalse(b["hits"])
        self.assertIn("package", explain(self.path, job, b["name"])["near"][0]["diff"])
        self.assertEqual(c["hits"], ["100001"])
        settings(self.path, {"Резистор": {"tolerance": "strict"}})
        self.assertEqual(self.start()[1]["groups"][0]["hits"], ["240002"])
        settings(self.path, {"Резистор": {"tolerance": "ignore"}})
        self.assertEqual(self.start()[1]["groups"][0]["hits"], ["240001", "240002", "240003"])

    def test_resume_after_restart(self):
        remember(self.path, "  РЕЗИСТОР   10 кОм 1% 0402", "240001")
        job, result = self.start()
        sessions.snapshot(self.path, job, "Поставка.xlsx", result)
        self.assertEqual(result["groups"][0]["saved"], "240001")
        state = dict(action="progress", choices={"2k 0402": "240003"}, token=job.token)
        sessions.session_api(SimpleNamespace(path=self.path, job=job), state, None)
        server = SimpleNamespace(path=self.path)
        weights(self.path, {"Резистор": {"tolerance": 80}})
        restart = dict(action="resume", token=job.token)
        resumed = sessions.session_api(server, restart, webapp.start_supply)
        self.assertEqual(resumed["groups"], result["groups"])
        self.assertEqual(next(iter(load_mappings(self.path).values()))["uses"], 1)
        output = server.job.export(self.path, resumed["state"]["choices"])
        self.assertEqual(load_workbook(BytesIO(output)).active["B4"].value, "240003")
        save_json(self.path, [])
        with self.assertRaises(ValueError):
            sessions.session_api(server, restart, webapp.start_supply)

    def test_backup_and_conflict(self):
        remember(self.path, "ABC", "240001")
        raw = {"action": "import_memory", "payload": {"abc": {"pn": "240002"}}}
        self.assertEqual(len(exchange.transfer(self.path, raw)["conflicts"]), 1)
        exchange.transfer(self.path, dict(raw, replace=[]))
        self.assertIn("ABC", load_mappings(self.path))
        name = exchange.backup(self.path)
        exchange.transfer(self.path, dict(raw, replace=["abc"]))
        self.assertEqual(load_mappings(self.path)["abc"]["pn"], "240002")
        exchange.transfer(self.path, dict(action="restore", name=name))
        self.assertEqual(load_mappings(self.path)["ABC"]["pn"], "240001")
        with self.assertRaises(ValueError):
            exchange.transfer(self.path, dict(action="restore", name="../components.json"))

    def test_filters(self):
        data = dict(
            filters={
                "resistance": dict(op="range", arg="2000", end="10000"),
                "tolerance": dict(op="in", arg=["1 %", "5 %"]),
            },
            sort="tolerance",
            desc=True,
        )
        self.assertEqual([x["pn"] for x in webapp.process(data, self.path)["items"]], ["240003", "240002"])
        self.assertTrue(matches("0 Ω", dict(op="<", arg="0,5")))
        self.assertFalse(matches("", dict(op="<", arg="1")))
        self.assertTrue(matches("", dict(op="empty")))

    def test_normalization(self):
        self.assertEqual(normalized(" SMD   0,4   µF "), normalized("smd 0.4 µf"))
        self.assertNotEqual(normalized("10 мОм"), normalized("10 МОм"))
        self.assertNotEqual(normalized("TPS2065DBVR"), normalized("TPS2065DBVT"))
