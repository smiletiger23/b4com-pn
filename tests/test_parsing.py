import unittest

from b4pn.domain import is_virtual, parse, query_marking, search

sample = "| 3300PF 10% 25V X7R 0402,   MURATA,R |"


class ParsingTests(unittest.TestCase):
    def test_numeric_prefix_and_alternative_package(self):
        row = parse("10000 Ом 0603 (0201) хвост")
        self.assertEqual(set(row), {"specs", "unknown"})
        self.assertEqual(row["specs"]["resistance"], {"value": "10000", "unit": "Ω"})
        self.assertEqual(row["specs"]["package"], "0603")
        self.assertEqual(row["specs"]["package_alt"], "0201")
        self.assertEqual(row["unknown"], "ХВОСТ")
        self.assertEqual(parse("01005 10 Ом")["specs"]["package"], "01005")
        self.assertEqual(parse("12345 Резистор 10К")["unknown"], "12345")

    def test_bare_model_is_searchable_without_assigning_a_family(self):
        model = "STM32F103C8T6"
        self.assertEqual(query_marking(model), (None, model))
        self.assertEqual(parse(model)["unknown"], model)
        self.assertEqual(parse("Микросхема " + model)["specs"]["marking"], model)

    def test_resistance_field_depends_on_component_and_units(self):
        for name in ("Дроссель 90 Ом 20 мОм", "Бусина 20 мОм 90 Ом"):
            with self.subTest(name=name):
                specs = parse(name)["specs"]
                self.assertEqual(specs["impedance"], {"value": "90", "unit": "Ω"})
                self.assertEqual(specs["dc_resistance"], {"value": "0.02", "unit": "Ω"})
        capacitor = parse("Конденсатор 10 мкФ 20 мОм")
        self.assertEqual(capacitor["specs"]["esr"], {"value": "0.02", "unit": "Ω"})
        with self.assertRaisesRegex(ValueError, "Смешаны ёмкость и сопротивление"):
            parse("Конденсатор 10 мкФ 20 Ом")

    def test_supplier_number_is_part_of_description(self):
        from b4pn.domain.classification import query_specs

        self.assertEqual(parse("100000 Гц")["specs"]["frequency"]["value"], "100000")
        self.assertEqual(query_specs("100000 Ом")["resistance"]["value"], "100000")
        self.assertEqual(parse("1234567 Разъём")["specs"]["marking"], "1234567")
        self.assertEqual(parse("Резистор 0603")["specs"], {"kind": "Резистор", "package": "0603"})

    def test_sample(self):
        r = parse(sample)
        self.assertEqual(parse("293233")["unknown"], "293233")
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
        for s in ["3,3 нФ 0402", "0.0033uF 25В", "3n3 ±10%"]:
            self.assertEqual(search(rows, parse(s)), rows)
        for s in ["3300PF 0603", "3.3nF 50V", "3.3nF 1W", "R", "330 Ом"]:
            self.assertFalse(search(rows, parse(s)))

    def test_resistor(self):
        for s in ["4K7", "4,7 кОм", "4700Ω"]:
            self.assertEqual(parse(s)["specs"]["resistance"]["value"], "4700")

    def test_conflict(self):
        with self.assertRaises(ValueError):
            parse("10pF 22pF")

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

    def test_virtual(self):
        from b4pn.catalog.importer import collect

        for code, expected in [
            ("240001", True),
            ("293233", True),
            ("229999", False),
            ("124000", False),
        ]:
            self.assertEqual(is_virtual(code), expected)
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
        from b4pn.catalog.importer import collect

        names = [
            "Предохранитель самовосстанавливающийся 0,75А 6В 0,18Ом SMD",
            "Предохранитель самовосстанавливающийся 5А 6В 40мОм SMD",
        ]
        rows, review = collect([{"A": code, "C": name} for code, name in zip(["222141", "222162"], names)])
        self.assertFalse(review)
        self.assertEqual(len(search(rows, parse("Предохранитель"))), 2)
        self.assertEqual(search(rows, parse("Резистор 40мОм")), [])
        self.assertEqual(search(rows, parse("FUSE 5A 6V 40mOhm"))[0]["pn"], "222162")
        self.assertEqual(rows[0]["specs"]["resistance"]["value"], "0.18")

    def test_quartz(self):
        osc = parse("OCXO 25MHZ +-1PPB 15PF 3.3V1.1PS HCMOS SMD22X25.4 RAKON")["specs"]
        self.assertEqual(osc["kind"], "Кварцевый генератор")
        self.assertEqual(osc["frequency"]["value"], "25000000")
        self.assertEqual(osc["ppm"]["value"], "0.001")
        self.assertEqual(osc["jitter_fs"]["value"], "1100")
        self.assertEqual(osc["dimensions"], "22 × 25.4")
        self.assertEqual(parse("Кварцевый резонатор 25 МГц 10 пФ")["specs"]["kind"], "Кварцевый резонатор")
        self.assertEqual(
            parse("Кварцевый генератор 12,8 МГц 3,3В")["specs"]["frequency"]["value"], "12800000"
        )

    def test_model_numbers(self):
        from b4pn import domain as pn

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

    def test_diode_led_connector(self):
        from b4pn.domain import query_marking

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
