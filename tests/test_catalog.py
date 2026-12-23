import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from b4pn.domain import parse
from b4pn.storage.catalog import write
from b4pn.storage.json_io import read

sample = "| 293233 3300PF 10% 25V X7R 0402,   MURATA,R |"


class CatalogTests(unittest.TestCase):
    def test_manual_add_disabled(self):
        from b4pn.web.server import process

        with TemporaryDirectory() as folder:
            path = Path(folder) / "components.json"
            for action in ("preview", "add"):
                with self.assertRaisesRegex(ValueError, "XLSX"):
                    process({"action": action, "query": sample}, path)
            self.assertFalse(path.exists())

    def test_large(self):
        self.assertEqual(parse("10000 pF")["specs"]["capacitance"]["value"], "10000")

    def test_scope(self):
        from b4pn.catalog.import_catalog import collect

        rows, _ = collect(
            [
                {"A": "1", "C": "Микросхема 10V"},
                {"A": "2", "C": "Сервер 2A"},
                {"A": "3", "C": "3300PF 10% 25V X7R 0402, MURATA,R"},
            ]
        )
        self.assertEqual(rows[:2], [{"pn": "1", "name": "Микросхема 10V"}, {"pn": "2", "name": "Сервер 2A"}])
        self.assertEqual(rows[2]["specs"]["kind"], "Конденсатор")

    def test_integrity(self):
        import json
        from io import BytesIO

        from b4pn.catalog.import_catalog import update_catalog
        from b4pn.excel_io import Workbook
        from b4pn.storage.catalog import reference

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"

            def rebuild(*rows):
                b = Workbook()
                b.active.append(["Внутренний артикул", "", "Название"])
                for code, name in rows:
                    b.active.append([code, "", name])
                buf = BytesIO()
                b.save(buf)
                return update_catalog(buf, db)

            a = ("220001", "Резистор 4K7")
            b = ("290002", "Конденсатор 10pF")
            rebuild(a)
            self.assertEqual(rebuild(b, a)["added"], 1)
            self.assertEqual(rebuild(a, b)["unchanged"], 2)
            snapshot = db.read_bytes()
            for rows in [
                (a,),
                (a, b, b),
                (a, b, ("290002", "Микросхема")),
                (a, ("290002", "Конденсатор 12pF")),
                (a, ("290002", "Диод")),
            ]:
                with self.assertRaises(ValueError):
                    rebuild(*rows)
                self.assertEqual(db.read_bytes(), snapshot)
                self.assertEqual(reference(db).read_bytes(), snapshot)
            db.unlink()
            with self.assertRaises(ValueError):
                rebuild(a)
            self.assertFalse(db.exists())
            self.assertEqual(rebuild(a, b)["unchanged"], 2)
            altered = read(db)
            altered[0]["specs"]["resistance"]["value"] = "1"
            db.write_text(json.dumps(altered), encoding="utf8")
            with self.assertRaisesRegex(ValueError, "рабочей базе"):
                rebuild(a, b)

    def test_reparse_approval(self):
        from io import BytesIO

        from b4pn.catalog import reparse
        from b4pn.catalog.import_catalog import update_catalog
        from b4pn.excel_io import Workbook
        from b4pn.storage.catalog import reference
        from b4pn.storage.json_io import save_json

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"
            b = Workbook()
            b.active.append(["Внутренний артикул", "", "Название"])
            for code in ("220001", "240002"):
                b.active.append([code, "", "Резистор 4K7"])
            src = BytesIO()
            b.save(src)
            update_catalog(src, db)
            old = read(db)
            for x in old:
                x["specs"]["resistance"]["value"] = "47"
            for path in (db, reference(db)):
                save_json(path, old)
            update_catalog(src, db)
            self.assertEqual(read(db), old)
            result = reparse.plan(db)[1]
            self.assertEqual(len(result["changes"]), 2)
            self.assertEqual(read(db), old)
            reparse.apply(db, result["token"], ["240002"])
            self.assertEqual(read(db)[0], old[0])
            self.assertEqual(read(db)[1]["specs"]["resistance"]["value"], "4700")
            self.assertEqual(read(db), read(reference(db)))
            with self.assertRaises(ValueError):
                reparse.apply(db, result["token"], ["220001"])
            update_catalog(src, db)
            self.assertEqual(len(reparse.plan(db)[1]["changes"]), 1)

    def test_mixed_catalog(self):
        from io import BytesIO

        from b4pn.catalog.import_catalog import collect
        from b4pn.excel_io import Workbook, load_workbook
        from b4pn.supply.batch import match_file

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"
            items, _ = collect(
                [
                    {"A": "240001", "C": "OSC 25MHz 10ppm 3.3V"},
                    {"A": "240002", "C": "XTAL 25MHz 10ppm"},
                    {"A": "240003", "C": "Кабель 10M"},
                ]
            )
            write(items, db)
            self.assertEqual(set(read(db)[2]), {"pn", "name"})
            book = Workbook()
            for name in ("Название", "Кварцевый генератор 25 МГц", "Кабель 10M", "XTAL 25MHz"):
                book.active.append([name])
            src, out = BytesIO(), BytesIO()
            book.save(src)
            match_file(src, out, db)
            self.assertEqual(
                [c.value for c in load_workbook(out).active["B"][1:]],
                ["240001", "240003", "240002"],
            )
