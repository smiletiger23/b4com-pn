"""Сверка каталога по PN. Порядок строк и ключей JSON несущественен."""
from b4pn.storage.data_paths import sibling

import json
from pathlib import Path
from tempfile import NamedTemporaryFile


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


def reference(path):
    return path.with_suffix(".reference.json")


def index(rows):
    result = {}
    for row in rows:
        code = row["pn"]
        if not code or code in result:
            raise ValueError(f"Ошибка контрольных данных. Пустой или повторяющийся PN {code!r}.")
        result[code] = row
    return result


def differences(old, new):
    return [
        {
            "pn": k,
            "fields": {
                field: {"before": old[k].get(field), "after": new[k].get(field)}
                for field in sorted(old[k].keys() | new[k].keys())
                if old[k].get(field) != new[k].get(field) or (field in old[k]) != (field in new[k])
            },
        }
        for k in sorted(old.keys() & new.keys())
        if old[k] != new[k]
    ]


class ImportWarning(ValueError):
    """Повторный запрос должен подтвердить именно показанную сверку."""
    def __init__(self, message, preview):
        super().__init__(message)
        self.preview = preview


def check(path, current, selected, raw_counts, confirmation=None):
    from hashlib import sha256
    ref = reference(path)
    active = index(current)
    base = index(json.loads(ref.read_text(encoding="utf-8-sig"))) if ref.exists() else active
    if ref.exists() and not base:
        raise ValueError("Пустая контрольная копия. Импорт остановлен.")
    damaged = differences(base, active)
    lost = sorted(base.keys() - active.keys()) if path.exists() else []
    old = {**active, **base}
    new = {x["pn"]: x for x in selected}
    duplicates = sorted(k for k in new.keys() | old.keys() if raw_counts[k] > 1)
    missing = sorted(old.keys() - new.keys())
    changed = differences(old, new)
    added = sorted(new.keys() - old.keys())
    unchanged = len(old) - len(missing) - len(changed)
    safe = bool(new) and not (duplicates or damaged or lost)
    preview = None
    if safe and (missing or changed):
        revision = sha256(json.dumps([old, new], sort_keys=True).encode()).hexdigest()
        preview = dict(token=revision, added=len(added), incoming=len(selected),
                       missing=[[k, old[k]["name"]] for k in missing],
                       changed=[[d["pn"], old[d["pn"]]["name"], new[d["pn"]]["name"]] for d in changed])
    ok = safe and (not preview or confirmation == preview["token"])
    report = sibling(path, "integrity_report.json")
    save_json(
        report,
        {
            "accepted": ok, "override": bool(ok and preview),
            "previous": len(old),
            "incoming": len(selected),
            "unchanged": unchanged,
            "added": added,
            "missing": missing,
            "changed": changed,
            "duplicates": duplicates,
            "local_missing": lost,
            "local_changed": damaged,
        },
    )
    if not ok:
        groups = [
            ("исчезли", missing),
            ("изменены", [x["pn"] for x in changed]),
            ("дубли", duplicates),
            ("отсутствуют в рабочей базе", lost),
            ("изменены в рабочей базе", [x["pn"] for x in damaged]),
        ]
        details = ". ".join(
            f"{label} — {len(ids)} (PN {', '.join(ids[:5])})" for label, ids in groups if ids
        )
        if preview:
            raise ImportWarning("Импорт остановлен. База не изменена. " + details, preview)
        raise ValueError(
            "Импорт остановлен. База не изменена. "
            + (details or "Нет компонентов")
            + ". Подробности в "
            + report.name
        )
    return {"removed": len(missing), "renamed": len(changed), "added": len(added), "unchanged": unchanged, "report": report.name}
