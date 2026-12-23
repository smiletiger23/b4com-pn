"""Контракт индекса, работающего без каталогов на диске."""

import unittest
from copy import deepcopy

from b4pn.domain import Matcher, parse
from b4pn.domain.schema import FIELDS, FIELDS_BY_KIND, MPN_LABELS, MPN_UNITS, UNITS


class MatcherTests(unittest.TestCase):
    def setUp(self):
        self.rows = [parse(code + " Резистор 4K7 1% 0402") for code in ("240001", "220001")]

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
