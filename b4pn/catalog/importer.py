"""Импорт эталонной выгрузки. Существующие характеристики не пересчитываются."""

import re
from collections import Counter

from b4pn.domain import is_virtual, knowledge
from b4pn.domain.classification import classify
from b4pn.excel_io import workbook
from b4pn.knowledge.dictionary import config as load_knowledge
from b4pn.paths import DB, sibling
from b4pn.storage.catalog import aliases, write
from b4pn.storage.json_io import read

# При равном приоритете нескольких заголовков нельзя угадывать по значениям:
# в выгрузках Odoo штрихкод часто совпадает с внутренним артикулом.
HEADERS = {
    "A": (
        {"внутреннийартикул", "внутреннийpn", "internalreference", "defaultcode"},
        {"pn", "пн", "артикул", "partnumber", "кодтовара", "номеркомпонента"},
    ),
    "C": (
        {"название", "наименование", "name"},
        {
            "productname",
            "наименованиетовара",
            "названиетовара",
            "наименованиекомпонента",
            "названиекомпонента",
            "описание",
            "description",
        },
    ),
    "D": ({"категория", "категориятовара", "productcategory", "categid"},),
}


def catalog_columns(row):
    headers = [re.sub(r"[\W_]+", "", str(cell or "").casefold()) for cell in row]
    columns = {}
    for key, groups in HEADERS.items():
        for group in groups:
            matches = [i for i, title in enumerate(headers) if title in group]
            if matches:
                columns[key] = matches
                break
    if not {"A", "C"} <= columns.keys():
        return None
    for key in ("A", "C"):
        if len(columns[key]) != 1:
            raise ValueError(
                "Найдено несколько столбцов "
                + ("PN" if key == "A" else "названия")
                + ". Оставьте один подходящий заголовок."
            )
    return {key: positions[0] for key, positions in columns.items() if len(positions) == 1}


def records(path, progress=None):
    """Приводим столбцы первого подходящего листа к ключам старого импорта."""
    book = workbook(path, True)
    try:
        for sheet in book.worksheets:
            rows = enumerate(sheet.values, 1)
            for number, row in rows:
                if number > 30:
                    break
                columns = catalog_columns(row)
                if not columns:
                    continue
                for index, data in rows:
                    if progress and index % 50 == 0:
                        progress(index, sheet.max_row, "Чтение базы")
                    record = {
                        key: str(data[pos])
                        for key, pos in columns.items()
                        if pos < len(data) and data[pos] is not None
                    }
                    record["_row"] = index
                    yield record
                return
        raise ValueError(
            "В первых 30 строках листов не найдены заголовки PN и названия. "
            "Например, «Внутренний артикул» и «Название»."
        )
    finally:
        book.close()


def collect(source, known=None, dictionary=None):
    dictionary = dictionary or knowledge.Dictionary(knowledge.DEFAULTS)
    selected, review = [], []
    for index, r in enumerate(source, 2):
        index = r.get("_row", index)
        name = r.get("C", "")
        code = r.get("A", "").strip()
        if not code:
            if name.strip():
                review.append({"row": index, "name": name, "reason": "Нет PN"})
            continue
        if known and code in known and known[code]["name"] == name:
            selected.append({**known[code], "name": name})
            continue
        item = {"pn": code, "name": name}
        selected.append(item)
        status, reason, specs = classify(name, dictionary, r.get("D", ""))
        if status in ("parsed", "partial"):
            item.update(virtual=is_virtual(code), specs=specs)
        elif status == "errors":
            review.append({"row": index, "pn": code, "name": name, "reason": reason})
    return selected, review


def backup_catalog(path):
    import shutil
    from datetime import datetime

    backup = sibling(path, path.stem + datetime.now().strftime("_%Y%m%d_%H%M%S_%f.bak.json"))
    shutil.copy2(path, backup)
    return backup


def update_catalog(source, path=DB, progress=None, confirmation=None):
    rows = records(source, progress)
    from b4pn.catalog.integrity import check
    from b4pn.storage.catalog import reference
    from b4pn.storage.json_io import save_json

    approved = aliases(path)
    counts = Counter()
    variants = {code: [] for code in approved}

    def counted():
        for row in rows:
            code = row.get("A", "").strip()
            if code in approved:
                variants[code].append(row.get("C", ""))
                continue
            if code:
                counts[code] += 1
            yield row
        for code, names in variants.items():
            if not names:
                continue
            # В старой выгрузке PN мог ещё не иметь второго варианта названия.
            if len(names) == 1:
                counts[code] = 1
                yield {"A": code, "C": names[0]}
                continue
            if sorted(names) != sorted(approved[code]):
                raise ValueError(f"Изменились варианты названия PN {code}. Импорт остановлен.")
            counts[code] = 1
            yield {"A": code, "C": approved[code][0]}

    current = read(path)
    # Существующие характеристики меняются только через ручное подтверждение.
    known = {item["pn"]: item for item in (current or read(reference(path)))}
    selected, review = collect(counted(), known, knowledge.Dictionary(load_knowledge(path)))
    if progress:
        progress(0, None, "Проверка целостности и запись базы")
    summary = check(path, current, selected, counts, confirmation)
    backup = backup_catalog(path) if path.exists() else None
    write(review, sibling(path, "review.json"))
    write(selected, path)
    save_json(reference(path), selected)
    return dict(
        **summary,
        count=len(selected),
        review=len(review),
        no_pn=sum("pn" not in item for item in review),
        backup=backup.name if backup else "",
    )
