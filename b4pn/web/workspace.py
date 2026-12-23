"""Операции с локальными снимками и перенос пользовательских данных."""
from b4pn.storage.data_paths import sibling

from b4pn.storage.backups import backup, list_backups, restore
from datetime import datetime
from collections import Counter
from base64 import b64encode, b64decode

from b4pn.storage import records
from b4pn.storage.integrity import save_json, index
from b4pn.knowledge.mappings import load_mappings, normalized
from b4pn.supply.matching import weights, settings, normalize_rules


def local(path, name, default=None):
    file = sibling(path, name + ".json")
    return records.read(file) if file.exists() else default


def snapshot(path, job, filename, result):
    session = dict(source=b64encode(job.source).decode(), filename=filename,
                   column=job.column, virtual=job.virtual_only, real=job.real_only,
                   version=job.catalog_version, catalog=str(path), ignored=job.ignored, mappings=job.mappings,
                   config=job.config, token=job.token)
    save_json(sibling(path, "session.json"), session)
    counts = Counter()
    for group in result["groups"]:
        if group["saved"]:
            counts[group["source"]] += len(group["rows"])
    if counts:
        entries = load_mappings(path)
        for name, count in counts.items():
            if name not in entries:
                continue
            entry = entries[name]
            entry.update(uses=entry.get("uses", 0) + count, last=datetime.now().isoformat(timespec="minutes"))
        save_json(sibling(path, "mappings.json"), entries)


def session_api(server, data, start):
    action = data["action"]
    local_path = getattr(server, "local_path", None)
    path = (local_path or server.path) if action == "discard" else server.path
    state_file = sibling(path, "progress.json")
    file = sibling(path, "session.json")
    if action == "progress":
        job = getattr(server, "job", None)
        if not job or job.token != data["token"] or not file.exists() or path.stat().st_mtime_ns != job.catalog_version:
            raise ValueError("Поставка или база изменилась. Откройте поставку заново.")
        if not set(data["choices"]).issubset(job.review_names):
            raise ValueError("Неизвестная позиция поставки.")
        save_json(state_file, data)
        return {}
    session = local(path, "session")
    if not session:
        return {}
    if action == "session":
        return dict(filename=session["filename"], token=session["token"],
                    stale=session.get("catalog", str(local_path or path)) != str(path) or not path.exists() or path.stat().st_mtime_ns != session["version"])
    if data["token"] != session["token"]:
        raise ValueError("Сессия изменилась. Обновите страницу.")
    if action == "discard":
        file.unlink()
        state_file.unlink(missing_ok=True)
        server.job = None
        return {}
    if (session.get("catalog", str(local_path or path)) != str(path)
            or not path.exists() or path.stat().st_mtime_ns != session["version"]):
        raise ValueError("База изменилась. Нужен новый подбор.")
    job, result = start(path, b64decode(session["source"]), session["column"],
                        session["virtual"], session["real"], session)
    state = local(path, "progress", {})
    if state.get("token") != session["token"]:
        state = {}
    job.token = session["token"]
    server.job = job
    return dict(result, token=job.token, state=state, filename=session["filename"],
                column=job.column, virtual=job.virtual_only, real=job.real_only)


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
        return records.read(path)
    if action == "export_memory":
        return load_mappings(path)
    if action == "export_settings":
        rules, minimum = settings(path)
        return dict(ignored=rules, minimum=minimum, weights=weights(path), required=local(path,"required",{}), preference_policy=local(path,"preference_policy",{}))

    raw = data["payload"]
    if not isinstance(raw, dict):
        raise ValueError("Ожидается объект JSON.")
    if action == "import_settings":
        rules = normalize_rules(raw["ignored"])
        if type(raw["minimum"]) != int or not 0 <= raw["minimum"] <= 100 or not isinstance(raw["weights"], dict):
            raise ValueError("Некорректные настройки.")
        weights(path, raw["weights"], validate_only=True)
        from b4pn.knowledge.features import preference_policy
        policy = preference_policy(raw["preference_policy"]) if "preference_policy" in raw else None
        backup(path)
        if policy is not None:
            save_json(sibling(path,"preference_policy.json"),policy)
        if "required" in raw:
            from b4pn.knowledge.features import manage
            manage(path,dict(action="dictionary",required=raw["required"]))
        weights(path, raw["weights"])
        settings(path, rules, raw["minimum"])
        return {}
    entries = load_mappings(path)
    codes = set(index(records.read(path)))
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
        entries[name] = dict(pn=item["pn"], source="manual", uses=max(0, int(item.get("uses", 0))), last=str(item.get("last","")))
        by_key[normalized(name)] = [name]
    if "replace" in data:
        backup(path)
        save_json(sibling(path, "mappings.json"), entries)
    return {"conflicts": conflicts, "count": len(entries)}
