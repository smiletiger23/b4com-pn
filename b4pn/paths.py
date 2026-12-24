"""Структура данных приложения. Явно переданные сторонние базы сохраняют свой формат."""

import sys
from contextvars import ContextVar
from pathlib import Path

RESOURCE_ROOT = Path(__file__).resolve().parents[1]
LOCAL_CATALOG = ContextVar("local_catalog", default=None)

ROOT = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else RESOURCE_ROOT
DB = ROOT / "data" / "catalog" / "components.json"
if not DB.exists() and (ROOT / "components.json").exists():
    DB = ROOT / "components.json"


GROUPS = {
    "catalog": "components components.reference catalog_aliases review",
    "knowledge": "mappings preferred_pn manufacturers shortcuts knowledge corrections recognition consolidation duplicate_exclusions",
    "decoders": "decoders",
    "preferences": "interface matching weights required preference_policy",
    "session": "session progress",
    "logs": "history integrity_report",
    "backups": "",
}


FILES = {key + ".json": group for group, keys in GROUPS.items() for key in keys.split()}


def managed(path):
    return path.parent.name == "catalog" and path.parent.parent.name == "data"


def backup_dir(path):
    base = path.parent.parent if managed(path) else path.parent
    return base / "backups"


def sibling(path, name):
    """Для тестовых и внешних баз оставляем плоскую структуру."""
    if not managed(path):
        return path.with_name(name)
    group = "backups" if name.endswith(".bak.json") else FILES[name]
    local = LOCAL_CATALOG.get()
    base = local.parent.parent if local and group in ("preferences", "session") else path.parent.parent
    folder = base / group
    folder.mkdir(exist_ok=True)
    return folder / name


def migrate_decoders(base):
    legacy = base / "knowledge" / "decoders.json"
    target = base / "decoders" / "decoders.json"
    if legacy.is_file() and not target.exists():
        target.parent.mkdir(exist_ok=True)
        legacy.rename(target)


def prepare(root=ROOT):
    """Перенос старых данных при запуске без замены действующих файлов."""
    base = root / "data"
    for group, keys in GROUPS.items():
        folder = base / group
        folder.mkdir(parents=True, exist_ok=True)
        sources = [root / (key + ".json") for key in keys.split()]
        if group == "backups":
            sources.extend(root.glob("components_*.bak.json"))
            sources.extend((root / "backups").glob("*.json"))
        for old in sources:
            target = folder / old.name
            if old.is_file() and not target.exists():
                old.rename(target)
    migrate_decoders(base)
    return base / "catalog" / "components.json"
