"""Маркировки, компоненты с моделью и поиск по сходству."""

import re
from decimal import Decimal

from .passive import COIL, FUSE, quartz_kind, token
from .schema import number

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
    t = re.sub(r"\((?:MAIN|CPU|FAN|CS|SN|PSU)[^)]*\)", " ", name.upper())
    if kind in (LED, None):
        t = re.sub(r"\d+(?:\.\d+)?MA(?=LTST-|KPT-|KPH|SML-|APFA|\d{2}-\d+)", " ", t)
    if kind == CONNECTOR:
        t = re.sub(r"\bP/N\s*", " ", t)
        t = re.sub(r"СЕРИЯ\s+\S+", " ", t)
        t = CONTACT_MIX.sub(" ", t)
        t = re.sub(r"\b\d+(?:[.,]\d+)?A/?\d+(?:[.,]\d+)?V\b", " ", t)
    if kind in (CONNECTOR, IC, None):
        explicit = re.search(
            r"\b(?:[PC]HU-\d+|USBB-\dJ|WNMECOO-[A-Z0-9-]+|1782A\dBF\d+A|HHN-E?PROM|HHN-EEPROM|110\d{7}AEE|АС-\d{2})\b",
            t,
        )
        if explicit:
            return explicit[0]
        if re.search(r"\bH3\s+ALLWINNER\b", t):
            return "H3"
    # Отдельные серии начинаются с обозначения интерфейса или корпуса.
    specific = re.search(
        r"\b(?:USB25\d{2}[A-Z]?-[A-Z0-9/-]+|LIS[23]DH[A-Z]+|PSOT\d+C(?:-[A-Z0-9-]+)?|SMA\dJ\d+[A-Z]+|ESD\d{4}[A-Z][A-Z0-9]+|CDSOT\d+-[A-Z0-9]+|SMF\d+C\.TCT|USB-A\d[A-Z0-9]+-[A-Z0-9]+|К?\d{4}В[АЕК]\d+[A-Z]*|\d{10,12}A)\b",
        t,
    )
    if specific:
        return specific[0]
    if kind in (IC, LED, None):
        code = re.search(r"\b(?:\d{6,}-\d{1,3}|\d{4}_\d{3}_\d{5})\b", t)
        if code:
            return code[0]
    candidates = []
    for m in MODEL.finditer(t):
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
        if part.endswith("ADJ") and not part.endswith("-ADJ") and "BUCK" in t:
            part = part[:-3]
        digits = sum(c.isdigit() for c in part)
        if (
            digits < 2 and not (kind in (DIODE, None) and re.fullmatch(r"[A-Z]{2,}\d[A-Z]+", part))
        ) or re.fullmatch(r"\d{1,5}[A-Z]", part):
            continue
        weight = min(len(part), 14) + min(digits, 6) + 4 * bool(re.search(r"[A-Z]\d\d", part))
        candidates.append((weight, -m.start(), part))
    return max(candidates)[2] if candidates else None


DESCRIPTIVE = {
    CONNECTOR: "interface contacts contact_mix rows pitch ports design mount mounting_code orientation height dimensions gender current voltage".split(),
    DIODE: "design voltage current power package protection".split(),
    TRANSISTOR: "design channel voltage current power package".split(),
    LED: "color wavelength diameter intensity mount package voltage current".split(),
    IC: "design package current capacity_bits channels".split(),
}


def measure(value, unit, scale=1):
    return {"value": number(value, scale), "unit": unit}


