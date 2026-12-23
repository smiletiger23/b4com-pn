"""Границы пакетов и доступность ресурсов после переноса исходников."""
import ast
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from b4pn.paths import RESOURCE_ROOT
from b4pn.storage.data_paths import ROOT
from b4pn.web.webapp import ASSETS, DECODER_PANEL
from build_release import stage_sources


class LayoutTests(unittest.TestCase):
    def test_resource_paths(self):
        self.assertEqual(ROOT, Path(__file__).resolve().parents[1])
        self.assertEqual(RESOURCE_ROOT, ROOT)
        self.assertTrue(DECODER_PANEL.is_file())
        for file, _ in ASSETS.values():
            self.assertTrue(file.is_file(), file)
        for name in ("resources/catalog_aliases.json", "xlsx_lib.zip"):
            self.assertTrue((ROOT / name).is_file(), name)

    def test_dependencies(self):
        package = ROOT / "b4pn"
        for path in package.rglob("*.py"):
            if path.is_relative_to(package / "web"):
                continue
            tree = ast.parse(path.read_text(encoding="utf8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                    if node.module == "b4pn":
                        names.extend("b4pn." + item.name for item in node.names)
                elif isinstance(node, ast.Import):
                    names = [item.name for item in node.names]
                else:
                    continue
                for name in names:
                    self.assertFalse(name.startswith("b4pn.web"), (path, name))
                    area = path.relative_to(package).parts[0]
                    if area in ("knowledge", "catalog"):
                        self.assertFalse(name.startswith("b4pn.supply"), (path, name))
                    if area == "knowledge":
                        self.assertFalse(name.startswith("b4pn.catalog"), (path, name))
                    if area == "decoder":
                        if isinstance(node, ast.ImportFrom) and node.level == 1:
                            continue
                        self.assertIn(name.split(".")[0], sys.stdlib_module_names)
                    if path.name == "parsing.py":
                        self.assertIn(name.split(".")[0], sys.stdlib_module_names)

    @unittest.skipUnless((ROOT / ".pack/excel").is_dir(), "Нет локальных зависимостей сборки")
    def test_release_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            stage_sources(source, "1.2.3")
            for name in ("data", "archive", "tests", "clean_database.py"):
                self.assertFalse((source / name).exists())
            subprocess.run([sys.executable, "-I", "-B", "-c", """
import sys
sys.path[:0] = ['.', '.pack/excel']
import webapp
from b4pn.web.webapp import ASSETS, DECODER_PANEL, VERSION
assert DECODER_PANEL.is_file()
assert VERSION == '1.2.3'
assert all(path.is_file() for path, _ in ASSETS.values())
"""], cwd=source, check=True)
