"""Импорт эталонной выгрузки. Существующие характеристики не пересчитываются."""
from data_paths import sibling

from pathlib import Path
import features

from excel_io import workbook


import re
import sys
from collections import Counter

from pn import DB, is_virtual, marking_family, parse, quartz_kind, read, write

# При равном приоритете нескольких заголовков нельзя угадывать по значениям:
# в выгрузках Odoo штрихкод часто совпадает с внутренним артикулом.
HEADERS = {
    "A": ({"внутреннийартикул", "внутреннийpn", "internalreference", "defaultcode"},
          {"pn", "пн", "артикул", "partnumber", "кодтовара", "номеркомпонента"}),
    "C": ({"название", "наименование", "name"},
          {"productname", "наименованиетовара", "названиетовара", "наименованиекомпонента",
           "названиекомпонента", "описание", "description"}),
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
            raise ValueError("Найдено несколько столбцов " + ("PN" if key == "A" else "названия") +
                             ". Оставьте один подходящий заголовок.")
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
                    record = {key: str(data[pos]) for key, pos in columns.items()
                              if pos < len(data) and data[pos] is not None}
                    record["_row"] = index
                    yield record
                return
        raise ValueError("В первых 30 строках листов не найдены заголовки PN и названия. "
                         "Например, «Внутренний артикул» и «Название».")
    finally:
        book.close()


PRIMARY = {
    "Диод": "marking",
    "Светодиод": "marking",
    "Разъём": "marking",
    "Микросхема": "marking",
    "Транзистор": "marking",
    "Кварцевый генератор": "frequency",
    "Кварцевый резонатор": "frequency",
    "Предохранитель": "current",
    "Резистор": "resistance",
    "Конденсатор": "capacitance",
    "Ферритовая бусина": "impedance",
    "Дроссель": "inductance",
}
START = re.compile(
    r"^(?:ПРЕДОХРАНИТЕЛЬ|FUSE|POLYFUSE|PPTC|РЕЗИСТОР|КОНДЕНСАТОР|БУСИНА|ФЕРРИТОВАЯ БУСИНА|ДРОССЕЛЬ|КАТУШКА ИНДУКТИВНОСТИ|BEAD|FERRITE BEAD|CAP(?:ACITOR)?|RES(?:ISTOR)?|IND(?:UCTOR)?|[0-9]?[RCL] SMD)\b",
    re.IGNORECASE,
)
VALUE = re.compile(r"^\d+(?:[.,]\d+)?\s*(?:[PUNM]F|[KM]?OHM|MHZ(?=.*OHM)|[NUM]H\b)", re.IGNORECASE)
CATEGORY = re.compile(r"/ (?:Резисторы|Конденсаторы|Дроссели-индуктивности) \(")
EXCLUDE = re.compile(
    r"\b(?:IC|LDO|REGULATOR|TRANSISTOR|MOSFET|DIODE|МИКРОСХЕМА|ПЛАТА|СБОРКА|КОМПЛЕКТ|LED|MICRO-FIT|РАЗЪЕМ|РАЗЪЁМ)\b",
    re.IGNORECASE,
)


EXTRA = re.compile(
    r"^(?:CERCAP|ECAP|9RES|RF\s+C|C\s+(?:SMD|EDLC)|ИНДУКТИВНОСТЬ(?=[,\s]+\d+(?:[.,]\d+)?\s*(?:[UNM]H|[МНК]*ГН|OHM|ОМ))|ФЕРРИТОВА\s+БУСИНА|"
    r"ИОНИСТОР|CHOKE|РЕЗИС|РЕЗИСТОРЫ|РЕЗИСТОРRES|КОНДЕНСАТОРЫ)\b", re.I)
PRODUCT = re.compile(
    r"\b(?:КАБЕЛ[ЬЯИ]|ШНУР|ПАТЧ-?КОРД|ПЛАТА|КОМПЛЕКТ|КОРПУС|ТРАНСФОРМАТОР|"
    r"МАРШРУТИЗАТОР|СЕРВЕР|СБОРКА|КОММУТАТОР|CABLE|CAGE|JUMPER|HOLDER|ПРОЦЕССОР|"
    r"ВАРИСТОР|РЕЛЕ|РАДИАТОР|ДАТЧИК|ШAССИ|ШАССИ|ВИНТ|КЭК|ВЕНТИЛЯТОР)\b", re.I)


def supported(name, category=""):
    """Общий допуск для нормализованных названий базы и поставки."""
    name = name.strip().lstrip("*").lstrip()
    if PRODUCT.match(name) and not marking_family(name):
        return False
    if quartz_kind(name) or marking_family(name):
        return True
    if EXCLUDE.search(name) or re.search(r"MHZ.*PPM", name, re.IGNORECASE):
        return False
    return bool(
        START.match(name)
        or EXTRA.match(name)
        or (not PRODUCT.search(name) and
            not re.match(r"^\d+PX\d+R",name,re.I) and
            re.match(r"^(?:SMD|[RCL])\b|^[0-9±.,]",name,re.I) and
            re.search(r"\d\s*(?:OHM|ОМ|Ω|[МКNPUpnмк]+[ФF]|[UNМН][HГ]|[RKК]\d*\b)|\b(?:RES|CAP|BEAD)\b",name,re.I))
        or VALUE.match(name)
        or (
            CATEGORY.search(category)
            and re.search(r"Ом|OHM|[пнмкu]ф|Гн|ионистор", name, re.IGNORECASE)
        )
    )


def aliases(path):
    # На первом запуске JSON рядом с базой может ещё не существовать.
    # Явно заданный локальный список (даже пустой) имеет приоритет.
    file = sibling(path, "catalog_aliases.json")
    if not file.exists():
        file = Path(__file__).parent / "resources" / "catalog_aliases.json"
    return read(file) or {}


def parse_status(specs):
    kind = specs.get("kind")
    primary = PRIMARY.get(kind)
    if not primary:
        return "errors", "Не определён тип компонента"
    if primary in specs or "marking" in specs:
        return "parsed", kind
    if primary == "marking" and len(specs) > 1:
        return "partial", kind + " · характеристики без маркировки"
    if kind == "Дроссель" and "impedance" in specs:
        return "partial", kind + " · указан импеданс, нет индуктивности"
    from pn import LABEL
    return "errors", f"{kind} · не определено поле «{LABEL[primary]}»"


def classify(name, dictionary, category="", existing=False):
    """Пробный разбор не даёт права автоматически заносить сомнительные позиции."""
    clean, maker = dictionary.translate(name.strip())
    allowed = existing or supported(clean, category)
    try:
        specs = parse(clean, extract_pn=False)["specs"]
    except ValueError as exc:
        return ("errors" if allowed else "unsupported"), str(exc), {}
    if maker and specs.get("kind") and not marking_family(clean):
        specs["maker"] = maker
    status, reason = parse_status(specs)
    if allowed:
        return status, reason, specs
    if status == "parsed" and not PRODUCT.search(clean) and not EXCLUDE.search(clean) and re.search(
        r"\d\s*(?:OHMS?|ОМ|Ω|(?:МК|[PNUНП])(?:F|Ф|H|ГН)|МГЦ|MHZ)(?![A-ZА-Я])",clean,re.I):
        return "possible", "Проверьте тип и номинал · " + specs["kind"], specs
    return "unsupported", "Нет надёжного правила для названия", {}


def collect(source, known=None, dictionary=None):
    dictionary = dictionary or features.Dictionary(features.DEFAULTS)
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
    from integrity import check, reference, save_json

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
    selected, review = collect(counted(), known, features.Dictionary(features.config(path)))
    if progress:
        progress(0, None, "Проверка целостности и запись базы")
    summary = check(path, current, selected, counts, confirmation)
    backup = backup_catalog(path) if path.exists() else None
    write(review, sibling(path, "review.json"))
    write(selected, path)
    save_json(reference(path), selected)
    return dict(
        **summary, count=len(selected), review=len(review),
        no_pn=sum("pn" not in item for item in review),
        backup=backup.name if backup else ""
    )


if __name__ == "__main__":
    try:
        from data_paths import prepare
        result = update_catalog(Path(sys.argv[1]), prepare())
    except (ValueError, OSError) as e:
        sys.exit(str(e))
    print(
        f"Сверка пройдена. Без изменений — {result['unchanged']}. Добавлено — {result['added']}. Всего — {result['count']}. Отчёт — {result['report']}"
    )
