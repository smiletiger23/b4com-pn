"""Файлы каталога, его контрольная копия и варианты наименований."""

from b4pn.domain import is_virtual
from b4pn.paths import DB, RESOURCE_ROOT, sibling
from b4pn.storage.json_io import read, save_json


def write(rows, path=DB):
    for row in rows:
        if "specs" in row:
            row["virtual"] = is_virtual(row["pn"])
    save_json(path, rows)


def reference(path):
    return path.with_suffix(".reference.json")


def index(rows):
    result = {}
    for row in rows:
        code = row["pn"]
        if not code or code in result:
            raise ValueError(f"Ошибка контрольных данных. Пустой или повторяющийся PN {code!r}.")
        result[code] = row
    return result


def aliases(path):
    # На первом запуске JSON рядом с базой может ещё не существовать.
    # Явно заданный локальный список (даже пустой) имеет приоритет.
    file = sibling(path, "catalog_aliases.json")
    if not file.exists():
        file = RESOURCE_ROOT / "resources" / "catalog_aliases.json"
    return read(file) or {}
