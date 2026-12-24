from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from b4pn import domain as pn
from b4pn.excel_io import Workbook, load_workbook
from b4pn.storage.catalog import write
from b4pn.storage.preferences import preferences
from b4pn.supply.matching import SupplyMatcher
from b4pn.web import server as webapp


def catalog_row(code, name):
    return dict(pn=code, name=name, virtual=pn.is_virtual(code), specs=pn.parse(name)["specs"])


class MatchingOptions(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "components.json"
        write([catalog_row("220001", "Резистор 4K7"), catalog_row("240001", "Резистор 4K7")], self.db)

    def test_numeric_query_skips_description_and_nominal_search(self):
        from unittest.mock import patch

        write(
            [
                catalog_row("100000", "Резистор 4K7"),
                catalog_row("00100000", "Резистор 100 кОм"),
                catalog_row("220003", "Конденсатор 100000 пФ"),
            ],
            self.db,
        )

        def codes(query):
            return [r["pn"] for r in webapp.process({"query": query}, self.db)["items"]]

        with (
            patch.object(pn, "parse", side_effect=AssertionError),
            patch.object(pn, "query_marking", side_effect=AssertionError),
        ):
            self.assertEqual(codes(" 100000 "), ["100000"])
            self.assertEqual(codes("00100000"), ["00100000"])
            self.assertEqual(codes("10000"), [])
        self.assertEqual(codes("100000 Ом"), ["00100000"])
        self.assertEqual(codes("Резистор 100000"), ["00100000"])
        self.assertEqual(codes("100000 пФ"), ["220003"])

    def test_numeric_query_prioritizes_pn_and_ranks_markings(self):
        code = "12345678"
        similar = "12345679"
        score = pn.marking_rank(code, similar)
        write(
            [
                catalog_row("220002", "Разъём " + similar),
                catalog_row("220001", "Разъём " + code),
                catalog_row(code, "Разъём " + code),
            ],
            self.db,
        )
        webapp.process(dict(action="preferences", minimum=score), self.db)
        items = webapp.process(dict(query=code), self.db)["items"]
        self.assertEqual([row["pn"] for row in items], [code, "220001", "220002"])
        self.assertEqual([row["similarity"] for row in items[1:]], [100, score])
        self.assertTrue(items[2]["diff"])
        sorted_items = webapp.process(dict(query=code, sort="pn", desc=True), self.db)["items"]
        self.assertEqual(sorted_items[0]["pn"], code)
        webapp.process(dict(action="preferences", minimum=score + 1), self.db)
        self.assertEqual(webapp.process(dict(query=code), self.db)["count"], 2)
        self.assertEqual([r["pn"] for r in webapp.process(dict(query=similar), self.db)["items"]], ["220002"])

    def test_dielectric(self):
        for value in ("NP0", "C0G", "c0g", "np0"):
            row = pn.parse("100pF " + value)
            self.assertEqual(row["specs"]["dielectric"], "C0G")
            row["specs"]["dielectric"] = value
            self.assertTrue(pn.search([row], pn.parse("100pF C0G")))
            self.assertFalse(pn.search([row], pn.parse("100pF X7R")))

    def test_filter_and_memory(self):
        matcher = SupplyMatcher(self.db, False, {"4K7": {"pn": "240001"}}, real_only=True)
        self.assertEqual([r["pn"] for r in matcher.candidates("4K7")[0]], ["220001"])
        self.assertEqual(matcher.resolve("4K7", 2, {}, {})[0][0]["pn"], "240001")
        self.assertEqual(matcher.resolve("4K7", 2, {}, {"4K7": "220001"})[0][0]["pn"], "220001")

    def test_ignored_primary(self):
        write([catalog_row("220001", "Резистор 4K7 1%")], self.db)
        matcher = SupplyMatcher(self.db, False, {}, {"Резистор": ["resistance"]})
        self.assertTrue(matcher.candidates("10K 1%")[0])
        self.assertFalse(matcher.candidates("10K")[0])

    def test_export_keeps_rules(self):
        book = Workbook()
        for text in ("Название", "Резистор 4K7 0.25W", "???"):
            book.active.append([text])
        data = BytesIO()
        book.save(data)

        def start():
            return webapp.start_supply(self.db, data.getvalue(), "", False, True)

        self.assertEqual(start()[1]["stats"]["one"], 1)
        preferences(self.db, {"Резистор": {"power": "strict"}})
        self.assertEqual(start()[1]["stats"]["one"], 0)
        preferences(self.db, {"Резистор": ["power"]})
        job, result = start()
        self.assertEqual(result["stats"]["one"], 1)
        preferences(self.db, {"Резистор": {"power": "strict"}})
        sheet = load_workbook(BytesIO(job.export(self.db, {"???": "240001"}))).active
        self.assertEqual(sheet["B2"].value, "220001")
        self.assertEqual(sheet["B3"].value, "240001")

    def test_missing_is_not_a_wildcard_for_known_values(self):
        write(
            [
                catalog_row("220001", "4K7"),
                catalog_row("220002", "4K7 0.25W"),
                catalog_row("220003", "4K7 0.5W"),
                catalog_row("220004", "10K"),
            ],
            self.db,
        )
        for mode, expected in [
            ("strict", ["220002"]),
            ("missing", ["220001", "220002"]),
            ("ignore", ["220001", "220002", "220003"]),
        ]:
            matcher = SupplyMatcher(self.db, False, {}, {"Резистор": {"power": mode}})
            hits, _ = matcher.candidates("4K7 0.25W")
            self.assertEqual([row["pn"] for row in hits], expected)

    def test_missing_nominal(self):
        write([catalog_row("220001", "Резистор 1%"), catalog_row("220002", "10K 1%")], self.db)
        matcher = SupplyMatcher(self.db, False, {}, {})
        self.assertEqual([r["pn"] for r in matcher.candidates("4K7 1%")[0]], ["220001"])
        self.assertFalse(matcher.candidates("4K7")[0])

    def test_tcr(self):
        for suffix in ("100ppm", "±100 ppm/°C", "100PPMK", "100ppm/℃", "100PPM/#"):
            fields = pn.parse("RES 4K7 1/16W" + suffix)["specs"]
            self.assertEqual(fields["tcr"], {"value": "100", "unit": "ppm/°C"})
            self.assertEqual(fields["power"]["value"], "0.0625")
        self.assertEqual(pn.parse("RES 10R - 300~+500ppm/℃")["specs"]["tcr"]["value"], "-300…+500")
        self.assertNotIn("tcr", pn.parse("RES 10R 1/16200PPM/")["specs"])

    def test_old_rules(self):
        self.assertEqual(
            preferences(self.db, {"Резистор": ["frequency", "power"]}), {"Резистор": {"power": "ignore"}}
        )

    def test_catalog_values(self):
        rows = [catalog_row(str(240000 + i), "4K7 0.25W") for i in range(42)]
        rows.extend([catalog_row("220001", "4K7"), catalog_row("220002", "4K7 0.5W")])
        write(rows, self.db)
        query = dict(kind="Резистор", field="power", page=1)
        result = webapp.process(query, self.db)
        self.assertEqual(result["count"], 43)
        self.assertEqual(len(result["items"]), 3)
        self.assertEqual(result["values"], {"0.25 W": 42, "0.5 W": 1, "": 1})
        query.update(virtual="no", fieldValue="=")
        self.assertEqual(webapp.process(query, self.db)["items"][0]["pn"], "220001")
        query.update(fieldValue="=0.5 W", query="4K7")
        self.assertEqual(webapp.process(query, self.db)["items"][0]["pn"], "220002")

    def test_catalog_multiple(self):
        write(
            [
                catalog_row(code, name)
                for code, name in (
                    ("240001", "10K 1% 0402"),
                    ("240002", "10K 5% 0402"),
                    ("240003", "10K 1% 0603"),
                    ("240004", "4K7 1% 0402"),
                )
            ],
            self.db,
        )
        filters = dict(resistance="=10000 Ω", tolerance="=1 %", package="=0402")
        result = webapp.process(dict(filters=filters, kind="Резистор"), self.db)
        self.assertEqual([r["pn"] for r in result["items"]], ["240001"])
        self.assertEqual(result["options"]["package"], {"0402": 1, "0603": 1})

    def test_catalog_headers(self):
        from b4pn.catalog.importer import records

        book = Workbook()
        book.active.append(["Титульный лист"])
        sheet = book.create_sheet()
        sheet.append(["Выгрузка"])
        sheet.append(["Название", " Внутренний артикул ", "Штрихкод"])
        sheet.append(["Резистор", "001234", "999999"])
        buf = BytesIO()
        book.save(buf)
        self.assertEqual(list(records(buf)), [{"C": "Резистор", "A": "001234", "_row": 3}])
        sheet.cell(2, 3, "Внутренний артикул")
        buf = BytesIO()
        book.save(buf)
        with self.assertRaisesRegex(ValueError, "несколько"):
            list(records(buf))

    def test_import_http_errors(self):
        import json
        import threading
        from http.client import HTTPConnection

        original = self.db.read_bytes()
        book = Workbook()
        for row in [["PN", "Название"], ["220001", "A"], ["220001", "B"]]:
            book.active.append(row)
        buf = BytesIO()
        book.save(buf)
        with webapp.server(path=self.db) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                for body, expected in [(buf.getvalue(), "дубли"), (b"invalid", "структуру XLSX")]:
                    client = HTTPConnection("127.0.0.1", server.server_port, timeout=5)
                    try:
                        client.request("POST", "/update", body, {"Origin": server.url, "X-PN": "xlsx"})
                        response = client.getresponse()
                        self.assertEqual(response.status, 400)
                        self.assertIn(expected, json.loads(response.read())["error"])
                        self.assertEqual(self.db.read_bytes(), original)
                    finally:
                        client.close()
            finally:
                server.shutdown()
                worker.join()

    def test_clean_import_known_alias(self):
        from b4pn.catalog.importer import update_catalog

        db = self.db.with_name("fresh.json")
        book = Workbook()
        book.active.append(["Название", "Внутренний артикул"])
        for name in ["B4T-CS2148P-4D-AC 1БП", "CS2148P-4D-AC Коммутатор сетей Ethernet"]:
            book.active.append([name, "B4T-CS2148P-4D-AC"])
        buf = BytesIO()
        book.save(buf)
        self.assertEqual(update_catalog(buf, db)["count"], 1)
        self.assertEqual(update_catalog(buf, db)["unchanged"], 1)

    def test_diagnostics_persist_after_reimport(self):
        from b4pn.catalog.importer import update_catalog

        db = self.db.with_name("new.json")
        book = Workbook()
        for row in [
            ["PN", "Название"],
            ["240001", "Резистор 4K7"],
            ["240002", "Резистор 4K7 10K"],
            ["240003", "Винт М3"],
            [None, "Без номера"],
        ]:
            book.active.append(row)
        buf = BytesIO()
        book.save(buf)
        for _ in range(2):
            update_catalog(buf, db)
            result = webapp.process(dict(action="diagnostics"), db)
            self.assertEqual(
                result["counts"],
                dict(total=3, parsed=1, partial=0, errors=1, possible=0, unsupported=1, empty=2, missing=1),
            )
            self.assertEqual(result["items"][0]["pn"], "240002")
            self.assertEqual(
                webapp.process(dict(action="diagnostics", group="missing"), db)["items"][0]["row"], 5
            )

    def test_structured_fallback(self):
        from b4pn.catalog import reparse
        from b4pn.catalog.importer import collect

        name = "Вилка на плату 2х5 шаг 2,54мм угловая"
        rows, review = collect([{"A": "240001", "C": name}])
        self.assertFalse(review)
        self.assertEqual(reparse.analyze(rows[0])[0], "partial")
        spec = rows[0]["specs"]
        self.assertEqual((spec["contacts"], spec["rows"], spec["pitch"]["value"]), ("10", "2", "2.54"))
        self.assertNotIn("marking", spec)
        write(rows, self.db)
        matcher = SupplyMatcher(self.db, False, {})
        hits, hints = matcher.candidates("Вилка 2x5 шаг 2.54мм")
        self.assertFalse(hits)
        self.assertEqual(hints[0]["pn"], "240001")
        self.assertEqual(matcher.candidates("Вилка 2x5 шаг 1.27мм"), ([], []))
        self.assertEqual(matcher.candidates(name)[0][0]["pn"], "240001")

    def test_descriptor_units(self):
        connector = pn.parse("1CONN MICRO-FIT 12PX2R P3 H9.9180M 5A/250V SMD24 DST-CONN")["specs"]
        self.assertEqual(connector["contacts"], "24")
        self.assertEqual(connector["pitch"]["value"], "3")
        self.assertEqual(connector["voltage"]["value"], "250")
        self.assertEqual(pn.parse("Диод TVS 3В 0,5мкА")["specs"]["current"]["value"], "0.0000005")
        self.assertEqual(
            pn.parse("Светодиод зеленый 525 нм 247 мкд 0603 SMD")["specs"]["wavelength"]["value"], "525"
        )
        self.assertEqual(pn.parse("Транзистор полевой 30В 0,5А SOT-23S")["specs"]["current"]["value"], "0.5")

    def test_models_and_compact_values(self):
        for name, model in [
            ("Микросхема USB2514B-I/M2", "USB2514B-I/M2"),
            ("Диод TVS PSOT03C-LF-T7 3.3V", "PSOT03C-LF-T7"),
            ("Кварцевый генератор FK5000037", "FK5000037"),
            ("Микросхема К1986ВЕ92QI", "К1986ВЕ92QI"),
            ("Предохранитель MF-NSMF200", "MF-NSMF200"),
        ]:
            self.assertEqual(pn.parse(name)["specs"]["marking"], model)
            self.assertEqual(pn.query_marking(name)[1], model)
        self.assertEqual(
            pn.parse("CAP,CER,0402,5.1pF,0.25pF")["specs"]["capacitance_tolerance"]["value"], "0.25"
        )
        self.assertEqual(pn.parse("RES,MTL,1206,0.004,1%")["specs"]["resistance"]["value"], "0.004")
        self.assertEqual(pn.parse("IND,FB,0603,600,25%")["specs"]["impedance"]["value"], "600")

    def test_marking_diff(self):
        for query, model, left, right in [
            ("TPS2065DBVR", "TPS2065DBVT", "R", "T"),
            ("2N7002", "2N7002K", "", "K"),
            ("AB-123", "AB123", "-", ""),
            ("ABC123", "abc123", "", ""),
            ("XY12AB34", "XY23AB56", "1" + "34", "3" + "56"),
        ]:
            parts = pn.marking_diff(query, model)
            for side, (source, changed) in enumerate([(query, left), (model, right)]):
                self.assertEqual("".join(p[side] for p in parts), source)
                self.assertEqual("".join(p[side] for p in parts if p[2]), changed)

    def test_minimum_similarity(self):
        from b4pn.storage.preferences import settings

        write([catalog_row("240001", "Микросхема TPS2065DBVT")], self.db)
        name = "TPS9876XYZ"
        self.assertEqual(settings(self.db)[1], 10)
        hits, hints = SupplyMatcher(self.db, False, {}).candidates(name)
        self.assertFalse(hits)
        score = hints[0]["score"]
        self.assertTrue(10 <= score < 65)
        for minimum, count in [(score, 1), (score + 1, 0), (100, 0)]:
            webapp.process(dict(action="preferences", minimum=minimum), self.db)
            self.assertEqual(webapp.process(dict(query=name), self.db)["count"], count)
            matcher = SupplyMatcher(self.db, False, {})
            self.assertEqual(len(matcher.candidates(name)[1]), count)
            self.assertTrue(matcher.candidates("TPS2065DBVT")[0])
        self.assertEqual(webapp.process(dict(query="TPS2065"), self.db)["count"], 0)
        with self.assertRaises(ValueError):
            settings(self.db, minimum=101)
