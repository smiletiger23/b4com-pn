"""Полные снимки. Сессия поставки и журнал операций остаются независимыми."""

import os
import re
from datetime import datetime

from b4pn.paths import FILES, LOCAL_CATALOG, backup_dir, sibling
from b4pn.storage.catalog import index, reference
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json

SNAPSHOT = re.compile(r"\d{4}-\d{2}-\d{2}_\d{2}-\d{2}-\d{2}_\d{6}\.json")


def files(path):
    yield path
    yield reference(path)
    for name, group in FILES.items():
        if (
            group in ("knowledge", "decoders")
            or (group == "preferences" and LOCAL_CATALOG.get() is None)
            or name in ("catalog_aliases.json", "review.json", "integrity_report.json")
        ):
            yield sibling(path, name)


def list_backups(path):
    # Файлы *.bak.json содержат только каталог и не годятся для полного восстановления.
    return sorted(
        (
            file.name
            for file in backup_dir(path).glob("*.json")
            if SNAPSHOT.fullmatch(file.name) and file.is_file() and not file.is_symlink()
        ),
        reverse=True,
    )


def backup(path):
    folder = backup_dir(path)
    folder.mkdir(exist_ok=True)
    name = datetime.now().strftime("%Y-%m-%d_%H-%M-%S_%f.json")
    data = {file.name: read_json(file) for file in files(path) if file.exists()}
    review = sibling(path, "review.json")
    if review.exists():
        data["_updated"] = review.stat().st_mtime_ns
    save_json(folder / name, data)
    return name


def _apply(path, data):
    for file in files(path):
        if file.name in data:
            save_json(file, data[file.name])
        elif file.name != "decoders.json":
            file.unlink(missing_ok=True)
    if "_updated" in data and "review.json" in data:
        os.utime(sibling(path, "review.json"), ns=(data["_updated"],) * 2)


def restore(path, name):
    if name not in list_backups(path):
        raise ValueError("Некорректная копия.")
    folder = backup_dir(path)
    data = read_json(folder / name)
    if not isinstance(data, dict) or not data.get(path.name):
        raise ValueError("В копии отсутствует каталог.")
    # У старых снимков мог отсутствовать контрольный файл.
    control = data.setdefault(reference(path).name, data[path.name])
    if index(data[path.name]) != index(control):
        raise ValueError("Копия не прошла проверку целостности.")
    before = backup(path)
    try:
        _apply(path, data)
    except (OSError, ValueError, TypeError, OverflowError):
        _apply(path, read_json(folder / before))
        raise
    return before
