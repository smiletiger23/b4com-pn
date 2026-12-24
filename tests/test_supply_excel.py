import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from b4pn.domain import parse
from b4pn.storage.catalog import write

sample = "| 293233 3300PF 10% 25V X7R 0402,   MURATA,R |"


class SupplyExcelTests(unittest.TestCase):
    def test_mappings_survive_update(self):
        from io import BytesIO

        from b4pn.catalog.importer import update_catalog
        from b4pn.excel_io import Workbook
        from b4pn.knowledge.mappings import load_mappings, remember
        from b4pn.supply.batch import match_file

        def sheet(*rows):
            b = Workbook()
            for r in rows:
                b.active.append(r)
            f = BytesIO()
            b.save(f)
            f.seek(0)
            return f

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"
            header = ["Внутренний артикул", "", "Название"]
            real = ["220001", "", "Резистор 4K7"]
            virtual = ["240001", "", "Резистор 4K7"]
            update_catalog(sheet(header, real, virtual), db)
            remember(db, "4K7", "220001")
            update_catalog(sheet(header, real, virtual), db)
            self.assertEqual(load_mappings(db)["4K7"]["pn"], "220001")
            for only, expected in [(False, 1), (True, 1)]:
                stats = match_file(sheet(["Название"], ["4K7"]), BytesIO(), db, virtual_only=only)
                self.assertEqual((stats["one"], stats["remembered"]), (1, expected))
            with self.assertRaisesRegex(ValueError, "220001"):
                update_catalog(sheet(header, virtual), db)
            # Имитируем отдельный каталог без ранее запомненного артикула.
            db = Path(folder) / "other.json"
            update_catalog(sheet(header, virtual), db)
            groups = {}
            stats = match_file(sheet(["Название"], ["4K7"]), BytesIO(), db, review=groups, virtual_only=True)
            self.assertEqual(groups["4K7"]["missing"], "220001")
            self.assertEqual(stats["none"], 1)

    def test_saved_pn_highlight(self):
        from io import BytesIO

        from b4pn.excel_io import Workbook, load_workbook
        from b4pn.supply.batch import match_file

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"
            write([dict(pn=code, name="4K7", **parse("4K7")) for code in ("220001", "240001")], db)
            source = BytesIO()
            b = Workbook()
            for name in ("Название", "A", "B", "C", "A"):
                b.active.append([name])
            b.save(source)
            for only in (True, False):
                out = BytesIO()
                match_file(
                    source,
                    out,
                    db,
                    virtual_only=only,
                    choices={"C": "220001"},
                    mappings={"A": {"pn": "220001"}, "B": {"pn": "240001"}},
                )
                sheet = load_workbook(out).active
                for row in range(2, 6):
                    for col in range(1, 4):
                        fill = sheet.cell(row, col).fill
                        if col == 2 and row in (2, 4, 5):
                            self.assertEqual(fill.fgColor.rgb, "FFE6D9FF")
                        elif (col == 3 and row in (2, 5)) or (col == 2 and row == 3):
                            self.assertEqual((fill.patternType, fill.fgColor.rgb), ("solid", "FFFFFF00"))
                        else:
                            self.assertIsNone(fill.patternType)

    def test_final_excel_colors(self):
        from io import BytesIO

        from b4pn.excel_io import Workbook, load_workbook
        from b4pn.supply.batch import match_file

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"
            write([dict(pn=code, name="4K7", **parse("4K7")) for code in ("240001", "290001")], db)
            book = Workbook()
            for name in ("Название", "4K7", "неизвестно", "4700 Ом", "4.7k", ""):
                book.active.append([name, 1])
            source, out = BytesIO(), BytesIO()
            book.save(source)
            match_file(source, out, db, choices={"4700 Ом": "240001", "4.7k": ""})
            sheet = load_workbook(out).active
            self.assertFalse(sheet["C1"].has_style or sheet["D1"].has_style)
            for row, color in enumerate(["FFFFA500", "FFFF6666", None, "FFFF6666", None], 2):
                cell = sheet.cell(row, 3)
                self.assertEqual(cell.fill.fgColor.rgb if cell.fill.patternType else None, color)
                self.assertIsNone(sheet.cell(row, 4).fill.patternType)
            self.assertIsNone(sheet["C3"].value)
            self.assertEqual(sheet["C4"].value, "240001")

    def test_supply_markings(self):
        from io import BytesIO

        from b4pn.excel_io import Workbook, load_workbook
        from b4pn.supply.batch import match_file

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"
            write(
                [
                    {"pn": "240001", "name": "Микросхема TPS2065DBVT"},
                    {"pn": "220002", "name": "Транзистор 2N7002K"},
                ],
                db,
            )
            b = Workbook()
            for n in ["Название", "tps2065dbvt", "TPS2065DBVR", "MOSFET 2N7002K", "2N7002"]:
                b.active.append([n])
            source, out = BytesIO(), BytesIO()
            b.save(source)
            groups = {}
            match_file(source, out, db, review=groups)
            self.assertEqual(
                [c.value for c in load_workbook(out).active["B"][1:]],
                ["240001", None, "220002", None],
            )
            self.assertEqual(groups["2N7002"]["suggestions"][0]["pn"], "220002")
            groups = {}
            match_file(source, BytesIO(), db, virtual_only=True, review=groups)
            self.assertNotIn("suggestions", groups["2N7002"])

    def test_diode_led_connector_supply(self):
        from io import BytesIO

        from b4pn.excel_io import Workbook, load_workbook
        from b4pn.supply.batch import match_file

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"
            write(
                [
                    {"pn": str(i), "name": name}
                    for i, name in enumerate(
                        ["Диод 1N4148W", "LED WS2812B", "Разъем 1551920-2", "Разъем 1708072025"], 1
                    )
                ],
                db,
            )
            b = Workbook()
            for name in [
                "Название",
                "1N4148W",
                "WS2812B",
                "1551920-2",
                "1708072025",
                "1N4148",
                "Светодиод 1N4148W",
            ]:
                b.active.append([name])
            src, out = BytesIO(), BytesIO()
            b.save(src)
            groups = {}
            match_file(src, out, db, review=groups)
            self.assertEqual(
                [c.value for c in load_workbook(out).active["B"][1:]],
                ["1", "2", "3", "4", None, None],
            )
            self.assertEqual(groups["1N4148"]["suggestions"][0]["pn"], "1")
