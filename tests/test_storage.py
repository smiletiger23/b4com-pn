"""Проверяем отказ записи только во временном каталоге."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from b4pn.paths import prepare, sibling
from b4pn.storage import backups
from b4pn.storage.catalog import reference
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json


class StorageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = prepare(Path(temp.name))
        self.rows = [{"pn": "240001", "name": "Резистор 1 кОм"}]
        save_json(self.path, self.rows)
        save_json(reference(self.path), self.rows)

    def test_clean_preserves_decoders(self):
        from scripts.clean_database import clean

        root = self.path.parents[2]
        legacy = root / "data/knowledge/decoders.json"
        save_json(legacy, {"rule": {"series": "RX"}})
        archive = clean(root)
        self.assertEqual(read_json(sibling(self.path, "decoders.json")), {"rule": {"series": "RX"}})
        self.assertFalse(self.path.exists())
        self.assertEqual(read_json(archive / "catalog/components.json"), self.rows)

    def test_serialization_error_keeps_original(self):
        with self.assertRaises(TypeError):
            save_json(self.path, {"invalid": object()})
        self.assertEqual(read_json(self.path), self.rows)
        self.assertFalse(list(self.path.parent.glob("*.tmp")))

    def test_restore_rollback(self):
        name = backups.backup(self.path)
        current = self.rows + [{"pn": "240002", "name": "Резистор 10 кОм"}]
        save_json(self.path, current)
        save_json(reference(self.path), current)
        correction = sibling(self.path, "corrections.json")
        save_json(correction, {"240002": {"note": "Оставить"}})
        failed = False

        def interrupt(file, data):
            nonlocal failed
            if file == reference(self.path) and not failed:
                failed = True
                raise OSError("Тестовый сбой записи")
            save_json(file, data)

        with patch("b4pn.storage.backups.save_json", side_effect=interrupt):
            with self.assertRaisesRegex(OSError, "Тестовый сбой"):
                backups.restore(self.path, name)
        for file in (self.path, reference(self.path)):
            self.assertEqual(read_json(file), current)
        self.assertIn("240002", read_json(correction))

    def test_snapshots_exclude_session_and_logs(self):
        for key in ("session", "progress", "history"):
            save_json(sibling(self.path, key + ".json"), {"private": True})
        save_json(sibling(self.path, "recognition.json"), {"RES1": "RES"})
        name = backups.backup(self.path)
        snapshot = read_json(self.path.parent.parent / "backups" / name)
        self.assertIn("recognition.json", snapshot)
        self.assertFalse({"session.json", "progress.json", "history.json"} & snapshot.keys())

    def test_unknown_name_not_sent_to_backups(self):
        with self.assertRaises(KeyError):
            sibling(self.path, "mappigns.json")
