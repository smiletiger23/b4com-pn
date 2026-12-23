"""Границы пакетов и доступность ресурсов после переноса исходников."""

import ast
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from b4pn.paths import RESOURCE_ROOT, ROOT
from b4pn.web.server import ASSETS, DECODER_PANEL
from scripts.build_release import stage_sources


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
                    if area == "storage":
                        self.assertFalse(
                            name.startswith(("b4pn.knowledge", "b4pn.catalog", "b4pn.supply")), (path, name)
                        )
                    if area == "domain":
                        if isinstance(node, ast.ImportFrom) and node.level == 1:
                            continue
                        self.assertIn(name.split(".")[0], sys.stdlib_module_names, path)

    def test_search_does_not_load_excel(self):
        subprocess.run(
            [
                sys.executable,
                "-B",
                "-S",
                "-c",
                """
import sys
from b4pn.catalog.search import search_page
from b4pn.supply.matching import SupplyMatcher
assert "openpyxl" not in sys.modules
""",
            ],
            cwd=ROOT,
            check=True,
        )

    def test_domain_runs_outside_application(self):
        import shutil

        with tempfile.TemporaryDirectory() as folder:
            shutil.copytree(
                ROOT / "b4pn/domain", Path(folder) / "parts", ignore=shutil.ignore_patterns("__pycache__")
            )
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-S",
                    "-B",
                    "-c",
                    """
import sys
sys.path.insert(0, ".")
import parts
from parts.schema import FIELDS, FIELDS_BY_KIND
row = parts.parse("Резистор 4K7 1% 0402")["specs"]
assert row["resistance"]["value"] == "4700"
assert parts.compare_specs(row, row, {}, parts.normalize_weights({})) == (100, {})
rule = dict(mode="lookup", manufacturer="Example", series="RX", enabled=True,
            kind="Резистор", entries={"RX001": {"resistance":"4700"}})
parts.validate(rule)
assert parts.decode(rule, "RX001")["specs"]["resistance"] == row["resistance"]
assert all(set(v) <= set(FIELDS_BY_KIND[k]) for k, v in FIELDS.items())
hits, _ = parts.Matcher([dict(pn="240001", name="Резистор 4K7 1% 0402", specs=row)]).candidates("4K7 1% 0402")
assert [r["pn"] for r in hits] == ["240001"]
assert "b4pn" not in sys.modules
""",
                ],
                cwd=folder,
                check=True,
            )
            self.assertEqual(list(Path(folder).iterdir()), [Path(folder) / "parts"])

    def test_browser_script_allowlist(self):
        import re

        page = (ROOT / "index.html").read_text(encoding="utf8")
        urls = re.findall(r'<script[^>]+src="([^"]+)"', page)
        self.assertEqual(len(urls), len(set(urls)))
        self.assertEqual(set(urls), {url for url in ASSETS if url.endswith(".js")})
        self.assertEqual(urls[0], "/static/app.js")

    @unittest.skipUnless((ROOT / ".pack/excel").is_dir(), "Нет локальных зависимостей сборки")
    def test_release_sources(self):
        with tempfile.TemporaryDirectory() as folder:
            source = Path(folder) / "source"
            stage_sources(source, "1.2.3")
            for name in ("data", "archive", "tests", "clean_database.py"):
                self.assertFalse((source / name).exists())
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    """
import sys
sys.path[:0] = ['.', '.pack/excel']
import webapp
from b4pn.web.server import ASSETS, DECODER_PANEL, VERSION
assert DECODER_PANEL.is_file()
assert VERSION == '1.2.3'
assert all(path.is_file() for path, _ in ASSETS.values())
""",
                ],
                cwd=source,
                check=True,
            )
