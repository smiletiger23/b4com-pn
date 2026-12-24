"""Словари, дополнение характеристик и загрузка пользовательских настроек."""

from b4pn.domain.knowledge import (
    DEFAULTS,
    preference_policy,
    preferred_slots,
)
from b4pn.paths import sibling
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json


def config(path):
    cfg = {}
    for key, default in DEFAULTS.items():
        source = sibling(path, key + ".json")
        cfg[key] = read_json(source) if source.exists() else default.copy()
    file = sibling(path, "knowledge.json")
    if file.exists():
        cfg["preferred_pn"] = {
            key: group.get("preferred_by_type", group.get("preferred"))
            for key, group in read_json(file)["groups"].items()
        }
    cfg["preferred_pn"] = {key: preferred_slots(value) for key, value in cfg["preferred_pn"].items()}
    cfg["preference_policy"] = preference_policy(cfg["preference_policy"])
    return cfg


DICTIONARIES = ("manufacturers", "shortcuts", "required", "recognition")


def dictionaries(path, data, cfg):
    """Сначала проверяем все словари, затем записываем изменения."""
    from b4pn.domain.schema import FIELDS

    for key in DICTIONARIES:
        if key not in data:
            continue
        entries = data[key]
        seen = set()
        if not isinstance(entries, dict):
            raise ValueError("Ожидается словарь")
        for k, words in entries.items():
            if key == "recognition":
                if (
                    not k.strip()
                    or not isinstance(words, str)
                    or not words.strip()
                    or max(len(k), len(words)) > 150
                ):
                    raise ValueError("Укажите исходное выражение и замену до 150 символов.")
                continue
            if (
                not isinstance(words, list)
                or not k.strip()
                or any(not isinstance(w, str) or not w.strip() for w in words)
            ):
                raise ValueError("Проверьте список обозначений")
            if key != "manufacturers" and k not in FIELDS:
                raise ValueError("Неизвестный тип " + k)
            if key == "required":
                if set(words) - set(FIELDS[k]):
                    raise ValueError("Неизвестная характеристика")
            else:
                for w in [k, *words]:
                    if w.upper() in seen:
                        raise ValueError("Повтор обозначения " + w)
                    seen.add(w.upper())
        cfg[key] = entries
    for key in DICTIONARIES:
        if key in data:
            save_json(sibling(path, key + ".json"), cfg[key])
    return {k: cfg[k] for k in DICTIONARIES}