def connector_specs(t):
    """Разводим контакты колодки, компоновку портов и число выводов корпуса."""
    fields = {}
    t = re.sub(r"(\bP\s*=?\s*\d+(?:[.,]\d+)?)(?=H\d)", r"\1 ", t)
    family = re.search(
        r"(?<!\w)(?:MICRO[- ]?FIT|MINI[- ]?FIT|MICRO[- ]?USB|MINI[- ]?USB|USB(?:[- ]?[23](?:\.0)?)?(?:[- ](?:TYPE[- ]?)?[ABC])?"
        r"|RJ[- ]?\d{2}|QSFP(?:28|56|[-+]DD|\+)?|SFP(?:28|\+)?|OSFP|XFP|HDMI|M\.2(?:-[A-Z])?"
        r"|DDR[345]?|PCI(?:E|X)?(?: ?X?\d+)?|SATA|BTB|DB-?\d+|D-SUB|SMA|SMB|MCX|FPC|FFC|ATX|JTAG|IDC|LVDS|AУДИО|АУДИО)(?!\w)",
        t,
    )
    if family:
        fields["interface"] = family[0]
    elif re.search(r"\bHI POWER\b", t):
        fields["interface"] = "HI POWER"
    else:
        other = re.search(
            r"[СC]1[3456]\b|DISPLAY ?PORT|N-TYPE|ПРИКУРИВАТЕЛЯ|ТЕЛЕФОННЫЙ|HYBRID POWER|ПИТАНИЯ|СКОТЧЛОК", t
        )
        if other:
            fields["interface"] = other[0]
    mix = CONTACT_MIX.search(t)
    if mix and mix[2] != mix[4]:
        contacts = {mix[2]: int(mix[1]), mix[4]: int(mix[3])}
        fields["contact_mix"] = f"{contacts['P']}P+{contacts['S']}S"
        fields["contacts"] = str(sum(contacts.values()))
    if mounting := re.search(r"\bPIP\d+SP\d+(?:[.,]\d+)?\b", t):
        fields["mounting_code"] = mounting[0].replace(",", ".")
    if re.search(r"\bOFFSET\b", t):
        fields["design"] = "OFFSET"
    dims = re.search(r"\b\d+[.,]\d+\s*[XХ×]\s*\d+[.,]\d+(?:[XХ×]\d+)?(?=\s*(?:ММ|MM))", t)
    if dims:
        fields["dimensions"] = re.sub(r"\s*[XХ×]\s*", " × ", dims[0].replace(",", "."))
    gender = re.search(r"\b(?:FEMALE|MALE|ГНЕЗДОВОЙ|ШТЫРЕВАЯ)\b|N-TYPE\([MF]\)", t)
    if gender:
        fields["gender"] = gender[0]
    design = re.search(
        r"\b(?:КЛЕММНИК|ВИЛКА|ГНЕЗДО|PIN HEADER|HEADER BOX|BOX HEADER|CAGE|PIN STICK|RCPT|HEADER|JACK|ШТЕКЕР)\b",
        t,
    )
    if design:
        fields["design"] = design[0]
    for key, pattern in (
        ("pitch", r"(?:\bШАГ(?:ОМ)?\s*[:=]?\s*|\bP\s*=?\s*)(\d+(?:[.,]\d+)?)\s*(?:ММ|MM)?(?=H\d|[^\w.,]|$)"),
        ("height", r"\bH\s*=?\s*(\d+(?:[.,]\d+)?)\s*(?:ММ|MM)?(?!\w|[.,]\d)"),
    ):
        match = re.search(pattern, t)
        if match:
            fields[key] = measure(match[1], "mm")
    ports = re.search(r"(\d+)\s*(?:PORTS?|ПОРТ(?:А|ОВ)?)\b", t)
    layout = re.search(r"(?<![\w.,])(\d+)\s*[XХ×]\s*(\d+)P?(?!\w|[.,]\d|\s*(?:MM|ММ))", t)
    header = re.search(r"\b(\d+)PX(\d+)R\b", t)
    pins = re.search(r"\b(\d+)[- ]*(?:PINS?|ПИН(?:А|ОВ)?|КОНТАКТ(?:А|ОВ)?|P)(?!\w)", t)
    modular = re.search(r"\b(\d+)P(\d+)C\b", t)
    if ports:
        fields["ports"] = ports[1]
    if modular:
        fields["contacts"] = modular[2]
    if header:
        fields.update(rows=header[2], contacts=str(int(header[1]) * int(header[2])))
    elif layout and re.search(r"RJ|SFP|CAGE|OSFP|USB|XFP", t):
        fields.setdefault("ports", str(int(layout[1]) * int(layout[2])))
    elif layout and ("pitch" in fields or re.search("ВИЛКА|КЛЕММНИК|HEADER|PIN", t)):
        fields.update(rows=layout[1], contacts=str(int(layout[1]) * int(layout[2])))
    elif pins:
        fields.setdefault("contacts", pins[1])
    mount = re.search(r"\b(SMD|SMT|THT|DIP|PIP|PRESS[- ]FIT)(?=\d|\b)", t)
    if mount:
        fields["mount"] = mount[1]
    angle = re.search(r"\b(90|180)(?:[MF]|°)?\b|УГЛОВ|ПРЯМОЙ|ВЕРТИКАЛЬН|ГОРИЗОНТАЛЬН", t)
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
    for key, suffix, unit in [("voltage", "[VВ]", "V"), ("current", "[AА]", "A")]:
        value = re.search(r"(?<![\w.])(\d+(?:[.,]\d+)?)\s*" + suffix + r"\b", t)
        if value:
            fields[key] = measure(value[1], unit)
    if ratings := re.search(r"\b(\d+(?:[.,]\d+)?)A/?(\d+(?:[.,]\d+)?)V\b", t):
        fields.update(current=measure(ratings[1], "A"), voltage=measure(ratings[2], "V"))
    return fields


