"""Локальный каталог. Запуск без аргументов открывает веб-интерфейс."""

import json
import re
import sys
from decimal import Decimal
from pathlib import Path

from data_paths import prepare, ROOT
DB = ROOT / "data" / "catalog" / "components.json"
if __name__ == "__main__":
    prepare()
elif not DB.exists() and (ROOT / "components.json").exists():
    DB = ROOT / "components.json"
SIZES = [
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
MAKERS = [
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
LABEL = {
    "kind": "Тип",
    "capacitance": "Ёмкость, пФ",
    "resistance": "Сопротивление, Ом",
    "package": "Корпус",
    "tolerance": "Допуск, %",
    "voltage": "Напряжение, В",
    "dielectric": "Диэлектрик",
    "maker": "Производитель",
    "power": "Мощность, Вт",
}
NUM = r"(\d+(?:[.,]\d+)?)"
CAP = {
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
RES = {"": 1, "R": 1, "K": 1000, "К": 1000, "M": 10**6, "М": 10**6}


def number(value, factor=1):
    n = Decimal(value.replace(",", ".")) * factor
    return format(n.normalize(), "f")


UNITS = {
    "tcr": "ppm/°C",
    "capacitance_tolerance": "pF",
    "esr": "Ω",
    "resistance": "Ω",
    "capacitance": "pF",
    "power": "W",
    "voltage": "V",
    "tolerance": "%",
    "current": "A",
    "frequency": "Hz",
    "impedance": "Ω",
    "dc_resistance": "Ω",
    "inductance": "nH",
}
LABEL.update(
    capacitance_tolerance="Абсолютный допуск",
    esr="ESR",
    tcr="ТКС, ppm/°C",
    current="Ток",
    frequency="Частота",
    impedance="Импеданс",
    dc_resistance="Сопротивление постоянному току",
    inductance="Индуктивность",
)


def is_virtual(pn):
    return pn.strip().startswith(("24", "29"))


OHMS = (
    r"(\d+)([RKКMМ])(\d+)(?:OHMS?|ОМ|Ω)?|" + NUM + r"(?:\s*(MILLI|[KКMМ]?)(?:OHMS?|ОМ|Ω)|([RKКМM]))"
)
IND = NUM + r"\s*(МК|[UNΜМMН])(?:ГН|H)"
DIE = "X6S|X7R|X5R|X7S|X8R|Y5V|Z5U|C[0O]G|NP[0O]"
BEAD = "BEAD|БУСИНА|FERRITE BEAD|ФЕРРИТОВАЯ БУСИНА"
COIL = "ИНДУКТИВНОСТЬ|CHOKE|ДРОССЕЛЬ|INDUCTOR|КАТУШКА ИНДУКТИВНОСТИ"
RESISTOR = "RES(?:ISTOR)?|РЕЗИСТОР"
CAPACITOR = "CERCAP|ECAP|CAP(?:ACITOR)?|КОНДЕНСАТОР"


def token(pattern):
    return r"(?<!\w)(?:" + pattern + r")(?!\w)"


class Context:
    """Разобранные поля и остаток строки. Одну величину нельзя извлечь дважды как разные поля."""

    def __init__(self, text):
        self.rest = text
        self.fields = {}

    def put(self, key, value):
        if self.fields.setdefault(key, value) != value:
            raise ValueError(f"Противоречивые значения поля «{LABEL[key]}»")

    def consume(self, pattern, key, convert=lambda m: m[0]):
        def replace(m):
            self.put(key, convert(m))
            return " "

        self.rest = re.sub(token(pattern), replace, self.rest)

    def ohms(self, field):
        def replace(m):
            if m[1]:
                value = number(m[1] + "." + m[3], RES[m[2]])
            else:
                value = number(
                    m[4], Decimal(".001") if m[5] == "MILLI" else RES[m[5] or m[6] or ""]
                )
            self.put(field(m) if callable(field) else field, value)
            return " "

        self.rest = re.sub(token(OHMS), replace, self.rest)


FUSE = r"ПРЕДОХРАНИТЕЛЬ|FUSE|POLYFUSE|PPTC"


OSC = r"КВАРЦЕВЫЙ ГЕНЕРАТОР|ГЕНЕРАТОР КВАРЦЕВЫЙ|ОСЦИЛЛ?ЯТОР|9?OSC(?:ILLATOR)?|[TVОO]?CXO|XO|VCTCXO|ГЕНЕРАТОР"
XTAL = r"КВАРЦЕВЫЙ РЕЗОНАТОР|РЕЗОНАТОР КВАРЦЕВЫЙ|X['’]?TAL|CRYSTAL|КВАРЦ"
OUTPUT = r"LVCMOS|HCMOS|CMOS|LVPECL|PECL|LVDS|HCSL|TTL"
UNITS.update(ppm="ppm", load_pf="pF", jitter_fs="fs")
LABEL.update(
    ppm="Отклонение частоты",
    load_pf="Ёмкость нагрузки",
    jitter_fs="Джиттер",
    output="Тип выхода",
    osc_type="Исполнение",
    dimensions="Размеры, мм",
)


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


def parse_quartz(ctx):
    k = ctx.fields["kind"]
    if k == "Кварцевый генератор":
        ctx.consume("TCXO|VCXO|OCXO|VCTCXO", "osc_type")
        ctx.consume(OSC, "kind", lambda m: k)
        ctx.consume(OUTPUT, "output")
        ctx.consume(
            NUM + r"\s*(P|F)S", "jitter_fs", lambda m: number(m[1], 1000 if m[2] == "P" else 1)
        )
    else:
        ctx.consume(XTAL, "kind", lambda m: k)
        ctx.ohms("esr")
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


def detect_kind(ctx):
    def has(pattern):
        return re.search(token(pattern), ctx.rest)

    if ctx.quartz:
        return ctx.quartz
    if has("РЕЗОНАТОР|КВАРЦ|CRYSTAL"):
        return None
    if has(FUSE):
        return "Предохранитель"
    if has(BEAD) or ("frequency" in ctx.fields and has(OHMS) and not has(IND)):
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
    ctx.ohms("resistance")
    if "resistance" not in ctx.fields and "tolerance" in ctx.fields:
        bare = re.match(r"\s*(?:SMD\s+)?" + NUM + r"(?=\s|$)", ctx.rest)
        if bare and bare[1] not in SIZES:
            ctx.put("resistance", number(bare[1]))
            ctx.rest = ctx.rest[bare.end() :]


def parse_capacitor(ctx):
    consume = ctx.consume
    consume(CAPACITOR, "kind", lambda m: "Конденсатор")
    # Второй малый номинал в типовых записях CER — абсолютный допуск.
    if re.search(r"CER|КЕРАМИЧ|C0G|NP[O0]", ctx.rest):
        ctx.rest = re.sub(r"(\dPF\b.*?)[ ,]+\+?(0\.(?:1|25)PF)\b", r"\1 ±\2", ctx.rest)
    consume(
        r"(?:±|\+/?-)\s*" + NUM + r"\s*[PП][FФ]", "capacitance_tolerance", lambda m: number(m[1])
    )
    consume(NUM + r"\s*(МК|[PПNНUΜMМ]?)[FФ]", "capacitance", lambda m: number(m[1], CAP[m[2]]))
    consume(r"(\d+)([PNU])(\d+)", "capacitance", lambda m: number(m[1] + "." + m[3], CAP[m[2]]))
    consume(DIE, "dielectric", lambda m: "C0G" if m[0].startswith(("C", "NP")) else m[0])

    def esr(m):
        if m[5] != "MILLI" and not re.search(r"\bEDLC\b",ctx.rest):
            raise ValueError("Смешаны ёмкость и сопротивление")
        return "esr"

    ctx.ohms(esr)


def parse_inductor(ctx):
    ctx.consume(COIL, "kind", lambda m: "Дроссель")
    ctx.consume(IND, "inductance", lambda m: number(m[1], CAP[m[2]] // 1000))
    if "inductance" not in ctx.fields:
        ctx.ohms(lambda m: "dc_resistance" if m[5] == "MILLI" or "impedance" in ctx.fields else "impedance")
    else:
        ctx.ohms("dc_resistance")


def parse_bead(ctx):
    ctx.consume(BEAD, "kind", lambda m: "Ферритовая бусина")
    ctx.ohms(
        lambda m: "dc_resistance" if m[5] == "MILLI" or "impedance" in ctx.fields else "impedance"
    )


def parse_fuse(ctx):
    ctx.consume(FUSE, "kind", lambda m: "Предохранитель")
    ctx.consume(
        "САМОВОССТАНАВЛИВАЮЩИЙСЯ|RESETTABLE", "fuse_type", lambda m: "Самовосстанавливающийся"
    )
    ctx.ohms("resistance")


LABEL["fuse_type"] = "Вид предохранителя"
PARSERS = {
    "Кварцевый генератор": parse_quartz,
    "Кварцевый резонатор": parse_quartz,
    "Предохранитель": parse_fuse,
    "Резистор": parse_resistor,
    "Конденсатор": parse_capacitor,
    "Дроссель": parse_inductor,
    "Ферритовая бусина": parse_bead,
}


IC = "Микросхема"
TRANSISTOR = "Транзистор"
DIODE = "Диод"
LED = "Светодиод"
CONNECTOR = "Разъём"
CHIPS = (IC, TRANSISTOR, DIODE, LED, CONNECTOR)
LABEL["marking"] = "Маркировка"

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
        explicit = re.search(r"\b(?:[PC]HU-\d+|USBB-\dJ|WNMECOO-[A-Z0-9-]+|1782A\dBF\d+A|HHN-E?PROM|HHN-EEPROM|110\d{7}AEE|АС-\d{2})\b", t)
        if explicit:
            return explicit[0]
        if re.search(r"\bH3\s+ALLWINNER\b", t):
            return "H3"
    # Отдельные серии начинаются с обозначения интерфейса или корпуса.
    specific = re.search(r"\b(?:USB25\d{2}[A-Z]?-[A-Z0-9/-]+|LIS[23]DH[A-Z]+|PSOT\d+C(?:-[A-Z0-9-]+)?|SMA\dJ\d+[A-Z]+|ESD\d{4}[A-Z][A-Z0-9]+|CDSOT\d+-[A-Z0-9]+|SMF\d+C\.TCT|USB-A\d[A-Z0-9]+-[A-Z0-9]+|К?\d{4}В[АЕК]\d+[A-Z]*|\d{10,12}A)\b", t)
    if specific:
        return specific[0]
    if kind in (IC, LED, None):
        code = re.search(r"\b(?:\d{6,}-\d{1,3}|\d{4}_\d{3}_\d{5})\b", t)
        if code:
            return code[0]
    candidates = []
    for m in MODEL.finditer(t):
        part = m[1].rstrip(".")
        if (
            kind in (CONNECTOR, None)
            and NUMERIC_PART.fullmatch(part)
            and sum(c.isdigit() for c in part) >= 6
        ):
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
            if (
                kind == CONNECTOR
                and re.fullmatch(r"\d+(?:\.\d+)?[A-Z]{1,3}", part)
                and len(part) < 7
            ):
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


LABEL.update(
    contact_mix="Силовые и сигнальные контакты", mounting_code="Обозначение монтажа",
    gender="Тип контакта", interface="Интерфейс / серия", contacts="Контакты", rows="Ряды", pitch="Шаг, мм",
    mount="Монтаж", orientation="Ориентация", height="Высота, мм", ports="Порты",
    design="Исполнение", wavelength="Длина волны, нм", color="Цвет", diameter="Диаметр, мм",
    intensity="Сила света, мкд", channel="Канал", protection="Напряжение ЭСР, кВ",
    capacity_bits="Объём памяти", channels="Число каналов", package_alt="Второй код корпуса",
)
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
        r"|DDR[345]?|PCI(?:E|X)?(?: ?X?\d+)?|SATA|BTB|DB-?\d+|D-SUB|SMA|SMB|MCX|FPC|FFC|ATX|JTAG|IDC|LVDS|AУДИО|АУДИО)(?!\w)", t)
    if family:
        fields["interface"] = family[0]
    elif re.search(r"\bHI POWER\b", t):
        fields["interface"] = "HI POWER"
    else:
        other = re.search(r"[СC]1[3456]\b|DISPLAY ?PORT|N-TYPE|ПРИКУРИВАТЕЛЯ|ТЕЛЕФОННЫЙ|HYBRID POWER|ПИТАНИЯ|СКОТЧЛОК", t)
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
    design = re.search(r"\b(?:КЛЕММНИК|ВИЛКА|ГНЕЗДО|PIN HEADER|HEADER BOX|BOX HEADER|CAGE|PIN STICK|RCPT|HEADER|JACK|ШТЕКЕР)\b", t)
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
        fields["orientation"] = (angle[1] + "°" if angle[1] else
            {"УГЛОВ":"угловой", "ПРЯМОЙ":"прямой", "ВЕРТИКАЛЬН":"вертикальный",
             "ГОРИЗОНТАЛЬН":"горизонтальный"}[angle[0]])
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
    package = re.search(r"\b(?:(?:[HVTP]?QFN|V?SONP?|T?S?SOP|HSOP|SOIC|SOT|SOD|SO|SC|TO|DO|DFN|FCPBGA|POWERDI)(?:-CLIP)?-?\d[\w.-]*|SM[ABCС]|0402|0603|0805|0606|1608|1615|1208|2013|3010|1204)\b", t)
    if package:
        fields["package"] = package[0]
    for key, suffix, unit in [("voltage","(?:DC)?[VВ]","V"), ("current","[AА]","A"), ("power","(?:W|ВТ)","W")]:
        if key not in DESCRIPTIVE[kind]:
            continue
        match = re.search(r"(?<![\w./])(?<!\d,)(\d+(?:[.,]\d+)?)\s*(МК|[MUМΜ]?)" + suffix + r"(?!\w)", t)
        if match:
            scale = {"М":".001", "M":".001", "МК":".000001", "U":".000001","Μ":".000001"}.get(match[2],"1")
            fields[key] = measure(match[1], unit, Decimal(scale))
    if kind == LED:
        waves = re.findall(r"(\d{3})\s*(?:НМ|NM)\b", t)
        if waves:
            fields["wavelength"] = {"value":"/".join(waves), "unit":"nm"}
        colors = re.findall("КРАСН|ЗЕЛ[ЕЁ]Н|Ж[ЕЁ]ЛТ|СИНИ|ГОЛУБ|БЕЛЫ|ОРАНЖЕВ", t)
        if colors:
            fields["color"] = "/".join({"КРАСН":"красный","ЗЕЛЕН":"зелёный","ЖЕЛТ":"жёлтый","СИНИ":"синий",
                                       "ГОЛУБ":"голубой","БЕЛЫ":"белый","ОРАНЖЕВ":"оранжевый"}[c.replace("Ё","Е")] for c in colors)
        for key, pattern, unit in (("diameter",r"\b(\d+)\s*(?:ММ|MM)\b","mm"),
                                   ("intensity",r"\b(\d+(?:-\d+)?)\s*(?:МКД|MCD)\b","mcd")):
            m = re.search(pattern, t)
            if m:
                fields[key] = {"value":m[1],"unit":unit}
        mount = re.search(r"\b(?:SMD|THT|SMT)\b", t)
        if mount:
            fields["mount"] = mount[0]
    else:
        design = re.search(r"ШОТТКИ|SCHOTTKY|СТАБИЛИТРОН|ВЫПРЯМИТЕЛЬНЫЙ|TVS|СУПРЕССОР|ЭСР|ПОЛЕВОЙ|БИПОЛЯРНЫЙ|MOSFET|FET|EEPROM|DDR[L]?[345]|LDO|PWM BUCK|SUPERVISORY|UNDER-VOLTAGE-SENSOR|LINEAR REGULATOR", t)
        if design:
            fields["design"] = design[0]
        if kind == TRANSISTOR:
            channel = re.search(r"\b([NP])[- ]\s*(?:CH|КАНАЛ)|\b(NPN|PNP)\b", t)
            if channel:
                fields["channel"] = channel[1] or channel[2]
        if kind == DIODE:
            kv = re.search(r"(\d+(?:/\d+)?)\s*КВ\b", t)
            if kv:
                fields["protection"] = {"value":kv[1],"unit":"kV"}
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


PARSERS.update({k: parse_marked_component for k in CHIPS})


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
    passive = quartz_kind(title) or ("Дроссель" if re.search(token(COIL), title.upper())
                                     else "Предохранитель" if re.search(token(FUSE), title.upper()) else None)

    if title.upper().startswith("РЕЗИСТОР ПЕРЕМЕННЫЙ"):
        passive = "Резистор"
    model = passive_model(title, passive)
    if model and not re.search(r"(?<!\w)\d+(?:[.,]\d+)?\s*(?:[MK]?HZ|[МК]?ГЦ|[UN]H|МКГН|[АA])\b", title.upper().replace(model, "")):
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
    return [[query[a:b], model[c:d], op != "equal"]
            for op, a, b, c, d in matcher.get_opcodes()]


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
    if any(re.fullmatch(rx,a) and re.fullmatch(rx,b) for rx in
           (r"TPS2065DBV[RT]",r"LM358DR?")):
        return 98
    if re.fullmatch(r"STM32F103C[8B]T6",a) and re.fullmatch(r"STM32F103C[8B]T6",b):
        return 75
    if re.fullmatch(r"74HCT?\d+",a) and re.fullmatch(r"74HCT?\d+",b) and a.startswith("74HCT") != b.startswith("74HCT"):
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
        rest = re.sub(
            r"(PF|ПФ|PPM|PPB|MHZ|МГЦ|[PF]S|(?<=\d)[VВ])(?=\d|LVPECL|LVCMOS|LVDS)", r"\1 ", rest
        )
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
    consume(
        NUM + r"\s*([МM]?)[AА]", "current", lambda m: number(m[1], Decimal(".001") if m[2] else 1)
    )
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
        return {"pn": pn, "virtual": is_virtual(pn), "name": raw,
                "specs": {"kind": pair[0], "marking": pair[1]}, "unknown": ""}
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


def comparable(specs):
    """Старые выгрузки могут содержать NP0 вместо нормализованного C0G."""
    if str(specs.get("dielectric", "")).upper() in ("NP0", "NPO", "COG", "C0G"):
        return dict(specs, dielectric="C0G")
    return specs


def search(rows, query):
    specs = comparable(query["specs"])
    pn = query["pn"]
    if not (specs or pn):
        return []
    return [
        row
        for row in rows
        if (not pn or row["pn"] == pn)
        and specs.items() <= comparable(row.get("specs", {})).items()
    ]


def read(path=DB):
    return json.loads(path.read_text(encoding="utf-8-sig")) if path.exists() else []


def write(rows, path=DB):
    for row in rows:
        if "specs" in row:
            row["virtual"] = is_virtual(row["pn"])
    from integrity import save_json
    save_json(path, rows)


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(parse(" ".join(sys.argv[1:])), ensure_ascii=False, indent=2))
    else:
        from webapp import run

        run()
