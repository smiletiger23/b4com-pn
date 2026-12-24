"""Разбор строк каталога и поставки."""

import re
from decimal import Decimal

from .schema import LABEL, UNITS, is_virtual, number


def parse(line, *, extract_pn=True):
    """Разобрать строку целиком. При отдельной колонке PN передайте extract_pn=False."""
    raw = line.strip(" |\t\r\n")
    pn = extract_pn_prefix(raw) if extract_pn else ""
    specs, unknown = parse_description(raw[len(pn) :])
    return {
        "pn": pn,
        "virtual": is_virtual(pn),
        "name": raw,
        "specs": specs,
        "unknown": unknown,
    }


def parse_description(description: str) -> tuple[dict, str]:
    """Сначала проверяем семейство с маркировкой, затем модель пассивного компонента."""
    title = description.strip()
    family = marking_family(title)
    if family and not quartz_kind(title):
        return parse_marked_component(title, family), ""
    if pair := named_passive(title):
        kind, model = pair
        return {"kind": kind, "marking": model}, ""
    # Для правил с привязкой к началу строки важен исходный пробел после PN.
    return parse_by_parameters(description)


def parse_by_parameters(description: str) -> tuple[dict, str]:
    text, quartz = normalize_description(description)
    context = ParseContext(text)
    parse_common_parameters(context)
    kind = quartz or detect_component_kind(context)
    if kind:
        context.put("kind", kind)
        PARSERS[kind](context)

    # Числовой корпус распознаём после номинала и специальных обозначений.
    context.consume("|".join(PACKAGE_SIZES), "package")
    context.consume("|".join(MANUFACTURERS), "maker")
    return build_specs(context.fields), remaining_text(context)


PN_PREFIX = re.compile(
    r"""
    ^(\d{5,})(?=\s|$)
    (?!\s+(?:                     # Единица после числа указывает на номинал
        (?:МК|[PПNНUΜMМ]?)[FФ]   # ёмкость
        | [KКMМ]?(?:OHMS?|ОМ|Ω)  # сопротивление
        | [ВVW] | ВТ | %         # напряжение, мощность или допуск
    )(?!\w))
    """,
    re.VERBOSE,
)


def extract_pn_prefix(raw: str) -> str:
    prefix = PN_PREFIX.match(raw.upper())
    if prefix and prefix[1] not in PACKAGE_SIZES:
        return prefix[1]
    return ""


# Общие обозначения и контекст разбора

PACKAGE_SIZES = [
    "01005",
    "0201",
    "0402",
    "0603",
    "0805",
    "1206",
    "1210",
    "1812",
    "2010",
    "2512",
    "2220",
    "1612",
    "1008",
    "3232",
    "1212",
    "2520",
]
MANUFACTURERS = [
    "MURATA",
    "YAGEO",
    "TDK",
    "SAMSUNG",
    "KEMET",
    "VISHAY",
    "PANASONIC",
    "KYOCERA",
    "WALSIN",
    "CHILISIN",
    "MAXECHO",
]
NUM = r"(\d+(?:[.,]\d+)?)"
CAPACITANCE_TO_PF = {
    "P": 1,
    "П": 1,
    "N": 1000,
    "Н": 1000,
    "U": 10**6,
    "Μ": 10**6,
    "МК": 10**6,
    "M": 10**9,
    "М": 10**9,
    "": 10**12,
}
INDUCTANCE_TO_NH = {"N": 1, "Н": 1, "U": 1000, "Μ": 1000, "МК": 1000, "M": 10**6, "М": 10**6}
RESISTANCE_TO_OHMS = {"": 1, "R": 1, "K": 1000, "К": 1000, "M": 10**6, "М": 10**6}

OHMS = r"(\d+)([RKКMМ])(\d+)(?:OHMS?|ОМ|Ω)?|" + NUM + r"(?:\s*(MILLI|[KКMМ]?)(?:OHMS?|ОМ|Ω)|([RKКМM]))"
IND = NUM + r"\s*(МК|[UNΜМMН])(?:ГН|H)"
DIE = "X6S|X7R|X5R|X7S|X8R|Y5V|Z5U|C[0O]G|NP[0O]"
BEAD = "BEAD|БУСИНА|FERRITE BEAD|ФЕРРИТОВАЯ БУСИНА"
COIL = "ИНДУКТИВНОСТЬ|CHOKE|ДРОССЕЛЬ|INDUCTOR|КАТУШКА ИНДУКТИВНОСТИ"
RESISTOR = "RES(?:ISTOR)?|РЕЗИСТОР"
CAPACITOR = "CERCAP|ECAP|CAP(?:ACITOR)?|КОНДЕНСАТОР"


def token(pattern):
    return r"(?<!\w)(?:" + pattern + r")(?!\w)"


class ParseContext:
    """Разобранные поля и остаток строки. Одну величину нельзя извлечь дважды как разные поля."""

    def __init__(self, text: str):
        self.remaining_text = text
        self.fields = {}

    def put(self, key, value):
        if self.fields.setdefault(key, value) != value:
            raise ValueError(f"Противоречивые значения поля «{LABEL[key]}»")

    def consume(self, pattern, key, convert=lambda m: m[0]):
        """Записать каждое совпадение и заменить его пробелом.

        Имя поля можно выбирать по совпадению с учётом уже записанных полей.
        """

        def replace(m):
            value = convert(m)
            field = key(m) if callable(key) else key
            self.put(field, value)
            return " "

        self.remaining_text = re.sub(token(pattern), replace, self.remaining_text)


