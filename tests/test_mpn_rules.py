"""Проверки дешифратора без веб-сервера и рабочего каталога."""

from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from b4pn.storage.mpn_rules import process


class MpnRulesTests(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.file = Path(folder.name) / "rules.json"
        self.rule = dict(
            manufacturer="Test",
            series="R",
            kind="Резистор",
            enabled=True,
            mode="lookup",
            entries={"001": {"resistance": "100"}},
        )
        self.key = process(self.file, dict(op="save", rule=self.rule))["id"]

    def test_full_code(self):
        (result,) = process(self.file, dict(op="search", input="Test 001"))
        self.assertEqual(result["specs"]["resistance"], {"value": "100", "unit": "Ω"})
        for code in ("1", "0001", "001-A"):
            self.assertEqual(process(self.file, dict(op="search", input=code)), [])

    def test_stale_edit_keeps_library(self):
        before = self.file.read_bytes()
        with self.assertRaises(ValueError):
            process(self.file, dict(op="delete", id=self.key, revision="old"))
        self.assertEqual(self.file.read_bytes(), before)

    def test_catalog_callback(self):
        saved = process(self.file, dict(op="list"))["rules"][self.key]
        data = dict(op="match", code="001", mode="real", id=self.key, revision=saved["revision"])
        result = process(self.file, data, match_candidates=lambda specs, mode: (specs["kind"], mode))
        self.assertEqual(result, ("Резистор", "real"))
