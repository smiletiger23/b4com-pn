"""Контракт сегментного декодирования без хранилища и HTTP."""

import unittest

from b4pn.domain import check, decode


class MpnTests(unittest.TestCase):
    def setUp(self):
        self.rule = dict(
            manufacturer="Demo",
            series="RX",
            kind="Резистор",
            enabled=True,
            example="RX4K7",
            segments=[
                dict(type="literal", length=2, value="RX"),
                dict(type="decimal", length=3, field="resistance"),
            ],
            tests=[dict(code="RX4R7", expected={"resistance": "4.7"})],
        )

    def test_example_and_control_code(self):
        results = check(self.rule)
        self.assertEqual([case["errors"] for case in results], [[], []])
        self.assertEqual(decode(self.rule, "RX4K7")["specs"]["resistance"]["value"], "4700")

    def test_unrecognized_code_is_not_complete(self):
        check(self.rule)
        for code in ("TX4K7", "RX4K7X", "RX4K"):
            with self.subTest(code=code):
                result = decode(self.rule, code)
                self.assertFalse(result and result["complete"])