def normalize_description(description: str) -> tuple[str, str | None]:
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
    rest = re.sub(r"\b(" + "|".join(PACKAGE_SIZES) + r"),(?=\d)", r"\1 ", rest)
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
    return rest, quartz


def parse_common_parameters(context: ParseContext) -> None:
    """Частота и другие общие параметры нужны до выбора специализированного парсера."""
    consume = context.consume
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


# Определение типа и разбор пассивных компонентов

FUSE = r"ПРЕДОХРАНИТЕЛЬ|FUSE|POLYFUSE|PPTC"


OSC = r"КВАРЦЕВЫЙ ГЕНЕРАТОР|ГЕНЕРАТОР КВАРЦЕВЫЙ|ОСЦИЛЛ?ЯТОР|9?OSC(?:ILLATOR)?|[TVОO]?CXO|XO|VCTCXO|ГЕНЕРАТОР"
XTAL = r"КВАРЦЕВЫЙ РЕЗОНАТОР|РЕЗОНАТОР КВАРЦЕВЫЙ|X['’]?TAL|CRYSTAL|КВАРЦ"
OUTPUT = r"LVCMOS|HCMOS|CMOS|LVPECL|PECL|LVDS|HCSL|TTL"


def quartz_kind(text):
    t = text.upper()
    if re.search(r"ФИЛЬТР|CLK BUFFER|ТАКТОВЫЙ ГЕНЕРАТОР|ГЕНЕРАТОР СИГНАЛОВ", t):
        return None
    # Сокращение «так.» означает тактовый генератор без указания технологии.
    t = re.sub(r"\bГЕНЕРАТОР\s+ТАК(?:ТОВЫЙ)?\b\.?", " ", t)
    if re.search(token(OSC), t):
        return "Кварцевый генератор"
    if re.search(token(XTAL), t):
        return "Кварцевый резонатор"
    if re.match(r"^\d+(?:[.,]\d+)?\s*(?:MHZ|МГЦ|KHZ|КГЦ|HZ|ГЦ)", t) and ("PPM" in t or "PPB" in t):
        if re.search(r"\d\s*[VВ]\b|" + OUTPUT, t):
            return "Кварцевый генератор"
        if re.search(r"[PП][FФ]\b", t) and re.search(r"OHM|ОМ|Ω", t):
            return "Кварцевый резонатор"


def ohms_value(match):
    """Перевести 4K7, 4,7 кОм и другие записи в омы."""
    if match[1]:
        return number(f"{match[1]}.{match[3]}", RESISTANCE_TO_OHMS[match[2]])
    prefix = match[5] or match[6] or ""
    scale = Decimal(".001") if prefix == "MILLI" else RESISTANCE_TO_OHMS[prefix]
    return number(match[4], scale)


def parse_resistance(ctx: ParseContext, field) -> None:
    ctx.consume(OHMS, field, ohms_value)


def parse_quartz(ctx):
    k = ctx.fields["kind"]
    if k == "Кварцевый генератор":
        ctx.consume("TCXO|VCXO|OCXO|VCTCXO", "osc_type")
        ctx.consume(OSC, "kind", lambda m: k)
        ctx.consume(OUTPUT, "output")
        ctx.consume(NUM + r"\s*(P|F)S", "jitter_fs", lambda m: number(m[1], 1000 if m[2] == "P" else 1))
    else:
        ctx.consume(XTAL, "kind", lambda m: k)
        parse_resistance(ctx, "esr")
    ctx.consume(
        r"(?:±|\+/?-?)?\s*" + NUM + r"\s*PP([MB])",
        "ppm",
        lambda m: number(m[1], Decimal(".001") if m[2] == "B" else 1),
    )
    ctx.consume(NUM + r"\s*[PП][FФ]", "load_pf", lambda m: number(m[1]))
    ctx.consume(
        r"(?:SMD\s*)?" + NUM + r"\s*[XХ×*]\s*" + NUM + r"(?:[XХ×]\d+(?:[.,]\d+)?)?(?:MM|ММ)?",
        "dimensions",
        lambda m: number(m[1]) + " × " + number(m[2]),
    )
    ctx.consume("RAKON|TXC|PSE|TAITIEN|VECTRON|HOSONIC|EPSON|ABRACON|NDK|DIODES", "maker")


def detect_component_kind(context: ParseContext) -> str | None:
    def has(pattern):
        return re.search(token(pattern), context.remaining_text)

    if has("РЕЗОНАТОР|КВАРЦ|CRYSTAL"):
        return None
    if has(FUSE):
        return "Предохранитель"
    if has(BEAD) or ("frequency" in context.fields and has(OHMS) and not has(IND)):
        return "Ферритовая бусина"
    if has(IND) or has(COIL):
        return "Дроссель"
    if has(CAPACITOR) or has(DIE) or has(NUM + r"\s*(МК|[PПNНUΜMМ]?)[FФ]|\d+[PNU]\d+"):
        return "Конденсатор"
    if has(RESISTOR) or has(OHMS):
        return "Резистор"


