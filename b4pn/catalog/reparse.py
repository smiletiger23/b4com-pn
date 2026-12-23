"""Предпросмотр и выборочное применение результатов разбора."""

import hashlib
import json
from functools import lru_cache

from b4pn import domain as pn
from b4pn.catalog.import_catalog import backup_catalog
from b4pn.domain import knowledge
from b4pn.domain.classification import classify
from b4pn.knowledge.dictionary import config as load_knowledge
from b4pn.paths import sibling
from b4pn.storage.catalog import index, reference
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json


def analyze(item, dictionary=None):
    return classify(
        item["name"], dictionary or knowledge.Dictionary(knowledge.DEFAULTS), existing=bool(item.get("specs"))
    )


@lru_cache(maxsize=1)
def _snapshot(path, version, review_version, dictionaries):
    dictionary = knowledge.Dictionary(load_knowledge(path))
    # Версии файлов входят в ключ кеша. Поиск и перелистывание не запускают парсер.
    groups = {
        key: []
        for key in ("total", "parsed", "partial", "possible", "unsupported", "errors", "empty", "missing")
    }
    for item in read_json(path):
        group, reason, specs = analyze(item, dictionary)
        saved = item.get("specs", {})
        if group in ("parsed", "partial") and specs != saved:
            reason += " · есть изменения"
        row = dict(pn=item["pn"], name=item["name"], reason=reason, specs=specs, saved=saved)
        if knowledge.has_correction(item, dictionary.corrections):
            row["reason"] += " · есть ручная правка"
        groups[group].append(row)
        groups["total"].append(row)
        if not saved:
            groups["empty"].append(row)
    if version is not None:
        for entry in read_json(sibling(path, "review.json")):
            if entry.get("reason") == "Нет PN":
                groups["missing"].append(
                    dict(
                        pn="",
                        row=entry["row"],
                        name=entry["name"],
                        reason="Нет PN в последней выгрузке",
                        specs={},
                        saved={},
                    )
                )
    return groups


def diagnostics(path, group="errors", query="", page=0):
    def version(file):
        return file.stat().st_mtime_ns if file.exists() else None

    groups = _snapshot(
        path,
        version(path),
        version(sibling(path, "review.json")),
        tuple(
            version(sibling(path, k + ".json"))
            for k in ("shortcuts", "manufacturers", "recognition", "corrections")
        ),
    )
    if group not in groups:
        raise ValueError("Неизвестная группа диагностики.")
    rows = groups[group]
    if query:
        term = query.casefold()
        rows = [
            r
            for r in rows
            if term in " ".join((r["pn"], str(r.get("row", "")), r["name"], r["reason"])).casefold()
        ]
    limit = 30
    page = max(0, min(page, (len(rows) - 1) // limit))
    return dict(
        counts={k: len(v) for k, v in groups.items()},
        count=len(rows),
        items=rows[page * limit : (page + 1) * limit],
        page=page,
        limit=limit,
        labels=pn.LABEL,
    )


def plan(path):
    rows = read_json(path)
    if not rows:
        raise ValueError("Сначала загрузите базу из Excel.")
    if index(rows) != index(read_json(reference(path))):
        raise ValueError("База отличается от контрольной копии. Проверьте целостность.")
    dictionary = knowledge.Dictionary(load_knowledge(path))
    changes = []
    errors = []
    for item in rows:
        code, name, old = item["pn"], item["name"], item.get("specs", {})
        group, reason, new = analyze(item, dictionary)
        if group in ("unsupported", "possible"):
            continue
        if group == "errors":
            errors.append({"pn": code, "name": name, "error": reason})
            continue
        if new != old:
            changes.append(
                {"pn": code, "name": name, "before": old, "after": new, "partial": group == "partial"}
            )
    digest = hashlib.sha256(json.dumps([rows, changes, errors], sort_keys=True).encode()).hexdigest()
    return rows, {
        "token": digest,
        "total": len(rows),
        "changes": changes,
        "errors": errors,
        "labels": pn.LABEL,
    }


def apply(path, token, codes):
    rows, preview = plan(path)
    if token != preview["token"]:
        raise ValueError("Результаты изменились. Повторите сравнение.")
    proposed = {x["pn"]: x["after"] for x in preview["changes"]}
    selected = set(codes)
    if not selected or not selected <= proposed.keys():
        raise ValueError("Выберите PN из списка изменений.")
    for item in rows:
        if item["pn"] in selected:
            item["specs"] = proposed[item["pn"]]
            item["virtual"] = pn.is_virtual(item["pn"])
    backup = backup_catalog(path)
    save_json(path, rows)
    try:
        save_json(reference(path), rows)
    except OSError:
        backup.replace(path)
        raise
    from b4pn.knowledge.service import log

    log(
        path,
        "Повторный разбор",
        codes=sorted(selected),
        backup=backup.name,
        changes=[x for x in preview["changes"] if x["pn"] in selected],
    )
    return {"updated": len(selected), "backup": backup.name}
