"""Общие поля и классификация компонентов для каталога, знаний и поставок."""
import re

from b4pn import parsing as pn
from b4pn.parsing import marking_family, parse, quartz_kind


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

# Набор критериев определяется типом, а не всеми единицами общего парсера.
FIELDS = {
    "Резистор": "resistance tolerance power tcr package voltage current maker".split(),
    "Конденсатор": "capacitance tolerance capacitance_tolerance voltage dielectric package esr current maker".split(),
    "Дроссель": "inductance tolerance dc_resistance current frequency package maker".split(),
    "Ферритовая бусина": "impedance frequency tolerance dc_resistance current package maker".split(),
    "Предохранитель": "current voltage fuse_type resistance package maker".split(),
    "Кварцевый генератор": "frequency dimensions osc_type output jitter_fs ppm load_pf voltage current package maker".split(),
    "Кварцевый резонатор": "frequency dimensions ppm load_pf esr voltage current package maker".split(),
}
FIELDS.update({kind: ["marking"] for kind, field in PRIMARY.items() if field == "marking"})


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
    from b4pn.parsing import LABEL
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


def query_specs(name):
    clean = re.sub(r"^\d{5,6}\s+", "", name)
    family, model = pn.query_marking(clean)
    if model:
        return {"kind": family, "marking": model}
    return pn.comparable(pn.parse(name)["specs"])