# В выгрузке встречаются 100PPM/#, 50PPMK, 100ppm/℃ и интервалы -300~+500.
TCR = (
    r"(?:(?P<low>[+-]?\d+(?:[.,]\d+)?)\s*(?:~|…|–|-|\.\.)\s*)?"
    r"(?P<sign>±|\+/?-|[+-])?\s*(?P<high>\d+(?:[.,]\d+)?)\s*[PР][PР][MМ]"
    r"(?:\s*/\s*(?:°?\s*[CСKК]|℃|#)?|°?[CСKК]|℃)?"
)


def tcr_value(match):
    sign = match["sign"] or ""
    high = number(match["high"])
    if match["low"]:
        return number(match["low"]) + "…" + sign + high
    return ("-" if sign == "-" else "") + high


def parse_resistor(ctx):
    # «1/16200PPM» без W неоднозначно. Не принимаем знаменатель за ТКС.
    ctx.consume(r"(?<!/)" + TCR, "tcr", tcr_value)
    ctx.consume(RESISTOR, "kind", lambda m: "Резистор")
    parse_resistance(ctx, "resistance")
    if "resistance" not in ctx.fields and "tolerance" in ctx.fields:
        bare = re.match(r"\s*(?:SMD\s+)?" + NUM + r"(?=\s|$)", ctx.remaining_text)
        if bare and bare[1] not in PACKAGE_SIZES:
            ctx.put("resistance", number(bare[1]))
            ctx.remaining_text = ctx.remaining_text[bare.end() :]
    if re.search(r"\b0603\s*\(0201\)", ctx.remaining_text):
        ctx.remaining_text = ctx.remaining_text.replace("(0201)", " ")
        ctx.put("package_alt", "0201")


def parse_capacitor(ctx):
    consume = ctx.consume
    consume(CAPACITOR, "kind", lambda m: "Конденсатор")
    # Второй малый номинал в типовых записях CER — абсолютный допуск.
    if re.search(r"CER|КЕРАМИЧ|C0G|NP[O0]", ctx.remaining_text):
        ctx.remaining_text = re.sub(r"(\dPF\b.*?)[ ,]+\+?(0\.(?:1|25)PF)\b", r"\1 ±\2", ctx.remaining_text)
    consume(r"(?:±|\+/?-)\s*" + NUM + r"\s*[PП][FФ]", "capacitance_tolerance", lambda m: number(m[1]))
    consume(NUM + r"\s*(МК|[PПNНUΜMМ]?)[FФ]", "capacitance", lambda m: number(m[1], CAPACITANCE_TO_PF[m[2]]))
    consume(r"(\d+)([PNU])(\d+)", "capacitance", lambda m: number(m[1] + "." + m[3], CAPACITANCE_TO_PF[m[2]]))
    consume(DIE, "dielectric", lambda m: "C0G" if m[0].startswith(("C", "NP")) else m[0])

    def esr(m):
        if m[5] != "MILLI" and not re.search(r"\bEDLC\b", ctx.remaining_text):
            raise ValueError("Смешаны ёмкость и сопротивление")
        return "esr"

    parse_resistance(ctx, esr)


def parse_impedance_and_dc_resistance(ctx: ParseContext) -> None:
    """Первое значение вне миллиомов задаёт импеданс, остальные относятся к DCR."""

    def select_field(match):
        if match[5] == "MILLI" or "impedance" in ctx.fields:
            return "dc_resistance"
        return "impedance"

    parse_resistance(ctx, select_field)


def parse_inductor(ctx):
    ctx.consume(COIL, "kind", lambda m: "Дроссель")
    ctx.consume(IND, "inductance", lambda m: number(m[1], INDUCTANCE_TO_NH[m[2]]))
    if "inductance" not in ctx.fields:
        parse_impedance_and_dc_resistance(ctx)
    else:
        parse_resistance(ctx, "dc_resistance")


def parse_bead(ctx):
    ctx.consume(BEAD, "kind", lambda m: "Ферритовая бусина")
    parse_impedance_and_dc_resistance(ctx)


def parse_fuse(ctx):
    ctx.consume(FUSE, "kind", lambda m: "Предохранитель")
    ctx.consume("САМОВОССТАНАВЛИВАЮЩИЙСЯ|RESETTABLE", "fuse_type", lambda m: "Самовосстанавливающийся")
    parse_resistance(ctx, "resistance")


# Распознавание семейства и маркировки

IC = "Микросхема"
TRANSISTOR = "Транзистор"
DIODE = "Диод"
LED = "Светодиод"
CONNECTOR = "Разъём"
CHIPS = (IC, TRANSISTOR, DIODE, LED, CONNECTOR)