def electronic_specs(t, kind):
    """Параметры без заводского номера полезны для поиска, но не доказывают взаимозаменяемость."""
    fields = {}
    package = re.search(
        r"\b(?:(?:[HVTP]?QFN|V?SONP?|T?S?SOP|HSOP|SOIC|SOT|SOD|SO|SC|TO|DO|DFN|FCPBGA|POWERDI)(?:-CLIP)?-?\d[\w.-]*|SM[ABCС]|0402|0603|0805|0606|1608|1615|1208|2013|3010|1204)\b",
        t,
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
        match = re.search(r"(?<![\w./])(?<!\d,)(\d+(?:[.,]\d+)?)\s*(МК|[MUМΜ]?)" + suffix + r"(?!\w)", t)
        if match:
            scale = {"М": ".001", "M": ".001", "МК": ".000001", "U": ".000001", "Μ": ".000001"}.get(
                match[2], "1"
            )
            fields[key] = measure(match[1], unit, Decimal(scale))
    if kind == LED:
        waves = re.findall(r"(\d{3})\s*(?:НМ|NM)\b", t)
        if waves:
            fields["wavelength"] = {"value": "/".join(waves), "unit": "nm"}
        colors = re.findall("КРАСН|ЗЕЛ[ЕЁ]Н|Ж[ЕЁ]ЛТ|СИНИ|ГОЛУБ|БЕЛЫ|ОРАНЖЕВ", t)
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
            m = re.search(pattern, t)
            if m:
                fields[key] = {"value": m[1], "unit": unit}
        mount = re.search(r"\b(?:SMD|THT|SMT)\b", t)
        if mount:
            fields["mount"] = mount[0]
    else:
        design = re.search(
            r"ШОТТКИ|SCHOTTKY|СТАБИЛИТРОН|ВЫПРЯМИТЕЛЬНЫЙ|TVS|СУПРЕССОР|ЭСР|ПОЛЕВОЙ|БИПОЛЯРНЫЙ|MOSFET|FET|EEPROM|DDR[L]?[345]|LDO|PWM BUCK|SUPERVISORY|UNDER-VOLTAGE-SENSOR|LINEAR REGULATOR",
            t,
        )
        if design:
            fields["design"] = design[0]
        if kind == TRANSISTOR:
            channel = re.search(r"\b([NP])[- ]\s*(?:CH|КАНАЛ)|\b(NPN|PNP)\b", t)
            if channel:
                fields["channel"] = channel[1] or channel[2]
        if kind == DIODE:
            kv = re.search(r"(\d+(?:/\d+)?)\s*КВ\b", t)
            if kv:
                fields["protection"] = {"value": kv[1], "unit": "kV"}
        if kind == IC:
            bits = re.search(r"(\d+)\s*(КБИТ|MB|BIT)\b", t)
            if bits:
                fields["capacity_bits"] = bits[0]
            channels = re.search(r"(\d+)\s*(?:CHANNEL|КАНАЛ)", t)
            if channels:
                fields["channels"] = channels[1]
    return fields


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
    passive = quartz_kind(title) or (
        "Дроссель"
        if re.search(token(COIL), title.upper())
        else "Предохранитель"
        if re.search(token(FUSE), title.upper())
        else None
    )

    if title.upper().startswith("РЕЗИСТОР ПЕРЕМЕННЫЙ"):
        passive = "Резистор"
    model = passive_model(title, passive)
    if model and not re.search(
        r"(?<!\w)\d+(?:[.,]\d+)?\s*(?:[MK]?HZ|[МК]?ГЦ|[UN]H|МКГН|[АA])\b", title.upper().replace(model, "")
    ):
        return passive, model


def query_marking(title):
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


def marking_key(model):
    return re.sub(r"[-_./,\s]", "", model.upper())


def marking_diff(query, model):
    """Сравниваем исходные обозначения с разделителями, не меняя расчёт сходства."""
    from difflib import SequenceMatcher

    matcher = SequenceMatcher(None, query.upper(), model.upper(), autojunk=False)
    return [[query[a:b], model[c:d], op != "equal"] for op, a, b, c, d in matcher.get_opcodes()]


def marking_rank(query, model):
    """Только 100 означает точное совпадение. Остальные оценки служат для сортировки."""
    from difflib import SequenceMatcher

    a, b = marking_key(query), marking_key(model)
    if query.upper() == model.upper():
        return 100
    if a == b:
        return 99
    if len(a) < 4 or len(b) < 4:
        return 0
    # Различие упаковки остаётся подсказкой даже для известной серии.
    if any(re.fullmatch(rx, a) and re.fullmatch(rx, b) for rx in (r"TPS2065DBV[RT]", r"LM358DR?")):
        return 98
    if re.fullmatch(r"STM32F103C[8B]T6", a) and re.fullmatch(r"STM32F103C[8B]T6", b):
        return 75
    if (
        re.fullmatch(r"74HCT?\d+", a)
        and re.fullmatch(r"74HCT?\d+", b)
        and a.startswith("74HCT") != b.startswith("74HCT")
    ):
        return 70
    if a in b or b in a:
        return min(98, 70 + round(28 * min(len(a), len(b)) / max(len(a), len(b))))
    # Порог показа задаёт пользователь. Группу по префиксу выбирает Markings.find.
    ratio = SequenceMatcher(None, a, b, autojunk=False).ratio()
    return round(90 * ratio)


DEFAULT_SIMILARITY = 10


class Markings:
    """По первым двум символам выбираем группу для более дорогого сравнения строк."""

    def __init__(self, rows):
        self.models = {}
        self.prefix = {}
        for row in rows:
            spec = row.get("specs", {})
            if spec.get("marking"):
                pair = (spec["kind"], spec["marking"])
                self.models.setdefault(pair, []).append(row)
                self.prefix.setdefault(marking_key(pair[1])[:2], set()).add(pair)

    def find(self, model, kind=None, limit=40, minimum=DEFAULT_SIMILARITY):
        results = []
        for family, value in self.prefix.get(marking_key(model)[:2], ()):
            rows = self.models[family, value]
            if kind and family != kind:
                continue
            score = marking_rank(model, value)
            if score and score >= minimum:
                results.extend((score, r) for r in rows)
        results.sort(key=lambda pair: (-pair[0], pair[1]["pn"]))
        return results[: max(limit, sum(score == 100 for score, _ in results))]
