"""Подключение общей папки и блокировка файлов на уровне ОС."""

import os
import time
from contextlib import contextmanager
from pathlib import Path

from b4pn.paths import GROUPS, LOCAL_CATALOG, migrate_decoders
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json


def config_file(local):
    return local.parent.parent / "preferences" / "storage.json"


def selected(local):
    config = read_json(config_file(local)) or {}
    return config.get("folder", "")


def catalog(local, folder):
    return Path(folder) / "data" / "catalog" / "components.json" if folder else local


@contextmanager
def local_files(local):
    token = LOCAL_CATALOG.set(local)
    try:
        yield
    finally:
        LOCAL_CATALOG.reset(token)


@contextmanager
def access(local, path, *, timeout=8):
    """Один запрос удерживает блокировку на всё чтение и запись общей базы."""
    if local is None or local == path:
        yield
        return
    with local_files(local):
        # Файл остаётся на месте. ОС освобождает блокировку после закрытия дескриптора.
        with (path.parent.parent / ".write.lock").open("a+b") as handle:
            if os.name == "nt":
                import msvcrt

                def lock():
                    handle.seek(0)
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                def lock():
                    fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)

            deadline = time.monotonic() + timeout
            while True:
                try:
                    lock()
                    break
                except OSError as exc:
                    if time.monotonic() >= deadline:
                        raise ValueError("Общая база занята или недоступна. Повторите операцию.") from exc
                    time.sleep(0.15)
            migrate_decoders(path.parent.parent)
            yield


def settings(local, data):
    if local is None:
        raise ValueError("Настройки хранилища доступны при обычном запуске программы.")
    if "browse" in data:
        root = Path(data["browse"].strip()) if data["browse"].strip() else local.parent.parent.parent
        if not root.is_absolute() or not root.is_dir():
            raise ValueError("Укажите полный путь к доступной папке.")
        return {
            "path": str(root),
            "parent": str(root.parent),
            "folders": sorted(p.name for p in root.iterdir() if p.is_dir()),
        }
    if "folder" not in data:
        return {"folder": selected(local)}
    folder = data["folder"].strip()
    if folder:
        candidate = Path(folder)
        if not candidate.is_absolute() or not candidate.is_dir():
            raise ValueError("Укажите полный путь к существующей общей папке.")
        root = candidate.resolve()
        local_root = local.parent.parent.parent.resolve()
        if root == local_root:
            folder = ""
        elif root == local_root / "data" or local_root / "data" in root.parents:
            raise ValueError("Выберите папку за пределами локальной папки data.")
        else:
            folder = str(root)
            path = catalog(local, folder)
            for group in GROUPS.keys() - {"preferences", "session"}:
                (path.parent.parent / group).mkdir(parents=True, exist_ok=True)
            with access(local, path):
                read_json(path)
    save_json(config_file(local), {"folder": folder})
    return {"folder": folder}
