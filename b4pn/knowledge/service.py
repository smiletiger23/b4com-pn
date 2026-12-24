"""Команды базы знаний, группировка и выбор предпочтительных PN."""

from collections import Counter, defaultdict
from datetime import datetime

from b4pn import domain as pn
from b4pn.domain.knowledge import (
    Dictionary,
    pn_type,
    preferred_slots,
    signature,
)
from b4pn.paths import sibling
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json

from .corrections import correction
from .dictionary import config, dictionaries


def log(path, action, **details):
    file = sibling(path, "history.json")
    from app_version import VERSION

    save_json(
        file,
        [
            dict(
                date=datetime.now().isoformat(timespec="seconds"), action=action, version=VERSION, **details
            ),
            *read_json(file),
        ],
    )


def manage(path, data):
    action = data["action"]
    if action == "history":
        return read_json(sibling(path, "history.json"))
    cfg = config(path)
    if action == "dictionary":
        return dictionaries(path, data, cfg)
    if action in ("edit_info", "correct", "corrections"):
        return correction(path, data, cfg)

    dictionary = Dictionary(cfg)
    rows = [dictionary.enrich(pn.with_marking(r)) for r in read_json(path)]
    if action == "prefer":
        return prefer(path, data, cfg, rows)
    if action == "inspect":
        codes = set(data["codes"])
        return {
            r["pn"]: r.get("specs", {})
            for r in rows
            if (data["kind"] and r.get("specs", {}).get("kind") == data["kind"]) or r["pn"] in codes
        }
    if action == "analytics":
        return analytics(cfg, rows)
    raise ValueError("Неизвестная операция с базой знаний.")


def prefer(path, data, cfg, rows):
    selected = next((r for r in rows if r["pn"] == data["code"]), None)
    if not selected or not selected.get("specs"):
        raise ValueError("Обновите список групп.")
    key = signature(selected["specs"])
    if key != data.get("key", key):
        raise ValueError("Характеристики изменились. Откройте список заново.")
    members = sorted(r["pn"] for r in rows if signature(r.get("specs", {})) == key)
    if len(members) < 2:
        raise ValueError("Группа больше не содержит дублей.")
    file = sibling(path, "knowledge.json")
    if file.exists():
        groups = read_json(file)["groups"]
    else:
        # Сохраняем решения из прежнего preferred_pn.json вместе с составом групп.
        groups = {k: dict(preferred_by_type=v, members=[]) for k, v in cfg["preferred_pn"].items()}
        for row in rows:
            old_key = signature(row.get("specs", {}))
            if old_key in groups:
                groups[old_key]["members"].append(row["pn"])
    group = groups.get(key, {})
    slots = preferred_slots(group.get("preferred_by_type", group.get("preferred")))
    slot = pn_type(data["code"])
    if "previous" in data and slots.get(slot) != data["previous"]:
        raise ValueError("Выбор изменён в другой вкладке. Откройте список заново.")
    if data.get("remove"):
        slots.pop(slot, None)
    else:
        slots[slot] = data["code"]
    groups[key] = dict(
        members=members, preferred_by_type=slots, updated=datetime.now().isoformat(timespec="seconds")
    )
    save_json(file, dict(groups=groups))
    return {}


def analytics(cfg, rows):
    from b4pn.domain.schema import FIELDS, PRIMARY

    groups = defaultdict(list)
    stats = defaultdict(Counter)
    for row in rows:
        specs = row.get("specs", {})
        kind = specs.get("kind")
        groups["name", row["name"].strip().casefold()].append(row)
        if kind not in FIELDS:
            continue
        stats[kind]["total"] += 1
        stats[kind].update(k for k in FIELDS[kind] if specs.get(k))
        if specs.get(PRIMARY.get(kind)):
            groups["spec", signature(specs)].append(row)
            groups["maker", signature({k: v for k, v in specs.items() if k != "maker"})].append(row)
        if specs.get("marking"):
            groups["mark", specs["marking"]].append(row)
    result = []
    for (mode, key), items in groups.items():
        if len(items) < 2 or (mode == "maker" and len({r["specs"].get("maker") for r in items}) < 2):
            continue
        result.append(
            dict(
                mode=mode,
                key=key,
                kind=items[0].get("specs", {}).get("kind"),
                items=[[r["pn"], r["name"]] for r in items],
                preferred={
                    slot: code
                    for slot, code in cfg["preferred_pn"].get(key, {}).items()
                    if any(r["pn"] == code for r in items)
                }
                if mode == "spec"
                else {},
            )
        )
    return dict(groups=result, stats=stats, fields=FIELDS)
