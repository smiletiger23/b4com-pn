"""Подключение правил из дистрибутива к пользовательской библиотеке."""

import json
from copy import deepcopy
from pathlib import Path

from b4pn.domain import check
from b4pn.storage.json_io import save_json

BUNDLED_RULES = Path("data/decoders/release-rules.json")


def read_object(path):
    with path.open(encoding="utf-8-sig") as stream:
        value = json.load(stream)
    if not isinstance(value, dict):
        raise ValueError(f"{path.name}: ожидается объект JSON.")
    return value


def identity(rule):
    return (
        rule.get("mode") or "segments",
        rule["manufacturer"].strip().casefold(),
        rule["series"].strip().casefold(),
    )


def read_bundle(path):
    rules = read_object(path)
    seen = set()
    for key, rule in rules.items():
        if (
            not key
            or not isinstance(rule, dict)
            or not isinstance(rule.get("revision"), str)
            or not rule["revision"]
        ):
            raise ValueError(f"{path.name}: правило должно иметь ID и ревизию библиотеки.")
        checks = check(deepcopy(rule))
        if rule["enabled"] and any(case["errors"] for case in checks):
            raise ValueError(f"{path.name}: активное правило {key} не прошло проверку примеров.")
        signature = identity(rule)
        if signature in seen:
            raise ValueError(f"{path.name}: серия правила {key} повторяется.")
        seen.add(signature)
    return rules


def merge_rules(bundle, library):
    """Добавить новые правила один раз, сохраняя совпадения и удаления пользователя."""
    if not bundle.is_file():
        return
    ledger = library.with_name("release-rules-applied.json")
    applied = set(read_object(ledger)) if ledger.exists() else set()
    # Сначала проверяем входной файл целиком. До этого пользовательские файлы не меняются.
    incoming = {key: rule for key, rule in read_bundle(bundle).items() if key not in applied}
    if not incoming:
        return
    rules = read_object(library) if library.exists() else {}
    signatures = {identity(rule) for rule in rules.values()}
    changed = False
    for key, rule in incoming.items():
        signature = identity(rule)
        if key not in rules and signature not in signatures:
            rules[key] = rule
            signatures.add(signature)
            changed = True
    if changed:
        save_json(library, rules)
    save_json(ledger, dict.fromkeys(sorted(applied | incoming.keys()), True))
