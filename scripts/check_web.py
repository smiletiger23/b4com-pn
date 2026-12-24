"""Запуск сценария Edge на временной копии каталога без рабочих решений."""

import shutil
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

from b4pn.excel_io import Workbook, load_workbook
from b4pn.paths import DB
from b4pn.storage.catalog import reference
from b4pn.web import server as webapp


def run(source=None):
    source = source or DB
    if not source.is_file():
        raise SystemExit("Укажите путь к тестовому components.json.")
    with tempfile.TemporaryDirectory() as folder:
        db = Path(folder) / "components.json"
        shutil.copyfile(source, db)
        shutil.copyfile(db, reference(db))
        book = Workbook()
        for title in ("Название", "3300PF 10% 25V X7R 0402 MURATA", "???", "???"):
            book.active.append([title])
        book.save(db.parent / "in.xlsx")
        replacement = Workbook()
        replacement.active.append(["Внутренний артикул", "Название"])
        for code in ["293233", "240001", "220001"]:
            replacement.active.append([code, "Резистор 4K7 1% 0402" + (" YAGEO" if code == "293233" else "")])
        replacement.save(db.parent / "replacement.xlsx")
        with webapp.server(path=db) as http:
            worker = threading.Thread(target=http.serve_forever, daemon=True)
            worker.start()
            try:
                subprocess.run(
                    [
                        "node",
                        Path(__file__).resolve().parents[1] / "tests" / "test_web.cjs",
                        http.url,
                        folder,
                    ],
                    check=True,
                )
            finally:
                http.shutdown()
                worker.join()
        if (db.parent / "plan.xlsx").exists():
            plan = load_workbook(db.parent / "plan.xlsx").active
            assert list(plan.values)[1:] == [("240001", "293233")]
        for name in ("out.xlsx", "again.xlsx"):
            sheet = load_workbook(db.parent / name).active
            assert [sheet.cell(i, 2).value for i in (2, 3, 4)] == ["293233", "222141", "222141"]
            # Жёлтый цвет нужен только для повторной подстановки по памяти.
            assert sheet["B3"].fill.fgColor.rgb == "FFE6D9FF"
            assert (sheet["C3"].fill.fgColor.rgb == "FFFFFF00") == (name == "again.xlsx")


if __name__ == "__main__":
    run(Path(sys.argv[1]) if len(sys.argv) > 1 else None)
