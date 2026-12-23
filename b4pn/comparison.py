"""Правила сравнения и настройки, общие для поиска, поставки и MPN."""
from b4pn import parsing as pn
from b4pn.components import FIELDS, PRIMARY
from b4pn.storage import records
from b4pn.storage.data_paths import sibling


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


def settings(path, changes=None, minimum=None):
    """В старых файлах нет общего порога, только правила для отдельных типов."""
    from b4pn.storage.integrity import save_json

    file = sibling(path, "matching.json")
    stored = records.read(file) if file.exists() else {}
    if not isinstance(stored, dict):
        raise ValueError("Некорректный формат matching.json.")
    previous = stored.pop("min_similarity", pn.DEFAULT_SIMILARITY)
    threshold = previous if minimum is None else minimum
    if type(threshold) is not int or not 0 <= threshold <= 100:
        raise ValueError("Укажите целое число от 0 до 100.")
    rules = normalize_rules(stored if changes is None else changes)
    if changes is not None or minimum is not None:
        save_json(file, {**rules, "min_similarity": threshold})
    return rules, threshold


def preferences(path, changes=None):
    return settings(path, changes)[0]


def fits(specs, query, modes):
    """Пропускаем только пустые значения базы. Ноль является указанным значением."""
    specs = pn.comparable(specs)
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


def key(specs):
    kind = specs.get("kind")
    nominal = specs.get(PRIMARY.get(kind))
    if isinstance(nominal, str):
        return kind, nominal
    return (kind, nominal["value"]) if nominal and nominal.get("value") not in (None, "") else None


def weights(path, changes=None, validate_only=False):
    from b4pn.storage.integrity import save_json
    file = sibling(path, "weights.json")
    raw = changes if changes is not None else records.read(file) if file.exists() else {}
    defaults = dict(resistance=35, package=25, tolerance=15, power=10, tcr=10, maker=5)
    result = {}
    for kind, fields in FIELDS.items():
        result[kind] = {}
        for field in fields:
            value = raw.get(kind, {}).get(field, 35 if PRIMARY.get(kind) == field else defaults.get(field, 10))
            if type(value) != int or not 1 <= value <= 100:
                raise ValueError("Вес должен быть целым числом от 1 до 100.")
            result[kind][field] = value
    if changes is not None and not validate_only:
        save_json(file, result)
    return result


def compare_specs(query, actual, rules, weights_by_kind):
    """Полнота учитывает только заданные и включённые поля запроса."""
    kind = query.get("kind") or actual.get("kind")
    modes = rules.get(kind, {})
    fields = weights_by_kind.get(kind, {})
    if actual.get("kind") and actual["kind"] != kind:
        return 0, {"kind": actual["kind"]}
    actual = pn.comparable(actual)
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