IC_WORD = re.compile(
    r"\b(?:МИКРОСХЕМА|МИКРОСХЕМЫ|IC|ASIC|FPGA|CPLD|EEPROM|DRAM|MCU|SRAM|SDRAM)\b|^(?:REG|LIN|TTL|CLK|FLASH|DDR[345])\b"
)
TR_WORD = re.compile(r"\b(?:ФОТОТРАНЗИСТОР|ТРАНЗИСТОР|TRANSISTOR|MOSFET|IGBT|JFET|BJT|NPN|PNP)\b")
MODEL = re.compile(r"(?<![\w./])(?:FW_)?([A-Z0-9]+(?:[-./+#_][A-Z0-9]+)*(?:,\d{3})?\+?)(?!\w)")
NOT_MODEL = re.compile(
    r"^(?:(?:[A-Z]{0,4}(?:QFN|BGA|DFN|SOIC|SOP|QFP|SON|LGA|SOT|SCSP|CSP|MSOP|TSSOP)|SO|TO|SC|SMD|DIP|SIP|PQFP|PLCC|WLCSP|CS41|SN12|USB|DDR|PCIE|RJ|SMT|GDDR|I2C|SPI|SFP|QSFP|ESD|ROHS|I/O|QF[N])[-.]?\d*[\w.-]*"
    r"|(?:\d+(?:[./-]\d+)*)(?:[MUKNG]?(?:V|A|W|HZ|OHM|BIT|B|PS|S|BPS|SPS)|LUT|VIN|VOUT|CH|PIN|GBIT|MM|X\d+|LED|PORT|VPP|PCS|DB|PPM|FS|DCV|VDC|T|G|GHZ|MBPS|DBM)(?:TR|EE|ADJ)?"
    r"|\d+V\d+|\d+X\d+.*|[0-9.]+(?:V|A)[-/].*|[0-9]+[RKM][0-9]+)$"
)


CONNECTOR_WORD = re.compile(
    r"\b(?:РАЗ[ЪЬ][ЕЁ]М|ВИЛКА|ГНЕЗДО|КОННЕКТОР|КЛЕММНИК|СОЕДИНИТЕЛЬ|CONNECTOR|CONN|HEADER|SOCKET|RECEPTACLE)\b"
)
LED_WORD = re.compile(r"\b(?:СВЕТОДИОД|LED|СВЕТОДИОДЫ)\b")
DIODE_WORD = re.compile(
    r"\b(?:ДИОД|ДИОДЫ|СТАБИЛИТРОН|СУПРЕССОР|ДИОДНАЯ СБОРКА|СБОРКА ДИОДНАЯ|DIODE|DIO|TVS|ZENER|SCHOTTKY)\b"
)
DESCRIPTOR = re.compile(
    r"(?:DO|SOD|SOT|SMF|SMB|SMA|DFN|CASE|PLCC|THT|DPAK|MELF|SC|EMC|FPC|P-FIT|MPO|OSFP|SFP|QSFP|RJ|IP|CAT|CR|DIMM|DDR|SODIMM|USB|PCIE|PITCH|BOX|M2|IDC|DIN)[-+]?\d[\w.-]*"
    r"|[HP]\d+(?:\.\d+)?(?:MM)?|\d+(?:\.\d+)?(?:G|NM|MA|PIN|PINS|MM|UM|U|KV|AWG|GBPS|GBASE|GHZ|MHZ|MIL|PCS|P|M|F|DC|MAH|MV|VDC|V|A)(?:[-/]\d+[\w.]*)?"
    r"|\d+[PX]\d*[XPRC][\w.-]*|\d+P\d+C|\d+(?:\.\d+)?[VA]\d+.*|\d+X[\d.]+.*|\d+[A-Z]*BASE.*|(?:SMD|DIP|SMT|LGA|BGA|QFN)[\d.-]+.*"
    r"|\d+(?:\.\d+)?(?:X|/|-)\d+(?:\.\d+)?(?:MM|NM|MA|V|A|G)|\d+FB|\d+G[BS]|IP\d+"
)
NUMERIC_PART = re.compile(r"(?:\d{7,}|(?=[\d-]{7,}$)\d+(?:-\d+){1,3})")


def marking_family(name):
    t = name.strip().upper()
    if re.match(r"^(?:ОСНАСТКА ДЛЯ|ИНСТРУМЕНТ ДЛЯ|КРОНШТЕЙН ДЛЯ|КОММУТАТОР \d+X|МАРШРУТИЗАТОР \d+X)", t):
        return None
    if t.startswith("ЭЛЕКТРОННЫЙ МОДУЛЬ СОЕДИНЕНИЯ RJ45"):
        return CONNECTOR
    if t.startswith("МОДУЛЬ ПАМЯТИ EEPROM"):
        return IC
    if t.startswith("ДИОД ") and TR_WORD.search(t):
        return TRANSISTOR
    if re.match(
        r"^(?:R01 |ST R01|ДАТЧИК|ПРОКЛАДКА|РАДИАТОР|КРЕПЛЕНИЕ|АДАПТЕР|ПАНЕЛЬ|ПЛАТА|КАБЕЛЬ|КЭК|ШНУР|ПАТЧ|ДЕРЖАТЕЛЬ|КОРПУС|КРЫШКА|ПЫЛЕЗАЩИТ|ЗАГЛУШКА|ОПТИЧЕСК|КОМПЛЕКТ|РЕЗИСТОР|КОНДЕНСАТОР|СВЕТОДИОДНАЯ|МОДУЛЬ|CABLE|PCBA|CAGE|HOLDER)",
        t,
    ):
        return None
    if re.match(r"^(?:РАЗ[ЪЬ][ЕЁ]М|КОННЕКТОР|ГНЕЗДО|ВИЛКА|КЛЕММНИК|CONN|HEADER|RJ45)\b", t):
        return CONNECTOR
    if re.match(r"^(?:МИКРОСХЕМА|IC)\b", t):
        return IC
    if LED_WORD.search(t) and not re.search(r"\bLED DRIVER\b", t):
        return LED
    if DIODE_WORD.search(t) or re.match(r"^1N\d{3,}[A-Z0-9-]*\b", t):
        return DIODE
    if CONNECTOR_WORD.search(t) and not re.search(r"\b(?:КАБЕЛЬ|МОДУЛЯ|СБОРКА|КОРПУСА)\b", t):
        return CONNECTOR
    return semiconductor_kind(name)


