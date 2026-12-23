"""Чтение JSON и запись строк каталога."""
import json

from b4pn.parsing import is_virtual
from b4pn.storage.data_paths import ROOT
from b4pn.storage.integrity import save_json

DB = ROOT / "data" / "catalog" / "components.json"
if not DB.exists() and (ROOT / "components.json").exists():
    DB = ROOT / "components.json"


def read(path=DB):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else []


def write(rows, path=DB):
    for row in rows:
        if "specs" in row:
            row["virtual"] = is_virtual(row["pn"])
    save_json(path, rows)
