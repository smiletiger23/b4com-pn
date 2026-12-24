"""Применение переданных словарей, ручных решений и предпочтений без файлов."""

import json
import re

from .schema import LABEL, comparable, is_virtual

DEFAULTS = {
    "manufacturers": {
        "TI": ["Texas Instruments", "Texas Instruments Inc"],
        "ONSEMI": ["ON Semiconductor", "ON-SEMI"],
        "ST": ["STMicroelectronics"],
        "MURATA": ["Murata Manufacturing"],
        "YAGEO": ["Yageo Corp"],
        "NXP": ["NXP Semiconductors"],
    },
    "shortcuts": {
        "Резистор": ["RESIST", "R-SMD"],
        "Конденсатор": ["MLCC", "CER CAP"],
        "Ферритовая бусина": ["FERRITE BEAD", "FB"],
        "Кварцевый резонатор": ["XTAL", "CRYSTAL"],
        "Кварцевый генератор": ["OSC", "XO"],
        "Разъём": ["CONN", "CONNECTOR"],
        "Диод": ["DIO", "DIODE"],
    },
    "required": {},
    "preferred_pn": {},
    "preference_policy": {},
    "corrections": {},
    "recognition": {},
}


def pn_type(code):
    return "virtual" if is_virtual(code) else "real"


def preferred_slots(value):
    if isinstance(value, dict):
        return {key: value[key] for key in ("virtual", "real") if value.get(key)}
    return {pn_type(value): value} if value else {}


def preference_policy(raw):
    defaults = {"all": "both", "virtual": "virtual", "real": "real"}
    options = {
        "all": ("both", "virtual", "real", "off"),
        "virtual": ("virtual", "off"),
        "real": ("real", "off"),
    }
    if not isinstance(raw, dict) or any(k not in options or v not in options[k] for k, v in raw.items()):
        raise ValueError("Некорректные настройки предпочтительных PN.")
    return {**defaults, **raw}


def has_correction(row, entries):
    # При изменении названия старую правку сохраняем, но не подменяем ею новый разбор.
    entry = entries.get(row["pn"])
    return bool(entry and entry.get("name", row["name"]) == row["name"])


class Dictionary:
    def __init__(self, cfg):
        self.corrections = cfg.get("corrections", {})
        self.rules = cfg.get("recognition", {})
        self.rx = (
            re.compile(
                r"(?<!\w)(?:"
                + "|".join(map(re.escape, sorted(self.rules, key=len, reverse=True)))
                + r")(?!\w)"
            )
            if self.rules
            else None
        )
        self.patterns = []
        for key in ("shortcuts", "manufacturers"):
            lookup = {word.upper(): k for k, words in cfg[key].items() for word in [k, *words]}
            pattern = "|".join(map(re.escape, sorted(lookup, key=len, reverse=True))) or "(?!)"
            self.patterns.append(
                (
                    re.compile(
                        (r"^\s*" if key == "shortcuts" else r"(?<![\w/-])") + "(" + pattern + r")(?!\w)", re.I
                    ),
                    lookup,
                )
            )

    def translate(self, name):
        if self.rx:
            name = self.rx.sub(lambda m: self.rules[m[0]], name)
        (rx, words), (makers, aliases) = self.patterns
        name = rx.sub(lambda m: words[m[1].upper()], name, count=1)
        match = makers.search(name)
        return makers.sub(" ", name).strip(), aliases[match[1].upper()] if match else None

    def enrich(self, row):
        if has_correction(row, self.corrections):
            return dict(row, specs=self.corrections[row["pn"]]["specs"], corrected=True)
        clean, maker = self.translate(row["name"])
        specs = dict(comparable(row.get("specs", {})))
        if maker and specs.get("kind"):
            specs["maker"] = maker
        return dict(row, specs=specs) if specs else row


def signature(specs):
    return json.dumps(comparable(specs), sort_keys=True, ensure_ascii=False)


def normalized(name):
    # Не смешиваем префиксы м/М и не отбрасываем суффиксы моделей.
    name = re.sub(r"(?<=\d),(?=\d)", ".", name)
    name = " ".join(name.split())
    return "".join(
        c if c in "mMмМ" and name[:i].rstrip()[-1:].isdigit() else c.casefold() for i, c in enumerate(name)
    )


def memory_index(entries):
    index = {}
    for name, entry in entries.items():
        key = normalized(name)
        previous = index.setdefault(key, name)
        if previous and entries[previous]["pn"] != entry["pn"]:
            index[key] = None
    return index


def conflict(name, item):
    from .classification import query_specs
    from .schema import FIELDS

    if not item:
        return "PN отсутствует"
    try:
        q = query_specs(name)
    except ValueError:
        return "Ошибка разбора"
    actual = comparable(item.get("specs", {}))
    kind = q.get("kind") or actual.get("kind")
    fields = ["kind", *FIELDS.get(kind, [])]
    different = [LABEL.get(k, k) for k in fields if q.get(k) and actual.get(k) and q[k] != actual[k]]
    if different:
        return "Расхождение — " + ", ".join(different)
    return "" if any(q.get(k) and actual.get(k) for k in fields[1:]) else "Недостаточно данных для сверки"
