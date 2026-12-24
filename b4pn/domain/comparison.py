"""Сравнение характеристик с явными правилами и весами."""

import re

from .schema import FIELDS, PRIMARY, comparable

DEFAULT_MODE = "missing"


def normalize_rules(rules):
    result = {}
    if not isinstance(rules, dict):
        raise ValueError("Некорректные настройки подбора.")
    for kind, modes in rules.items():
        if kind not in FIELDS:
            raise ValueError("Неизвестный тип компонента.")
        # В 1.1 хранились списки полностью исключённых полей.
        if isinstance(modes, list):
            modes = {key: "ignore" for key in modes if key in FIELDS[kind]}
        if not isinstance(modes, dict) or any(
            key not in FIELDS[kind] or mode not in ("ignore", "missing", "strict")
            for key, mode in modes.items()
        ):
            raise ValueError("Некорректные настройки подбора.")
        result[kind] = {k: v for k, v in modes.items() if v != DEFAULT_MODE}
    return result


def fits(specs, query, modes):
    """Пропускаем только пустые значения базы. Ноль является указанным значением."""
    specs = comparable(specs)
    compared = False
    for field, wanted in query.items():
        actual = specs.get(field)
        if isinstance(actual, dict):
            value = actual.get("value")
        else:
            value = actual
        if modes.get(field, DEFAULT_MODE) == "missing" and value in (None, ""):
            continue
        if actual != wanted:
            return False
        compared = True
    return compared


def compare_specs(query, actual, rules, weights_by_kind):
    """Полнота учитывает только заданные и включённые поля запроса."""
    kind = query.get("kind") or actual.get("kind")
    modes = rules.get(kind, {})
    fields = weights_by_kind.get(kind, {})
    if actual.get("kind") and actual["kind"] != kind:
        return 0, {"kind": actual["kind"]}
    actual = comparable(actual)
    total = matched = 0
    differences = {}
    for field, weight in fields.items():
        if field not in query or modes.get(field) == "ignore":
            continue
        total += weight
        if actual.get(field) == query[field]:
            matched += weight
        else:
            differences[field] = actual.get(field)
    return (round(100 * matched / total) if total else None), differences


def normalize_weights(raw):
    defaults = dict(resistance=35, package=25, tolerance=15, power=10, tcr=10, maker=5)
    result = {}
    for kind, fields in FIELDS.items():
        result[kind] = {}
        for field in fields:
            value = raw.get(kind, {}).get(
                field, 35 if PRIMARY.get(kind) == field else defaults.get(field, 10)
            )
            if type(value) is not int or not 1 <= value <= 100:
                raise ValueError("Вес должен быть целым числом от 1 до 100.")
            result[kind][field] = value
    return result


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
