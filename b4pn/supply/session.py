"""Сохранение и восстановление состояния подбора."""

from base64 import b64decode, b64encode
from collections import Counter
from datetime import datetime

from b4pn.knowledge.mappings import load_mappings
from b4pn.paths import sibling
from b4pn.storage.json_io import local, save_json


def snapshot(path, job, filename, result):
    session = dict(
        source=b64encode(job.source).decode(),
        filename=filename,
        column=job.column,
        virtual=job.virtual_only,
        real=job.real_only,
        version=job.catalog_version,
        catalog=str(path),
        ignored=job.ignored,
        mappings=job.mappings,
        config=job.config,
        token=job.token,
    )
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
        if (
            not job
            or job.token != data["token"]
            or not file.exists()
            or path.stat().st_mtime_ns != job.catalog_version
        ):
            raise ValueError("Поставка или база изменилась. Откройте поставку заново.")
        if not set(data["choices"]).issubset(job.review_names):
            raise ValueError("Неизвестная позиция поставки.")
        save_json(state_file, data)
        return {}
    session = local(path, "session")
    if not session:
        return {}
    if action == "session":
        return dict(
            filename=session["filename"],
            token=session["token"],
            stale=session.get("catalog", str(local_path or path)) != str(path)
            or not path.exists()
            or path.stat().st_mtime_ns != session["version"],
        )
    if data["token"] != session["token"]:
        raise ValueError("Сессия изменилась. Обновите страницу.")
    if action == "discard":
        file.unlink()
        state_file.unlink(missing_ok=True)
        server.job = None
        return {}
    if (
        session.get("catalog", str(local_path or path)) != str(path)
        or not path.exists()
        or path.stat().st_mtime_ns != session["version"]
    ):
        raise ValueError("База изменилась. Нужен новый подбор.")
    job, result = start(
        path, b64decode(session["source"]), session["column"], session["virtual"], session["real"], session
    )
    state = local(path, "progress", {})
    if state.get("token") != session["token"]:
        state = {}
    job.token = session["token"]
    server.job = job
    return dict(
        result,
        token=job.token,
        state=state,
        filename=session["filename"],
        column=job.column,
        virtual=job.virtual_only,
        real=job.real_only,
    )
