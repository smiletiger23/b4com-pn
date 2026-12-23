import json
import tempfile
import unittest
from io import BytesIO
from pathlib import Path

from b4pn import domain as pn
from b4pn.excel_io import Workbook, load_workbook
from b4pn.knowledge import service
from b4pn.knowledge.dictionary import config as load_knowledge
from b4pn.paths import prepare, sibling
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json
from b4pn.supply.matching import SupplyMatcher
from b4pn.web import server as webapp
from b4pn.web import transfer as exchange


class Features(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.name = "Резистор 10 кОм 1% 0402"
        rows = [
            dict(pn=code, name=self.name, specs=pn.parse(self.name)["specs"])
            for code in ["240001", "240002", "220003"]
        ]
        save_json(self.root / "components.json", rows)
        save_json(self.root / "mappings.json", {})
        self.path = prepare(self.root)

    def test_exact_names(self):
        name = "Генератор так. SWITECH QS3VH126QG8 2.3~3.6V QSOP16 RENESAS"
        self.assertIsNone(pn.quartz_kind(name))
        rows = read_json(self.path)
        rows[0]["name"] += " SMD"
        rows.append(dict(pn="245832", name=name))
        save_json(self.path, rows)

        def matcher(enabled, virtual=False):
            m = SupplyMatcher(self.path, virtual, {})
            cfg = dict(m.cfg, exact_name=enabled)
            return SupplyMatcher(self.path, virtual, {}, config=(m.minimum, m.weights, cfg))

        m = matcher(True)
        query = "  " + name.swapcase().replace(" ", "  \t\u00a0") + "  "
        result = {}
        m.resolve(query, 1, result, {})
        self.assertEqual(result[query]["hits"], ["245832"])
        self.assertIn("245832", result[query]["nameMatches"])
        self.assertEqual(len(m.candidates(self.name.upper().replace(" ", "   "))[0]), 2)
        self.assertFalse(m.exact.get(m._name_key(name.replace("QSOP16", "QSOP 16"))))
        review = {}
        m.resolve(name, 1, review, {})
        self.assertEqual(review[name]["hits"], ["245832"])
        self.assertIsNone(review[name]["scores"]["245832"])
        self.assertIn("характеристики в базе отсутствуют", review[name]["nameMatches"]["245832"])
        self.assertEqual(len(m.candidates(self.name)[0]), 2)
        self.assertEqual([r["pn"] for r in matcher(True, True).candidates(self.name)[0]], ["240002"])
        self.assertEqual(len(matcher(False).candidates(self.name)[0]), 3)

    def test_star_prefix_and_pool_preference(self):
        name = "*RES SMD 12Kohm 1% 1/10W 0603"
        rows = []
        for code in ("240001", "220003"):
            rows.append(dict(pn=code, name="Резистор 12 кОм 1% 0.1W 0603", specs=pn.parse(name)["specs"]))
        save_json(self.path, rows)
        for preference, expected in (("virtual", "240001"), ("real", "220003")):
            m = SupplyMatcher(self.path, False, {})
            m.cfg["pool_preference"] = preference
            review = {}
            m.resolve(name, 1, review, {})
            self.assertEqual(review[name]["hits"], [expected])
        save_json(self.path, rows[1:])
        m = SupplyMatcher(self.path, False, {})
        m.cfg["pool_preference"] = "virtual"
        review = {}
        m.resolve(name, 1, review, {})
        self.assertEqual(review[name]["hits"], ["220003"])

    def test_cercap(self):
        from b4pn.catalog import reparse
        from b4pn.catalog.import_catalog import collect

        name = "CERCAP 1210 100UF 6.3V X6S 20% КОНДЕНСАТОРЫ КЕРАМИЧЕСКИЕ"
        rows, errors = collect([{"A": "291834", "C": name}])
        self.assertFalse(errors)
        spec = rows[0]["specs"]
        self.assertEqual(spec["dielectric"], "X6S")
        self.assertEqual(spec["capacitance"]["value"], "100000000")
        self.assertEqual(reparse.analyze({"name": name})[2], spec)
        save_json(self.path, rows)
        self.assertEqual(SupplyMatcher(self.path, True, {}).candidates(name)[0][0]["pn"], "291834")

    def test_untrusted_candidates(self):
        from b4pn.catalog import reparse
        from b4pn.catalog.import_catalog import collect

        names = ["Кабель DAC 1m", "CAGE CONN QSFP28 2X1P 90F", "12PX2R P2.54 MALE SMD24"]
        for n in names:
            self.assertEqual(reparse.analyze({"name": n})[0], "unsupported")
        name = "Неизвестная серия 10 мкФ 25 В 0402"
        self.assertEqual(reparse.analyze({"name": name})[0], "possible")
        self.assertNotIn("specs", collect([{"A": "240000", "C": name}])[0][0])

    def test_files(self):
        self.assertTrue((self.root / "data/knowledge/mappings.json").exists())
        save_json(self.root / "mappings.json", {"keep": 1})
        prepare(self.root)
        self.assertEqual(read_json(sibling(self.path, "mappings.json")), {})
        self.assertTrue((self.root / "mappings.json").exists())
        backup = exchange.backup(self.path)
        self.assertTrue((self.root / "data/backups" / backup).exists())
        exchange.transfer(self.path, dict(action="restore", name=backup))

    def test_manual_overlay(self):
        baseline = self.path.read_bytes()
        reference = self.path.with_suffix(".reference.json")
        save_json(reference, read_json(self.path))
        before = reference.read_bytes()
        service.manage(
            self.path,
            dict(
                action="correct",
                code="240001",
                kind="Резистор",
                values=dict(resistance="4700", package="0402"),
                note="Тест",
            ),
        )
        query = dict(kind="Резистор", filters={"resistance": "=4700 Ω"})
        self.assertEqual(webapp.process(query, self.path)["items"][0]["pn"], "240001")
        self.assertEqual(SupplyMatcher(self.path, False, {}).candidates("4K7 0402")[0][0]["pn"], "240001")
        revision = load_knowledge(self.path)["corrections"]["240001"]["revision"]
        service.manage(self.path, dict(action="correct", code="240001", revision=revision, remove=True))
        self.assertEqual(webapp.process(query, self.path)["count"], 0)
        self.assertEqual(self.path.read_bytes(), baseline)
        self.assertEqual(reference.read_bytes(), before)

    def test_choice(self):
        service.manage(self.path, dict(action="prefer", code="220003"))
        self.assertEqual(
            SupplyMatcher(self.path, False, {}).resolve(self.name, 2, {}, None)[0][0]["pn"], "220003"
        )
        self.assertEqual(len(SupplyMatcher(self.path, True, {}).resolve(self.name, 2, {}, None)[0]), 2)
        service.manage(self.path, dict(action="prefer", code="240001"))
        for virtual, real, expected in [
            (True, False, ["240001"]),
            (False, True, ["220003"]),
            (False, False, ["220003", "240001"]),
        ]:
            matcher = SupplyMatcher(self.path, virtual, {}, real_only=real)
            self.assertEqual([r["pn"] for r in matcher.resolve(self.name, 2, {}, None)[0]], expected)
        webapp.process(
            dict(action="preferences", preference_policy={"all": "real", "virtual": "off"}), self.path
        )
        self.assertEqual(
            SupplyMatcher(self.path, False, {}).resolve(self.name, 2, {}, None)[0][0]["pn"], "220003"
        )
        self.assertEqual(len(SupplyMatcher(self.path, True, {}).resolve(self.name, 2, {}, None)[0]), 2)
        service.manage(self.path, dict(action="dictionary", required={"Резистор": ["power"]}))
        self.assertFalse(SupplyMatcher(self.path, False, {}).resolve(self.name, 2, {}, None)[0])

    def test_excel(self):
        book = Workbook()
        sheet = book.create_sheet("Детали")
        sheet.append(["Кол", "Описание", "Бренд"])
        sheet.append([5, self.name, "Yageo Corp"])
        src = BytesIO()
        book.save(src)
        layout = "@pn:" + json.dumps(dict(sheet="Детали", header=1, col=2, maker=3, qty=1))
        job, result = webapp.start_supply(self.path, src.getvalue(), layout, True)
        group = result["groups"][0]
        self.assertEqual(group["quantity"][2], "5")
        self.assertEqual(group["query"]["maker"], "YAGEO")
        book = load_workbook(BytesIO(job.export(self.path, {group["name"]: "240002"}, True)))
        self.assertEqual(book["Детали"]["D2"].value, "240002")
        self.assertEqual(book["Отчёт о подборе"]["D2"].value, "Вручную")
        self.assertEqual(len(book.sheetnames), 3)
