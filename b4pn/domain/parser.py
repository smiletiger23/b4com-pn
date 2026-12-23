"""Разбор строк каталога и поставки."""

import re
from decimal import Decimal

from .markings import CHIPS, marking_family, named_passive, parse_marked_component
from .passive import (
    MAKERS,
    NUM,
    SIZES,
    Context,
    detect_kind,
    parse_bead,
    parse_capacitor,
    parse_fuse,
    parse_inductor,
    parse_quartz,
    parse_resistor,
    quartz_kind,
)
from .schema import UNITS, comparable, is_virtual, number

PARSERS = {
    "Кварцевый генератор": parse_quartz,
    "Кварцевый резонатор": parse_quartz,
    "Предохранитель": parse_fuse,
    "Резистор": parse_resistor,
    "Конденсатор": parse_capacitor,
    "Дроссель": parse_inductor,
    "Ферритовая бусина": parse_bead,
}
PARSERS.update({k: parse_marked_component for k in CHIPS})


def prepare_context(description: str) -> Context:
    """Нормализуем только рабочую строку. В JSON сохраняется исходное название."""
    # До upper() отличаем миллиомы (мОм) от мегаомов (МОм).
    rest = re.sub(r"(?<=\d)\s*[mм](?=(?i:ohms?\b|Ω|Ом))", "milli", description, flags=0).upper()
    rest = re.sub(r",\s*R\s*$", "", rest)
    rest = re.sub(r"(OHMS?|ОМ|Ω)(?=\d+(?:[.,]\d+)?%)", r"\1 ", rest)
    rest = rest.replace("MAX ECHO", "MAXECHO")
    rest = re.sub(r"\b3296W\b", "", rest)
    rest = re.sub(r"\b([KКMМ])\s+(OHMS?|ОМ)\b", r"\1\2", rest)
    rest = re.sub(r"(MHZ|МГЦ)(?=\d)", r"\1 ", rest)
    # В RES,THK,0402,100K запятая отделяет корпус от номинала.
    rest = re.sub(r"\b(RES,THK,\d{4},)(\d+(?:\.\d+)?)(?=,\d+(?:\.\d+)?%)", r"\1\2OHM", rest)
    rest = re.sub(r"\b(" + "|".join(SIZES) + r"),(?=\d)", r"\1 ", rest)
    quartz = quartz_kind(rest.strip())
    if quartz:
        rest = re.sub(r"(?<!\w)(\d+[.,]\d+)K(?=\s+[+±-])", r"\1KHZ", rest)
        rest = re.sub(r"(PF|ПФ|PPM|PPB|MHZ|МГЦ|[PF]S|(?<=\d)[VВ])(?=\d|LVPECL|LVCMOS|LVDS)", r"\1 ", rest)
    # Убираем пробел между знаком и нижней границей ТКС.
    rest = re.sub(r"(?<!\w)-\s+(?=\d+~[+-]?\d+\s*PPM)", "-", rest)

    # Разделяем слитную запись мощности и ТКС до извлечения ваттов.
    rest = re.sub(r"(?<=W)(?=\d+\s*[PР][PР][MМ])", " ", rest)
    rest = re.sub(r"^RES,MTL,(\d{4})[ ,](\d+(?:\.\d+)?),(?=\d+%)", r"RES \1 \2OHM ", rest)
    rest = re.sub(r"^RES,WALSIN(?=\d+ OHM)", "RES WALSIN ", rest)
    rest = re.sub(r"^IND,FB,(\d{4})[ ,](\d+),(?=\d+%)", r"BEAD \1 \2OHM ", rest)
    rest = re.sub(r"(?<=\d)\s*MHZEE\b", "MHZ", rest)
    if quartz:
        rest = re.sub(r"\bFC-12M\b", " ", rest)
    if "AL-POLY" in rest:
        rest = re.sub(r"(\d+)MOHM\b", r"\1MILLIOHM", rest)
        rest = re.sub(r"(\dV)(?=\d)", r"\1 ", rest)
    ctx = Context(rest)
    ctx.quartz = quartz
    return ctx


def parse_common(ctx: Context) -> None:
    """Частота и другие общие параметры нужны до выбора специализированного парсера."""
    consume = ctx.consume
    consume(
        NUM + r"\s*(МГЦ|MHZ|KHZ|КГЦ|HZ|ГЦ)",
        "frequency",
        lambda m: number(m[1], 10**6 if m[2][0] in "МM" else 1000 if m[2][0] in "KК" else 1),
    )
    consume(NUM + r"\s*([МM]?)[AА]", "current", lambda m: number(m[1], Decimal(".001") if m[2] else 1))
    consume(r"(?:±|\+/-)?\s*" + NUM + r"\s*%", "tolerance", lambda m: number(m[1]))
    consume(NUM + r"\s*[VВ]", "voltage", lambda m: number(m[1]))
    consume(
        r"(\d+)/([1-9]\d*)\s*(?:W|ВТ)",
        "power",
        lambda m: number(str(Decimal(m[1]) / Decimal(m[2]))),
    )
    consume(NUM + r"\s*(?:MW|МВТ)", "power", lambda m: number(m[1], Decimal(".001")))
    consume(NUM + r"\s*(?:W|ВТ)", "power", lambda m: number(m[1]))


def parse(line, *, extract_pn=True):
    """Для выгрузки с отдельной колонкой PN вызывается с extract_pn=False."""
    raw = line.strip(" |\t\r\n")
    prefix = re.match(
        r"^(\d{5,})(?=\s|$)(?!\s+(?:(?:МК|[PПNНUΜMМ]?)[FФ]|[KКMМ]?(?:OHMS?|ОМ|Ω)|[ВVW]|ВТ|%)(?!\w))",
        raw.upper(),
    )
    pn = prefix[1] if extract_pn and prefix and prefix[1] not in SIZES else ""
    title = raw[len(pn) :].strip()
    family = marking_family(title)
    if family and not quartz_kind(title):
        return {
            "pn": pn,
            "virtual": is_virtual(pn),
            "name": raw,
            "specs": parse_marked_component(title, family),
            "unknown": "",
        }
    if pair := named_passive(title):
        return {
            "pn": pn,
            "virtual": is_virtual(pn),
            "name": raw,
            "specs": {"kind": pair[0], "marking": pair[1]},
            "unknown": "",
        }
    ctx = prepare_context(raw[len(pn) :])
    parse_common(ctx)
    consume = ctx.consume
    kind = detect_kind(ctx)
    if kind:
        ctx.put("kind", kind)
        PARSERS[kind](ctx)
    if kind == "Резистор" and re.search(r"\b0603\s*\(0201\)", ctx.rest):
        ctx.rest = ctx.rest.replace("(0201)", " ")
        ctx.put("package_alt", "0201")
    consume("|".join(SIZES), "package")
    consume("|".join(MAKERS), "maker")
    fields = ctx.fields
    rest = ctx.rest
    fields = {k: {"value": v, "unit": UNITS[k]} if k in UNITS else v for k, v in fields.items()}
    return {
        "pn": pn,
        "virtual": is_virtual(pn),
        "name": raw,
        "specs": fields,
        "unknown": re.sub(r"[\s,|;]+", " ", rest).strip(),
    }


def search(rows, query):
    specs = comparable(query["specs"])
    pn = query["pn"]
    if not (specs or pn):
        return []
    return [
        row
        for row in rows
        if (not pn or row["pn"] == pn) and specs.items() <= comparable(row.get("specs", {})).items()
    ]
