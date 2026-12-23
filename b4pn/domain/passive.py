"""Разбор номиналов, единиц, пассивных компонентов и кварцев."""

import re
from decimal import Decimal

from .schema import LABEL, number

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

OHMS = r"(\d+)([RKКMМ])(\d+)(?:OHMS?|ОМ|Ω)?|" + NUM + r"(?:\s*(MILLI|[KКMМ]?)(?:OHMS?|ОМ|Ω)|([RKКМM]))"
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
                value = number(m[4], Decimal(".001") if m[5] == "MILLI" else RES[m[5] or m[6] or ""])
            self.put(field(m) if callable(field) else field, value)
            return " "

        self.rest = re.sub(token(OHMS), replace, self.rest)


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


def parse_quartz(ctx):
    k = ctx.fields["kind"]
    if k == "Кварцевый генератор":
        ctx.consume("TCXO|VCXO|OCXO|VCTCXO", "osc_type")
        ctx.consume(OSC, "kind", lambda m: k)
        ctx.consume(OUTPUT, "output")
        ctx.consume(NUM + r"\s*(P|F)S", "jitter_fs", lambda m: number(m[1], 1000 if m[2] == "P" else 1))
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
    consume(r"(?:±|\+/?-)\s*" + NUM + r"\s*[PП][FФ]", "capacitance_tolerance", lambda m: number(m[1]))
    consume(NUM + r"\s*(МК|[PПNНUΜMМ]?)[FФ]", "capacitance", lambda m: number(m[1], CAP[m[2]]))
    consume(r"(\d+)([PNU])(\d+)", "capacitance", lambda m: number(m[1] + "." + m[3], CAP[m[2]]))
    consume(DIE, "dielectric", lambda m: "C0G" if m[0].startswith(("C", "NP")) else m[0])

    def esr(m):
        if m[5] != "MILLI" and not re.search(r"\bEDLC\b", ctx.rest):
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
    ctx.ohms(lambda m: "dc_resistance" if m[5] == "MILLI" or "impedance" in ctx.fields else "impedance")


def parse_fuse(ctx):
    ctx.consume(FUSE, "kind", lambda m: "Предохранитель")
    ctx.consume("САМОВОССТАНАВЛИВАЮЩИЙСЯ|RESETTABLE", "fuse_type", lambda m: "Самовосстанавливающийся")
    ctx.ohms("resistance")
