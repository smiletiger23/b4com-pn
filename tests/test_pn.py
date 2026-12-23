import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from b4pn.parsing import parse, search
from b4pn.storage.records import read, write

sample = "| 293233 3300PF 10% 25V X7R 0402,   MURATA,R |"


class Catalog(unittest.TestCase):
    def test_sample(self):
        r = parse(sample)
        self.assertEqual(r["pn"], "293233")
        self.assertEqual(r["unknown"], "")
        self.assertEqual(
            r["specs"],
            {
                "kind": "Конденсатор",
                "capacitance": {"value": "3300", "unit": "pF"},
                "voltage": {"value": "25", "unit": "V"},
                "tolerance": {"value": "10", "unit": "%"},
                "package": "0402",
                "maker": "MURATA",
                "dielectric": "X7R",
            },
        )

    def test_search(self):
        rows = [parse(sample)]
        for s in ["3,3 нФ 0402", "0.0033uF 25В", "3n3 ±10%", "293233"]:
            self.assertEqual(search(rows, parse(s)), rows)
        for s in ["3300PF 0603", "3.3nF 50V", "3.3nF 1W", "R", "330 Ом"]:
            self.assertFalse(search(rows, parse(s)))

    def test_resistor(self):
        for s in ["4K7", "4,7 кОм", "4700Ω"]:
            self.assertEqual(parse(s)["specs"]["resistance"]["value"], "4700")

    def test_conflict(self):
        with self.assertRaises(ValueError):
            parse("10pF 22pF")

    def test_manual_add_disabled(self):
        from b4pn.web.webapp import process

        with TemporaryDirectory() as folder:
            path = Path(folder) / "components.json"
            for action in ("preview", "add"):
                with self.assertRaisesRegex(ValueError, "XLSX"):
                    process({"action": action, "query": sample}, path)
            self.assertFalse(path.exists())

    def test_large(self):
        self.assertEqual(parse("10000 pF")["specs"]["capacitance"]["value"], "10000")

    def test_real_formats(self):
        for text, key, value, unit in [
            ("RES,THK,0402,100K,1%", "resistance", "100000", "Ω"),
            ("RES,THK,0402,3.3,5%", "resistance", "3.3", "Ω"),
            ("Дроссель 1,8 мГн 4,6А 20% 13 мОм", "inductance", "1800000", "nH"),
            ("Бусина 100 Ом 25% 3 А 40мОм", "dc_resistance", "0.04", "Ω"),
            ("350 мОм 25% 90 Ом 100МГц", "impedance", "90", "Ω"),
            ("8,2 пФ 50В ±0,25пф NP0 0402", "capacitance_tolerance", "0.25", "pF"),
            ("4K7 1/16W", "power", "0.0625", "W"),
            ("4K7 62,5 мВт", "power", "0.0625", "W"),
        ]:
            with self.subTest(text=text):
                self.assertEqual(parse(text)["specs"][key], {"value": value, "unit": unit})

    def test_scope(self):
        from b4pn.catalog.import_catalog import collect

        rows, _ = collect(
            [
                {"A": "1", "C": "Микросхема 10V"},
                {"A": "2", "C": "Сервер 2A"},
                {"A": "3", "C": "3300PF 10% 25V X7R 0402, MURATA,R"},
            ]
        )
        self.assertEqual(
            rows[:2], [{"pn": "1", "name": "Микросхема 10V"}, {"pn": "2", "name": "Сервер 2A"}]
        )
        self.assertEqual(rows[2]["specs"]["kind"], "Конденсатор")

    def test_virtual(self):
        from b4pn.catalog.import_catalog import collect

        for code, expected in [
            ("240001", True),
            ("293233", True),
            ("229999", False),
            ("124000", False),
        ]:
            self.assertEqual(parse(code + " 4K7")["virtual"], expected)
            rows, _ = collect([{"A": code, "C": "Резистор 4K7"}])
            self.assertEqual(rows[0]["virtual"], expected)

    def test_types(self):
        for text, kind in [
            ("4K7", "Резистор"),
            ("3300PF", "Конденсатор"),
            ("0.33uH 5A", "Дроссель"),
            ("100MHz 120OHM", "Ферритовая бусина"),
        ]:
            self.assertEqual(parse(text)["specs"]["kind"], kind)

    def test_fuses(self):
        from b4pn.catalog.import_catalog import collect

        names = [
            "Предохранитель самовосстанавливающийся 0,75А 6В 0,18Ом SMD",
            "Предохранитель самовосстанавливающийся 5А 6В 40мОм SMD",
        ]
        rows, review = collect(
            [{"A": code, "C": name} for code, name in zip(["222141", "222162"], names)]
        )
        self.assertFalse(review)
        self.assertEqual(len(search(rows, parse("Предохранитель"))), 2)
        self.assertEqual(search(rows, parse("Резистор 40мОм")), [])
        self.assertEqual(search(rows, parse("FUSE 5A 6V 40mOhm"))[0]["pn"], "222162")
        self.assertEqual(rows[0]["specs"]["resistance"]["value"], "0.18")

    def test_mappings_survive_update(self):
        from io import BytesIO

        from b4pn.supply.batch import load_mappings, match_file, remember
        from b4pn.excel_io import Workbook
        from b4pn.catalog.import_catalog import update_catalog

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
            stats = match_file(
                sheet(["Название"], ["4K7"]), BytesIO(), db, review=groups, virtual_only=True
            )
            self.assertEqual(groups["4K7"]["missing"], "220001")
            self.assertEqual(stats["none"], 1)

    def test_saved_pn_highlight(self):
        from io import BytesIO

        from b4pn.supply.batch import load_workbook, match_file
        from b4pn.excel_io import Workbook

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"
            write([parse(code + " 4K7") for code in ("220001", "240001")], db)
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
                            self.assertEqual(
                                (fill.patternType, fill.fgColor.rgb), ("solid", "FFFFFF00")
                            )
                        else:
                            self.assertIsNone(fill.patternType)

    def test_final_excel_colors(self):
        from io import BytesIO

        from b4pn.supply.batch import load_workbook, match_file
        from b4pn.excel_io import Workbook

        with TemporaryDirectory() as folder:
            db = Path(folder) / "components.json"
            write([parse(code + " 4K7") for code in ("240001", "290001")], db)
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

    def test_integrity(self):
        import json
        from io import BytesIO

        from b4pn.excel_io import Workbook
        from b4pn.catalog.import_catalog import update_catalog
        from b4pn.storage.integrity import reference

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
        from b4pn.excel_io import Workbook
        from b4pn.catalog.import_catalog import update_catalog
        from b4pn.storage.integrity import reference, save_json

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

    def test_quartz(self):
        osc = parse("OCXO 25MHZ +-1PPB 15PF 3.3V1.1PS HCMOS SMD22X25.4 RAKON")["specs"]
        self.assertEqual(osc["kind"], "Кварцевый генератор")
        self.assertEqual(osc["frequency"]["value"], "25000000")
        self.assertEqual(osc["ppm"]["value"], "0.001")
        self.assertEqual(osc["jitter_fs"]["value"], "1100")
        self.assertEqual(osc["dimensions"], "22 × 25.4")
        self.assertEqual(
            parse("Кварцевый резонатор 25 МГц 10 пФ")["specs"]["kind"], "Кварцевый резонатор"
        )
        self.assertEqual(
            parse("Кварцевый генератор 12,8 МГц 3,3В")["specs"]["frequency"]["value"], "12800000"
        )

    def test_mixed_catalog(self):
        from io import BytesIO

        from b4pn.supply.batch import load_workbook, match_file
        from b4pn.excel_io import Workbook
        from b4pn.catalog.import_catalog import collect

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

    def test_model_numbers(self):
        from b4pn import parsing as pn

        for name, model in [
            (
                "Микросхема SWITECH I/F MUX DS100MB203SQ/NOPB 2.5/3.3V WQFN54 TI",
                "DS100MB203SQ/NOPB",
            ),
            ("Транзистор MOSFET N-CH BSS138G-AE2-R 50V 0.22A SOT23 UTC", "BSS138G-AE2-R"),
            ("IC,EEPROM,SO8,64Kb,0.4/1MHz AT24C64D-SSHM-T", "AT24C64D-SSHM-T"),
            ("Транзистор 2N7002K 60V 0.3A SOT-23", "2N7002K"),
            ("Микросхема LM358 (Main CS4148)", "LM358"),
            ("Транзистор полевой 30В 0,5А SOT-23S", None),
        ]:
            self.assertEqual(pn.parse(name)["specs"].get("marking"), model)
        self.assertGreater(
            pn.marking_rank("TPS2065DBVT", "TPS2065DBVT"),
            pn.marking_rank("TPS2065DBVT", "TPS2065DBVR"),
        )

    def test_supply_markings(self):
        from io import BytesIO

        from b4pn.supply.batch import load_workbook, match_file
        from b4pn.excel_io import Workbook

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

    def test_diode_led_connector(self):
        from b4pn.parsing import query_marking

        for text, kind, marking in [
            ("Диод 1N4148W 75V 0.15A SOD123", "Диод", "1N4148W"),
            ("TVS ARRAY AZC299-02S.R7G 5V 5uA SOT23-6", "Диод", "AZC299-02S.R7G"),
            ("Диод Шоттки 30В 5А DO-214AB", "Диод", None),
            ("Светодиод зеленый 0603 LTST-C193KGKT-5A", "Светодиод", "LTST-C193KGKT-5A"),
            ("LED SMD R T 20MA19-217/R6C-P1Q2/3T", "Светодиод", "19-217/R6C-P1Q2/3T"),
            ("Светодиод 630nm 20mA 0603", "Светодиод", None),
            ("Разъем RJ45 LED 8P8C SMD", "Разъём", None),
            ("Вилка 3-6318491-6", "Разъём", "3-6318491-6"),
            ("Гнездо 1708072025", "Разъём", "1708072025"),
            ("CONN 8PX2R P2.54 H7.5 SMD16", "Разъём", None),
        ]:
            with self.subTest(text=text):
                self.assertEqual(query_marking(text), (kind, marking))

    def test_diode_led_connector_supply(self):
        from io import BytesIO

        from b4pn.supply.batch import load_workbook, match_file
        from b4pn.excel_io import Workbook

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