def semiconductor_kind(name):
    t = name.strip().upper()
    if re.match(r"^(?:АДАПТЕР|ПАНЕЛЬ|ПЛАТА|КОЛОДКА|РАЗЪЕМ|КАБЕЛЬ|РЕЗИСТОР|КОНДЕНСАТОР)\b", t):
        return None
    if IC_WORD.search(t) and not t.startswith("ТРАНЗИСТОР"):
        return IC
    if TR_WORD.search(t) or re.match(r"^2N[0-9]{3,}[A-Z0-9-]*\b", t):
        return TRANSISTOR


CONTACT_MIX = re.compile(r"\b(\d+)([PS])\s*\+\s*(\d+)([PS])\b")


def extract_marking(name, kind=None):
    """Явные обозначения серий имеют приоритет перед оценкой остальных слов."""
    text = prepare_marking_text(name, kind)
    explicit = known_marking(text, kind)
    if explicit:
        return explicit
    return best_marking_candidate(text, kind)


def prepare_marking_text(name, kind):
    text = re.sub(r"\((?:MAIN|CPU|FAN|CS|SN|PSU)[^)]*\)", " ", name.upper())
    if kind in (LED, None):
        text = re.sub(r"\d+(?:\.\d+)?MA(?=LTST-|KPT-|KPH|SML-|APFA|\d{2}-\d+)", " ", text)
    if kind == CONNECTOR:
        text = re.sub(r"\bP/N\s*", " ", text)
        text = re.sub(r"СЕРИЯ\s+\S+", " ", text)
        text = CONTACT_MIX.sub(" ", text)
        text = re.sub(r"\b\d+(?:[.,]\d+)?A/?\d+(?:[.,]\d+)?V\b", " ", text)
    return text


def known_marking(text, kind):
    if kind in (CONNECTOR, IC, None):
        explicit = re.search(
            r"\b(?:[PC]HU-\d+|USBB-\dJ|WNMECOO-[A-Z0-9-]+|1782A\dBF\d+A|HHN-E?PROM|HHN-EEPROM|110\d{7}AEE|АС-\d{2})\b",
            text,
        )
        if explicit:
            return explicit[0]
        if re.search(r"\bH3\s+ALLWINNER\b", text):
            return "H3"
    # Отдельные серии начинаются с обозначения интерфейса или корпуса.
    specific = re.search(
        r"\b(?:USB25\d{2}[A-Z]?-[A-Z0-9/-]+|LIS[23]DH[A-Z]+|PSOT\d+C(?:-[A-Z0-9-]+)?|SMA\dJ\d+[A-Z]+|ESD\d{4}[A-Z][A-Z0-9]+|CDSOT\d+-[A-Z0-9]+|SMF\d+C\.TCT|USB-A\d[A-Z0-9]+-[A-Z0-9]+|К?\d{4}В[АЕК]\d+[A-Z]*|\d{10,12}A)\b",
        text,
    )
    if specific:
        return specific[0]
    if kind in (IC, LED, None):
        code = re.search(r"\b(?:\d{6,}-\d{1,3}|\d{4}_\d{3}_\d{5})\b", text)
        if code:
            return code[0]
    return None


def best_marking_candidate(text, kind):
    """При равном весе выбираем более раннее обозначение в строке."""
    candidates = []
    for m in MODEL.finditer(text):
        part = m[1].rstrip(".")
        if kind in (CONNECTOR, None) and NUMERIC_PART.fullmatch(part) and sum(c.isdigit() for c in part) >= 6:
            candidates.append((len(part) + 8, -m.start(), part))
            continue
        if kind in (DIODE, LED, CONNECTOR, None):
            if re.fullmatch(r"(?:[0-9.]+(?:U?A|MA)(?:SOD|SOT)\d+|\d+[PNU]F|POWERDI\d+-\d+)", part):
                continue
            if kind in (CONNECTOR, None) and re.match(
                r"^(?:PIP\d+SP|LP-\d+$|[HP]\d+\.|\d+MPOST|\d+GB/S|\d+DPX|\d+U(?:BLACK|\d+OHM)|\d+-PIN|\d+M/F|[0-9.]+X[\d.]+$|USB-\d|ATX\d|PCIX\d|CS\d{4}$|FS\d-?G\d|SFF-\d)",
                part,
            ):
                continue
            if DESCRIPTOR.fullmatch(part):
                continue
            if kind == CONNECTOR and re.fullmatch(r"\d+(?:\.\d+)?[A-Z]{1,3}", part) and len(part) < 7:
                continue
        if len(part) < 4 or not re.search("[A-Z]", part) or not re.search("[0-9]", part):
            continue
        if (
            re.search(r"(?:^|\+)(?:[A-Z]*BGA|[A-Z]*QFN|[A-Z]*DFN|SOP|SOT|QNF)[-]?\d", part)
            or NOT_MODEL.fullmatch(part)
            or re.match(r"^\d+(?:\.\d+)?[AV](?:DFN|QFN|SOT)", part)
        ):
            continue
        if part.endswith("ADJ") and not part.endswith("-ADJ") and "BUCK" in text:
            part = part[:-3]
        digits = sum(c.isdigit() for c in part)
        if (
            digits < 2 and not (kind in (DIODE, None) and re.fullmatch(r"[A-Z]{2,}\d[A-Z]+", part))
        ) or re.fullmatch(r"\d{1,5}[A-Z]", part):
            continue
        weight = min(len(part), 14) + min(digits, 6) + 4 * bool(re.search(r"[A-Z]\d\d", part))
        candidates.append((weight, -m.start(), part))
    return max(candidates)[2] if candidates else None


