"""Решения оператора хранятся отдельно от обновляемого каталога."""
from b4pn.storage.data_paths import sibling

import json
import re


def normalized(name):
    # Не смешиваем префиксы м/М и не отбрасываем суффиксы моделей.
    name = re.sub(r"(?<=\d),(?=\d)", ".", name)
    name = " ".join(name.split())
    return "".join(c if c in "mMмМ" and name[:i].rstrip()[-1:].isdigit() else c.casefold()
                   for i, c in enumerate(name))


def memory_index(entries):
    index = {}
    for name, entry in entries.items():
        key = normalized(name)
        previous = index.setdefault(key, name)
        if previous and entries[previous]["pn"] != entry["pn"]:
            index[key] = None
    return index


def conflict(name, item):
    from b4pn.supply.matching import query_specs, FIELDS
    if not item:
        return "PN отсутствует"
    try:
        q = query_specs(name)
    except ValueError:
        return "Ошибка разбора"
    actual = pn.comparable(item.get("specs", {}))
    kind = q.get("kind") or actual.get("kind")
    fields = ["kind", *FIELDS.get(kind, [])]
    different = [pn.LABEL.get(k,k) for k in fields if q.get(k) and actual.get(k) and q[k] != actual[k]]
    if different:
        return "Расхождение — " + ", ".join(different)
    return "" if any(q.get(k) and actual.get(k) for k in fields[1:]) else "Недостаточно данных для сверки"


from b4pn import parsing as pn
from b4pn.storage import records
from b4pn.storage.integrity import save_json


def catalog_names(path):
    return {r["pn"]: r["name"] for r in records.read(path)}


def load_mappings(path):
    file = sibling(path, "mappings.json")
    data = json.loads(file.read_text(encoding="utf-8-sig")) if file.exists() else {}
    if not isinstance(data, dict) or not all(
        isinstance(v, dict) and isinstance(v.get("pn"), str) for v in data.values()
    ):
        raise ValueError("Проверьте формат mappings.json")
    return data


def remember(path, name, code):
    data = load_mappings(path)
    if code:
        if not any(r["pn"] == code for r in records.read(path)):
            raise ValueError("PN отсутствует в базе")
        if data.get(name, {}).get("pn") != code:
            data[name] = {"pn": code, "source": "manual"}
    else:
        data.pop(name, None)
    save_json(sibling(path, "mappings.json"), data)


def manage(data, path):
    """Для изменения решения проверяем, что его не заменили в другой вкладке."""
    action = data["action"]
    if action == "list_mappings":
        from b4pn.knowledge import features
        dictionary=features.Dictionary(features.config(path))
        catalog = {x["pn"]: dictionary.enrich(x) for x in records.read(path)}
        entries = load_mappings(path)
        lookup = memory_index(entries)
        return {
            "entries": [dict(v, name=k, status="Конфликт названий" if not lookup[normalized(k)]
                             else conflict(k, catalog.get(v["pn"])) or "Проверено") for k,v in entries.items()],
            "catalog": catalog_names(path),
        }
    if action in ("create_mapping", "edit_mapping", "delete_mapping"):
        entries = load_mappings(path)
        old = data.get("original")
        creating = action == "create_mapping"
        if not creating and (old not in entries or entries[old]["pn"] != data.get("previous")):
            raise ValueError("Решение уже изменилось. Обновите список.")
        entry = {"source": "manual"} if creating else entries.pop(old)
        if action != "delete_mapping":
            name = data.get("name", "").strip()
            code = data.get("pn", "").strip()
            if not name or name in entries:
                raise ValueError("Название пустое или для него уже есть решение.")
            if not any(r["pn"] == code for r in records.read(path)):
                raise ValueError("Выберите существующий PN из каталога.")
            if entry.get("pn") != code:
                entry = {"source": "manual"}
            entries[name] = {**entry, "pn": code}
        save_json(sibling(path, "mappings.json"), entries)
        return {"count": len(entries)}
