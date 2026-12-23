"""Единицы, подписи и поля сравнения. MPN допускает дополнительные поля."""

from decimal import Decimal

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
    "ppm": "ppm",
    "load_pf": "pF",
    "jitter_fs": "fs",
}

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
    "capacitance_tolerance": "Абсолютный допуск",
    "esr": "ESR",
    "tcr": "ТКС, ppm/°C",
    "current": "Ток",
    "frequency": "Частота",
    "impedance": "Импеданс",
    "dc_resistance": "Сопротивление постоянному току",
    "inductance": "Индуктивность",
    "ppm": "Отклонение частоты",
    "load_pf": "Ёмкость нагрузки",
    "jitter_fs": "Джиттер",
    "output": "Тип выхода",
    "osc_type": "Исполнение",
    "dimensions": "Размеры, мм",
    "fuse_type": "Вид предохранителя",
    "marking": "Маркировка",
    "contact_mix": "Силовые и сигнальные контакты",
    "mounting_code": "Обозначение монтажа",
    "gender": "Тип контакта",
    "interface": "Интерфейс / серия",
    "contacts": "Контакты",
    "rows": "Ряды",
    "pitch": "Шаг, мм",
    "mount": "Монтаж",
    "orientation": "Ориентация",
    "height": "Высота, мм",
    "ports": "Порты",
    "design": "Исполнение",
    "wavelength": "Длина волны, нм",
    "color": "Цвет",
    "diameter": "Диаметр, мм",
    "intensity": "Сила света, мкд",
    "channel": "Канал",
    "protection": "Напряжение ЭСР, кВ",
    "capacity_bits": "Объём памяти",
    "channels": "Число каналов",
    "package_alt": "Второй код корпуса",
}

MPN_UNITS_EXTRA = {
    "pitch": "mm",
    "height": "mm",
    "diameter": "mm",
    "wavelength": "nm",
    "intensity": "mcd",
    "protection": "kV",
}

MPN_LABELS_EXTRA = {
    "packaging": "Упаковка",
    "variant": "Исполнение",
    "internal_code": "Код внутренней конструкции",
    "product_code": "Код изделия",
    "asymmetric_tolerance": "Асимметричный допуск",
}

MPN_FIELDS_EXTRA = {
    "Резистор": ["packaging", "variant"],
    "Конденсатор": ["packaging", "variant", "height", "internal_code", "product_code"],
    "Дроссель": ["packaging", "variant"],
    "Ферритовая бусина": ["packaging", "variant"],
    "Предохранитель": ["packaging", "variant"],
    "Кварцевый генератор": ["packaging", "variant"],
    "Кварцевый резонатор": ["packaging", "variant"],
    "Диод": ["design", "voltage", "current", "power", "package", "protection", "packaging", "variant"],
    "Светодиод": [
        "color",
        "wavelength",
        "diameter",
        "intensity",
        "mount",
        "package",
        "voltage",
        "current",
        "packaging",
        "variant",
    ],
    "Разъём": [
        "interface",
        "contacts",
        "contact_mix",
        "rows",
        "pitch",
        "ports",
        "design",
        "mount",
        "mounting_code",
        "orientation",
        "height",
        "dimensions",
        "gender",
        "current",
        "voltage",
        "packaging",
        "variant",
    ],
    "Микросхема": ["design", "package", "current", "capacity_bits", "channels", "packaging", "variant"],
    "Транзистор": ["design", "channel", "voltage", "current", "power", "package", "packaging", "variant"],
}

MPN_UNITS = {**UNITS, **MPN_UNITS_EXTRA}
MPN_LABELS = {**LABEL, **MPN_LABELS_EXTRA}
FIELDS_BY_KIND = {k: fields + MPN_FIELDS_EXTRA.get(k, []) for k, fields in FIELDS.items()}


def number(value, factor=1):
    n = Decimal(value.replace(",", ".")) * factor
    return format(n.normalize(), "f")


def is_virtual(pn):
    return pn.strip().startswith(("24", "29"))


def comparable(specs):
    """Старые выгрузки могут содержать NP0 вместо нормализованного C0G."""
    if str(specs.get("dielectric", "")).upper() in ("NP0", "NPO", "COG", "C0G"):
        return dict(specs, dielectric="C0G")
    return specs
