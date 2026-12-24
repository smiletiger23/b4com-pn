import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory

from b4pn import domain as pn
from b4pn.catalog import consolidation
from b4pn.catalog.importer import update_catalog
from b4pn.catalog.integrity import ImportWarning
from b4pn.excel_io import Workbook, load_workbook
from b4pn.storage.catalog import reference
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json


class Consolidation(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "components.json"

    def load(self, rows, token=None):
        book = Workbook()
        book.active.append(["Внутренний артикул", "Название"])
        for row in rows:
            book.active.append(row)
        data = BytesIO()
        book.save(data)
        data.seek(0)
        return update_catalog(data, self.db, confirmation=token)

    def test_optional_fields(self):
        rows = [
            dict(pn.parse("Резистор 4K7 " + suffix), name="Резистор 4K7 " + suffix, pn=str(240001 + i))
            for i, suffix in enumerate(("1% 0402 YAGEO", "1% 0402", "1% 0402 MURATA", "5% 0402"))
        ]
        save_json(self.db, rows)
        self.assertEqual(consolidation.groups(self.db), [])
        ignored = ["maker"]
        (group,) = consolidation.groups(self.db, ignored)
        self.assertEqual(len(group["items"]), 3)
        consolidation.manage(
            self.db,
            dict(action="set_target", key=group["key"], previous=None, code="240001", ignored=ignored),
        )
        plan = dict(targets={group["key"]: "240001"}, ignored=ignored)
        self.assertTrue(consolidation.export(self.db, plan))
        (expanded,) = consolidation.groups(self.db, ["maker", "tolerance"])
        self.assertEqual(len(expanded["items"]), 4)
        self.assertIsNone(expanded["target"])
        self.assertEqual(consolidation.groups(self.db), [])
        self.assertEqual(read_json(self.db), rows)

    def test_virtual_only(self):
        rows = [dict(pn=code, name="ABC   xyz") for code in ("220000", "240001", "290002", "290003")]
        rows[1]["name"] = "abc XYZ"
        save_json(self.db, rows)
        (group,) = consolidation.groups(self.db)
        data = dict(action="set_target", key=group["key"], previous=None, code="220000")
        with self.assertRaises(ValueError):
            consolidation.manage(self.db, data)
        data["code"] = "290002"
        consolidation.manage(self.db, data)
        expected = {group["key"]: data["code"]}
        sheet = load_workbook(BytesIO(consolidation.export(self.db, expected))).active
        self.assertEqual(list(sheet.values)[1:], [("290002", "240001, 290003")])
        self.assertEqual(read_json(self.db), rows)
        save_json(self.db, rows[:-1])
        with self.assertRaises(ValueError):
            consolidation.export(self.db, expected)
        self.assertIsNone(consolidation.groups(self.db)[0]["target"])
        save_json(self.db, rows[:2])
        self.assertEqual(consolidation.groups(self.db), [])

    def test_confirm_exact_changes(self):
        initial = [["240001", "Резистор 4K7"], ["220002", "Резистор 4K7"]]
        new = [["240001", "Резистор 10 кОм"], ["220003", "Резистор 4K7"]]
        self.load(initial)
        before = read_json(self.db)
        with self.assertRaises(ImportWarning) as warning:
            self.load(new)
        preview = warning.exception.preview
        self.assertEqual(preview["missing"], [initial[1]])
        self.assertEqual(preview["changed"], [[*initial[0], new[0][1]]])
        token = preview["token"]
        with self.assertRaises(ImportWarning):
            self.load(new[:1], token)
        with self.assertRaises(ValueError):
            self.load(new + [new[0]], token)
        self.assertEqual(before, read_json(self.db))
        result = self.load(new, token)
        self.assertEqual(before, read_json(self.db.parent / result["backup"]))
        after = read_json(self.db)
        self.assertEqual(after, read_json(reference(self.db)))
        self.assertEqual([r["pn"] for r in after], ["240001", "220003"])
        self.assertNotEqual(before[0]["specs"], after[0]["specs"])
        self.assertEqual(self.load(new)["unchanged"], 2)
