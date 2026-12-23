"""Чтение и запись библиотеки правил MPN."""
import json
import re
import secrets
from pathlib import Path
from tempfile import NamedTemporaryFile

from .core import check, decode, text
from .schema import FIELDS_BY_KIND, LABELS, UNITS


def save_json(path, data):
    """Запись через соседний файл с очисткой и при ошибке сериализации."""
    with NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False,
                            mode="w", encoding="utf8") as stream:
        tmp = Path(stream.name)
        try:
            json.dump(data, stream, ensure_ascii=False, indent=2, allow_nan=False)
        except Exception:
            stream.close()
            tmp.unlink(missing_ok=True)
            raise
    try:
        tmp.replace(path)
    finally:
        tmp.unlink(missing_ok=True)


def process(file, data, *, match_candidates=None):
    rules = json.loads(file.read_text(encoding="utf-8-sig")) if file.exists() else {}
    op = data.get("op")
    if op == "list":
        return dict(rules=rules, fields=FIELDS_BY_KIND, labels=LABELS, units=UNITS)
    if op == "search":
        query = text(data.get("input"), 1000).upper()
        tokens = dict.fromkeys([query, *re.findall(r"[\w+./#-]+", query)])
        found = []
        for key, rule in rules.items():
            if not rule["enabled"] or data.get("id") and key != data["id"]:
                continue
            candidates_mpn = tokens
            if rule.get("mode") == "lookup":
                # Проверяем границы целого артикула и сохраняем значимые разделители.
                candidates_mpn = [code for code in rule["entries"] if code in query and
                                  re.search(r"(?<![\w./#+-])" + re.escape(code) + r"(?![\w./#+-])", query)]
            for token in candidates_mpn:
                result = decode(rule, token)
                if result:
                    found.append(dict(result, id=key, manufacturer=rule["manufacturer"], series=rule["series"]))
        return sorted(found, key=lambda item: (not item.get("lookup"), not item["complete"]))
    if op == "check":
        return check(data["rule"])
    key = data.get("id") or secrets.token_hex(12)
    current = rules.get(key)
    if data.get("id") and (not current or current["revision"] != data.get("revision")):
        raise ValueError("Правило изменилось. Обновите библиотеку.")
    if op in ("match", "delete") and not current:
        raise ValueError("Выберите правило из библиотеки.")
    if op == "match":
        result = decode(current, text(data["code"]))
        if not current["enabled"] or not result or not result["complete"]:
            raise ValueError("Для подбора нужен полный разбор активным правилом.")
        if match_candidates is None:
            raise ValueError("Подбор PN доступен в основном приложении.")
        return match_candidates(result["specs"], data["mode"])
    if op == "delete":
        del rules[key]
    elif op == "save":
        rule = data["rule"]
        checks = check(rule)
        if rule["enabled"] and any(c["errors"] for c in checks):
            raise ValueError("Исправьте ошибки примеров или сохраните правило выключенным.")
        if any(k != key and r.get("mode") == rule.get("mode") and (r["manufacturer"].casefold(), r["series"].casefold()) ==
               (rule["manufacturer"].casefold(), rule["series"].casefold()) for k,r in rules.items()):
            raise ValueError("Такое сочетание производителя и серии уже есть в библиотеке.")
        rules[key] = dict(rule, revision=secrets.token_hex(12))
    else:
        raise ValueError("Неизвестная операция.")
    save_json(file, rules)
    return {"id":key}
