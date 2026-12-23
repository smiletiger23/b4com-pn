"""Команды обмена настройками, знаниями и снимками."""

from b4pn.domain.comparison import normalize_rules
from b4pn.domain.knowledge import normalized
from b4pn.knowledge.mappings import load_mappings
from b4pn.paths import sibling
from b4pn.storage.backups import backup, list_backups, restore
from b4pn.storage.catalog import index
from b4pn.storage.json_io import local, save_json
from b4pn.storage.json_io import read as read_json
from b4pn.storage.preferences import settings, weights


def transfer(path, data):
    action = data["action"]
    if action == "interface":
        if "options" in data:
            save_json(sibling(path, "interface.json"), data["options"])
        return local(path, "interface", {})
    if action == "backups":
        return list_backups(path)
    if action == "backup":
        return {"name": backup(path)}
    if action == "restore":
        return {"before": restore(path, data["name"])}
    if action == "export_db":
        return read_json(path)
    if action == "export_memory":
        return load_mappings(path)
    if action == "export_settings":
        rules, minimum = settings(path)
        return dict(
            ignored=rules,
            minimum=minimum,
            weights=weights(path),
            required=local(path, "required", {}),
            preference_policy=local(path, "preference_policy", {}),
        )

    raw = data["payload"]
    if not isinstance(raw, dict):
        raise ValueError("Ожидается объект JSON.")
    if action == "import_settings":
        rules = normalize_rules(raw["ignored"])
        if (
            type(raw["minimum"]) is not int
            or not 0 <= raw["minimum"] <= 100
            or not isinstance(raw["weights"], dict)
        ):
            raise ValueError("Некорректные настройки.")
        weights(path, raw["weights"], validate_only=True)
        from b4pn.domain.knowledge import preference_policy

        policy = preference_policy(raw["preference_policy"]) if "preference_policy" in raw else None
        backup(path)
        if policy is not None:
            save_json(sibling(path, "preference_policy.json"), policy)
        if "required" in raw:
            from b4pn.knowledge.service import manage

            manage(path, dict(action="dictionary", required=raw["required"]))
        weights(path, raw["weights"])
        settings(path, rules, raw["minimum"])
        return {}
    entries = load_mappings(path)
    codes = set(index(read_json(path)))
    conflicts = []
    by_key = {}
    for k in entries:
        by_key.setdefault(normalized(k), []).append(k)
    incoming = {}
    for name, item in raw.items():
        if not name.strip() or not isinstance(item, dict) or item.get("pn") not in codes:
            raise ValueError("Проверьте название и PN — " + name)
        if incoming.setdefault(normalized(name), item["pn"]) != item["pn"]:
            raise ValueError("В файле есть разные PN для одного названия — " + name)
        previous = by_key.get(normalized(name), [])
        if any(entries[k]["pn"] != item["pn"] for k in previous):
            conflicts.append(dict(name=name, old=[entries[k]["pn"] for k in previous], new=item["pn"]))
            if name not in data.get("replace", []):
                continue
            for k in previous:
                del entries[k]
        elif previous:
            continue
        entries[name] = dict(
            pn=item["pn"],
            source="manual",
            uses=max(0, int(item.get("uses", 0))),
            last=str(item.get("last", "")),
        )
        by_key[normalized(name)] = [name]
    if "replace" in data:
        backup(path)
        save_json(sibling(path, "mappings.json"), entries)
    return {"conflicts": conflicts, "count": len(entries)}
