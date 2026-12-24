"""Правила сравнения и настройки, общие для поиска, поставки и MPN."""

from b4pn import domain as pn
from b4pn.domain.comparison import normalize_rules, normalize_weights
from b4pn.paths import sibling
from b4pn.storage.json_io import read as read_json


def settings(path, changes=None, minimum=None):
    """В старых файлах нет общего порога, только правила для отдельных типов."""
    from b4pn.storage.json_io import save_json

    file = sibling(path, "matching.json")
    stored = read_json(file) if file.exists() else {}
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


def weights(path, changes=None, validate_only=False):
    from b4pn.storage.json_io import save_json

    file = sibling(path, "weights.json")
    raw = changes if changes is not None else read_json(file) if file.exists() else {}
    result = normalize_weights(raw)
    if changes is not None and not validate_only:
        save_json(file, result)
    return result