# У пассивных компонентов модель иногда указана вместо номинала.
MODEL_ONLY = {
    "Резистор": r"NCP\d+[A-Z]+\d+[A-Z0-9]+",
    "Дроссель": r"(?:BLM|VLS|STPI|SWRH|WCM|CDRH|SRP|SRU)\d[\w.-]+",
    "Предохранитель": r"(?:0ZCG|F12F|MF-NSMF|0\d{6}\.)[\w.-]+",
    "Кварцевый генератор": r"(?:MC\d|FK\d|7X\d|D3SX|ECS-|GC\d|SX32|SXO|SIT\d|\d{12}A)[\w.-]*|SG\d+[A-Z]+\s+\d+[\w.-]*",
    "Кварцевый резонатор": r"(?:8Z\d|CX\d|E3SB|ECS-|FC-\d|F[KL]\d|M\d{4}|SX32|XDMC|XXHE)[\w.,-]*",
}


def passive_model(title, kind):
    if kind not in MODEL_ONLY:
        return None
    match = re.search(token(MODEL_ONLY[kind]), title.upper())
    return match[0].rstrip(",.") if match else None


def named_passive(title):
    text = title.upper()
    passive = quartz_kind(title)
    if not passive:
        if re.search(token(COIL), text):
            passive = "Дроссель"
        elif re.search(token(FUSE), text):
            passive = "Предохранитель"
    if text.startswith("РЕЗИСТОР ПЕРЕМЕННЫЙ"):
        passive = "Резистор"
    model = passive_model(title, passive)
    if model and not re.search(
        r"(?<!\w)\d+(?:[.,]\d+)?\s*(?:[MK]?HZ|[МК]?ГЦ|[UN]H|МКГН|[АA])\b", text.replace(model, "")
    ):
        return passive, model


def query_marking(title):
    """Поиск допускает отдельную модель без семейства, например STM32F103C8T6."""
    if pair := named_passive(title):
        return pair
    family = marking_family(title)
    if not family and re.fullmatch(r"К?\d{4}В[АЕК]\d+[A-Z]*", title.upper()):
        return IC, title.upper()
    if not family and not re.match(
        r"^(?:[A-Z0-9][A-Z0-9+_.#/,\\-]*\d[A-Z0-9+_.#/,\\-]*)(?:\s|$)", title.upper()
    ):
        return None, None
    if quartz_kind(title):
        return None, None
    return family, extract_marking(title, family)


# Характеристики компонентов без явной маркировки

DESCRIPTIVE = {
    CONNECTOR: "interface contacts contact_mix rows pitch ports design mount mounting_code orientation height dimensions gender current voltage".split(),
    DIODE: "design voltage current power package protection".split(),
    TRANSISTOR: "design channel voltage current power package".split(),
    LED: "color wavelength diameter intensity mount package voltage current".split(),
    IC: "design package current capacity_bits channels".split(),
}


def measure(value, unit, scale=1):
    return {"value": number(value, scale), "unit": unit}


def connector_specs(text):
    """Разводим контакты колодки, компоновку портов и число выводов корпуса."""
    fields = {}
    text = re.sub(r"(\bP\s*=?\s*\d+(?:[.,]\d+)?)(?=H\d)", r"\1 ", text)
    parse_connector_interface(text, fields)
    parse_connector_construction(text, fields)
    parse_connector_contacts(text, fields)
    parse_connector_mounting(text, fields)
    parse_connector_ratings(text, fields)
    return fields


def parse_connector_interface(text: str, fields: dict) -> None:
    family = re.search(
        r"(?<!\w)(?:MICRO[- ]?FIT|MINI[- ]?FIT|MICRO[- ]?USB|MINI[- ]?USB|USB(?:[- ]?[23](?:\.0)?)?(?:[- ](?:TYPE[- ]?)?[ABC])?"
        r"|RJ[- ]?\d{2}|QSFP(?:28|56|[-+]DD|\+)?|SFP(?:28|\+)?|OSFP|XFP|HDMI|M\.2(?:-[A-Z])?"
        r"|DDR[345]?|PCI(?:E|X)?(?: ?X?\d+)?|SATA|BTB|DB-?\d+|D-SUB|SMA|SMB|MCX|FPC|FFC|ATX|JTAG|IDC|LVDS|AУДИО|АУДИО)(?!\w)",
        text,
    )
    if family:
        fields["interface"] = family[0]
    elif re.search(r"\bHI POWER\b", text):
        fields["interface"] = "HI POWER"
    else:
        other = re.search(
            r"[СC]1[3456]\b|DISPLAY ?PORT|N-TYPE|ПРИКУРИВАТЕЛЯ|ТЕЛЕФОННЫЙ|HYBRID POWER|ПИТАНИЯ|СКОТЧЛОК", text
        )
        if other:
            fields["interface"] = other[0]


