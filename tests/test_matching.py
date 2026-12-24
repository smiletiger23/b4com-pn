"""Контракт индекса, работающего без каталогов на диске."""

import unittest
from copy import deepcopy

from b4pn.domain import Markings, Matcher, parse
from b4pn.domain.schema import FIELDS, FIELDS_BY_KIND, MPN_LABELS, MPN_UNITS, UNITS


class MatcherTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            dict(pn=code, name="Резистор 4K7 1% 0402", **parse("Резистор 4K7 1% 0402"))
            for code in ("240001", "220001")
        ]

    def test_marking_limit_preserves_exact_matches_and_separators_matter(self):
        rows = [
            dict(pn=pn, name=f"Микросхема {model}", **parse(f"Микросхема {model}"))
            for pn, model in [("240003", "LM358DR"), ("240002", "LM358DR"), ("240001", "LM358D")]
        ]
        index = Markings(rows)
        self.assertEqual(index.find("lm358dr", limit=1), [(100, rows[1]), (100, rows[0])])
        self.assertEqual(index.find("LM358-DR", minimum=99), [(99, rows[1]), (99, rows[0])])
        self.assertEqual(index.find("LM358-DR", minimum=100), [])
        hits, suggestions = Matcher(rows).candidates("LM358-DR")
        self.assertEqual(hits, [])
        self.assertEqual([item["pn"] for item in suggestions], ["240002", "240003", "240001"])

    def test_independent_filters_on_same_input(self):
        before = deepcopy(self.rows)
        virtual = Matcher(self.rows, virtual_only=True)
        real = Matcher(iter(self.rows), real_only=True)
        for matcher, code in ((virtual, "240001"), (real, "220001")):
            hits, _ = matcher.candidates("4K7 1% 0402")
            self.assertEqual([row["pn"] for row in hits], [code])
        self.assertEqual(self.rows, before)

    def test_options_are_not_shared(self):
        first = Matcher(self.rows)
        first.cfg["required"]["Резистор"] = ["power"]
        self.assertNotIn("Резистор", Matcher(self.rows).cfg["required"])
        with self.assertRaises(ValueError):
            Matcher(self.rows, virtual_only=True, real_only=True)

    def test_field_contract(self):
        for kind, fields in FIELDS_BY_KIND.items():
            self.assertEqual(fields[: len(FIELDS[kind])], FIELDS[kind])
            self.assertEqual(len(fields), len(set(fields)), kind)
            self.assertFalse(set(fields) - MPN_LABELS.keys(), kind)
        self.assertEqual(UNITS, {k: MPN_UNITS[k] for k in UNITS})
