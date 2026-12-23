import sys
from pathlib import Path
from b4pn.catalog.import_catalog import update_catalog

if __name__ == "__main__":
    try:
        from b4pn.storage.data_paths import prepare
        result = update_catalog(Path(sys.argv[1]), prepare())
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    print(
        f"Сверка пройдена. Без изменений — {result['unchanged']}. Добавлено — {result['added']}. Всего — {result['count']}. Отчёт — {result['report']}"
    )