def parse_connector_construction(text: str, fields: dict) -> None:
    mix = CONTACT_MIX.search(text)
    if mix and mix[2] != mix[4]:
        contacts = {mix[2]: int(mix[1]), mix[4]: int(mix[3])}
        fields["contact_mix"] = f"{contacts['P']}P+{contacts['S']}S"
        fields["contacts"] = str(sum(contacts.values()))
    if mounting := re.search(r"\bPIP\d+SP\d+(?:[.,]\d+)?\b", text):
        fields["mounting_code"] = mounting[0].replace(",", ".")
    if re.search(r"\bOFFSET\b", text):
        fields["design"] = "OFFSET"
    dims = re.search(r"\b\d+[.,]\d+\s*[XХ×]\s*\d+[.,]\d+(?:[XХ×]\d+)?(?=\s*(?:ММ|MM))", text)
    if dims:
        fields["dimensions"] = re.sub(r"\s*[XХ×]\s*", " × ", dims[0].replace(",", "."))
    gender = re.search(r"\b(?:FEMALE|MALE|ГНЕЗДОВОЙ|ШТЫРЕВАЯ)\b|N-TYPE\([MF]\)", text)
    if gender:
        fields["gender"] = gender[0]
    design = re.search(
        r"\b(?:КЛЕММНИК|ВИЛКА|ГНЕЗДО|PIN HEADER|HEADER BOX|BOX HEADER|CAGE|PIN STICK|RCPT|HEADER|JACK|ШТЕКЕР)\b",
        text,
    )
    if design:
        fields["design"] = design[0]
    for key, pattern in (
        ("pitch", r"(?:\bШАГ(?:ОМ)?\s*[:=]?\s*|\bP\s*=?\s*)(\d+(?:[.,]\d+)?)\s*(?:ММ|MM)?(?=H\d|[^\w.,]|$)"),
        ("height", r"\bH\s*=?\s*(\d+(?:[.,]\d+)?)\s*(?:ММ|MM)?(?!\w|[.,]\d)"),
    ):
        match = re.search(pattern, text)
        if match:
            fields[key] = measure(match[1], "mm")


def parse_connector_contacts(text: str, fields: dict) -> None:
    ports = re.search(r"(\d+)\s*(?:PORTS?|ПОРТ(?:А|ОВ)?)\b", text)
    layout = re.search(r"(?<![\w.,])(\d+)\s*[XХ×]\s*(\d+)P?(?!\w|[.,]\d|\s*(?:MM|ММ))", text)
    header = re.search(r"\b(\d+)PX(\d+)R\b", text)
    pins = re.search(r"\b(\d+)[- ]*(?:PINS?|ПИН(?:А|ОВ)?|КОНТАКТ(?:А|ОВ)?|P)(?!\w)", text)
    modular = re.search(r"\b(\d+)P(\d+)C\b", text)
    if ports:
        fields["ports"] = ports[1]
    if modular:
        fields["contacts"] = modular[2]
    if header:
        fields.update(rows=header[2], contacts=str(int(header[1]) * int(header[2])))
    elif layout and re.search(r"RJ|SFP|CAGE|OSFP|USB|XFP", text):
        fields.setdefault("ports", str(int(layout[1]) * int(layout[2])))
    elif layout and ("pitch" in fields or re.search("ВИЛКА|КЛЕММНИК|HEADER|PIN", text)):
        fields.update(rows=layout[1], contacts=str(int(layout[1]) * int(layout[2])))
    elif pins:
        fields.setdefault("contacts", pins[1])


def parse_connector_mounting(text: str, fields: dict) -> None:
    mount = re.search(r"\b(SMD|SMT|THT|DIP|PIP|PRESS[- ]FIT)(?=\d|\b)", text)
    if mount:
        fields["mount"] = mount[1]
    angle = re.search(r"\b(90|180)(?:[MF]|°)?\b|УГЛОВ|ПРЯМОЙ|ВЕРТИКАЛЬН|ГОРИЗОНТАЛЬН", text)
    if angle:
        fields["orientation"] = (
            angle[1] + "°"
            if angle[1]
            else {
                "УГЛОВ": "угловой",
                "ПРЯМОЙ": "прямой",
                "ВЕРТИКАЛЬН": "вертикальный",
                "ГОРИЗОНТАЛЬН": "горизонтальный",
            }[angle[0]]
        )


