"""Чтение JSON и замена файла после успешной сериализации."""

import json
from pathlib import Path
from tempfile import NamedTemporaryFile

from b4pn.paths import DB, sibling


def read(path=DB):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else []


def save_json(path, data):
    """Запись через соседний файл с очисткой и при ошибке сериализации."""
    with NamedTemporaryFile(
        dir=path.parent, suffix=".tmp", delete=False, mode="w", encoding="utf8"
    ) as stream:
        tmp = Path(stream.name)
        try:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        except Exception:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def local(path, name, default=None):
    file = sibling(path, name + ".json")
    return read(file) if file.exists() else default
