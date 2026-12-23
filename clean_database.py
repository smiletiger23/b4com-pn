"""Очистка локальной базы перед выпуском с сохранением библиотеки MPN."""
from datetime import datetime

from b4pn.storage.data_paths import ROOT, migrate_decoders


def clean(root=ROOT):
    base = root / "data"
    migrate_decoders(base)
    archive = root / "archive" / datetime.now().strftime("before-clean-%Y%m%d-%H%M%S-%f")
    for group in ("catalog", "knowledge", "session", "logs"):
        folder = base / group
        if folder.resolve() != root.resolve() / "data" / group:
            raise ValueError(f"Проверьте путь к папке {folder}")
        for file in folder.glob("*.json"):
            if file.name in ("catalog_aliases.json", "decoders.json"):
                continue
            target = archive / group / file.name
            target.parent.mkdir(parents=True, exist_ok=True)
            file.rename(target)
    return archive


if __name__ == "__main__":
    print(clean())