def parse_connector_ratings(text: str, fields: dict) -> None:
    for key, suffix, unit in [("voltage", "[VВ]", "V"), ("current", "[AА]", "A")]:
        value = re.search(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*" + suffix + r"\b", text)
        if value:
            fields[key] = measure(value[1], unit)
    if ratings := re.search(r"\b(\d+(?:[.,]\d+)?)A/?(\d+(?:[.,]\d+)?)V\b", text):
        fields.update(current=measure(ratings[1], "A"), voltage=measure(ratings[2], "V"))


def electronic_specs(text, kind):
    """Параметры без заводского номера полезны для поиска, но не доказывают взаимозаменяемость."""
    fields = {}
    package = re.search(
        r"\b(?:(?:[HVTP]?QFN|V?SONP?|T?S?SOP|HSOP|SOIC|SOT|SOD|SO|SC|TO|DO|DFN|FCPBGA|POWERDI)(?:-CLIP)?-?\d[\w.-]*|SM[ABCС]|0402|0603|0805|0606|1608|1615|1208|2013|3010|1204)\b",
        text,
    )
    if package:
        fields["package"] = package[0]
    for key, suffix, unit in [
        ("voltage", "(?:DC)?[VВ]", "V"),
        ("current", "[AА]", "A"),
        ("power", "(?:W|ВТ)", "W"),
    ]:
        if key not in DESCRIPTIVE[kind]:
            continue
        match = re.search(r"(?<![\w./])(?<!\d,)(\d+(?:[.,]\d+)?)\s*(МК|[MUМΜ]?)" + suffix + r"(?!\w)", text)
        if match:
            scale = {"М": ".001", "M": ".001", "МК": ".000001", "U": ".000001", "Μ": ".000001"}.get(
                match[2], "1"
            )
            fields[key] = measure(match[1], unit, Decimal(scale))
    if kind == LED:
        parse_led_specs(text, fields)
    else:
        parse_semiconductor_specs(text, kind, fields)
    return fields


def parse_led_specs(text: str, fields: dict) -> None:
    waves = re.findall(r"(\d{3})\s*(?:НМ|NM)\b", text)
    if waves:
        fields["wavelength"] = {"value": "/".join(waves), "unit": "nm"}
    colors = re.findall("КРАСН|ЗЕЛ[ЕЁ]Н|Ж[ЕЁ]ЛТ|СИНИ|ГОЛУБ|БЕЛЫ|ОРАНЖЕВ", text)
    if colors:
        fields["color"] = "/".join(
            {
                "КРАСН": "красный",
                "ЗЕЛЕН": "зелёный",
                "ЖЕЛТ": "жёлтый",
                "СИНИ": "синий",
                "ГОЛУБ": "голубой",
                "БЕЛЫ": "белый",
                "ОРАНЖЕВ": "оранжевый",
            }[c.replace("Ё", "Е")]
            for c in colors
        )
    for key, pattern, unit in (
        ("diameter", r"\b(\d+)\s*(?:ММ|MM)\b", "mm"),
        ("intensity", r"\b(\d+(?:-\d+)?)\s*(?:МКД|MCD)\b", "mcd"),
    ):
        m = re.search(pattern, text)
        if m:
            fields[key] = {"value": m[1], "unit": unit}
    mount = re.search(r"\b(?:SMD|THT|SMT)\b", text)
    if mount:
        fields["mount"] = mount[0]


def parse_semiconductor_specs(text: str, kind: str, fields: dict) -> None:
    design = re.search(
        r"ШОТТКИ|SCHOTTKY|СТАБИЛИТРОН|ВЫПРЯМИТЕЛЬНЫЙ|TVS|СУПРЕССОР|ЭСР|ПОЛЕВОЙ|БИПОЛЯРНЫЙ|MOSFET|FET|EEPROM|DDR[L]?[345]|LDO|PWM BUCK|SUPERVISORY|UNDER-VOLTAGE-SENSOR|LINEAR REGULATOR",
        text,
    )
    if design:
        fields["design"] = design[0]
    if kind == TRANSISTOR:
        channel = re.search(r"\b([NP])[- ]\s*(?:CH|КАНАЛ)|\b(NPN|PNP)\b", text)
        if channel:
            fields["channel"] = channel[1] or channel[2]
    if kind == DIODE:
        kv = re.search(r"(\d+(?:/\d+)?)\s*КВ\b", text)
        if kv:
            fields["protection"] = {"value": kv[1], "unit": "kV"}
    if kind == IC:
        bits = re.search(r"(\d+)\s*(КБИТ|MB|BIT)\b", text)
        if bits:
            fields["capacity_bits"] = bits[0]
        channels = re.search(r"(\d+)\s*(?:CHANNEL|КАНАЛ)", text)
        if channels:
            fields["channels"] = channels[1]


def parse_marked_component(name, kind):
    fields = {"kind": kind}
    model = extract_marking(name, kind)
    if model:
        fields["marking"] = model
    elif kind == CONNECTOR:
        fields.update(connector_specs(name.upper()))
    else:
        fields.update(electronic_specs(name.upper(), kind))
    return fields


# Результат разбора и совместимость с сохранёнными записями


def build_specs(fields: dict) -> dict:
    """Добавить единицы измерения только к размерным полям."""
    return {
        key: {"value": value, "unit": UNITS[key]} if key in UNITS else value for key, value in fields.items()
    }


def remaining_text(context: ParseContext) -> str:
    return re.sub(r"[\s,|;]+", " ", context.remaining_text).strip()


def with_marking(row):
    # Для старых записей используем временное представление до подтверждения.
    saved = row.get("specs", {})
    if saved.get("kind") == CONNECTOR and CONTACT_MIX.fullmatch(saved.get("marking", "")):
        return {**row, "specs": parse_marked_component(row["name"], CONNECTOR)}
    if not saved:
        kind = marking_family(row["name"])
        if kind and not quartz_kind(row["name"]):
            fields = parse_marked_component(row["name"], kind)
            if "marking" in fields:
                return {**row, "specs": fields}
    return row


# Обработчики пассивных компонентов принимают ctx, обработчики CHIPS — имя и семейство.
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
