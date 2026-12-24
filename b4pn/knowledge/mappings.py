"""Решения оператора хранятся отдельно от обновляемого каталога."""

import json

from b4pn.domain import knowledge
from b4pn.domain.knowledge import conflict, memory_index, normalized
from b4pn.knowledge.dictionary import config as load_knowledge
from b4pn.paths import sibling
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json


def catalog_names(path):
    return {r["pn"]: r["name"] for r in read_json(path)}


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
        if not any(r["pn"] == code for r in read_json(path)):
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
        dictionary = knowledge.Dictionary(load_knowledge(path))
        catalog = {x["pn"]: dictionary.enrich(x) for x in read_json(path)}
        entries = load_mappings(path)
        lookup = memory_index(entries)
        return {
            "entries": [
                dict(
                    v,
                    name=k,
                    status="Конфликт названий"
                    if not lookup[normalized(k)]
                    else conflict(k, catalog.get(v["pn"])) or "Проверено",
                )
                for k, v in entries.items()
            ],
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
            if not any(r["pn"] == code for r in read_json(path)):
                raise ValueError("Выберите существующий PN из каталога.")
            if entry.get("pn") != code:
                entry = {"source": "manual"}
            entries[name] = {**entry, "pn": code}
        save_json(sibling(path, "mappings.json"), entries)
        return {"count": len(entries)}
