"""Сборка чистого дистрибутива Windows."""

import argparse
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile

from b4pn.storage.release_data import BUNDLED_RULES, read_bundle

ROOT = Path(__file__).resolve().parent


def stage_sources(source, version):
    """Собрать исходники без рабочих данных и результатов прошлых сборок."""
    source.mkdir()
    for file in ("webapp.py", "B4COM-PN.spec", "index.html"):
        shutil.copy2(ROOT / file, source / file)
    for folder in ("b4pn", "static", "resources", "mpn_decoder", ".pack/excel"):
        shutil.copytree(ROOT / folder, source / folder,
                        ignore=shutil.ignore_patterns("__pycache__"))
    (source / "app_version.py").write_text(f'VERSION = "{version}"\n', encoding="utf-8")


def build_release(version, rules):
    name = f"B4COM-PN-{version}"
    dist = ROOT / "dist"
    release = dist / name
    archive = dist / f"{name}.zip"
    if release.exists() or archive.exists():
        raise FileExistsError(f"Выпуск {name} уже существует в {dist}")

    bundled_rules = read_bundle(rules)
    dist.mkdir(exist_ok=True)
    with TemporaryDirectory(prefix=".build-", dir=dist) as directory:
        staging = Path(directory)
        source = staging / "source"
        stage_sources(source, version)

        package = staging / name
        subprocess.run(
            [sys.executable, "-m", "PyInstaller", "--noconfirm",
             "--distpath", str(package), "B4COM-PN.spec"],
            cwd=source,
            check=True,
        )
        exe = f"{name}.exe"
        if not (package / exe).is_file():
            raise FileNotFoundError(package / exe)

        (package / BUNDLED_RULES).parent.mkdir(parents=True)
        (package / BUNDLED_RULES).write_text(
            json.dumps(bundled_rules, ensure_ascii=False, indent=2, allow_nan=False),
            encoding="utf-8",
        )
        guide = Path("Инструкция.txt")
        (package / guide).write_text(
            f"B4COM — Подбор PN {version}\n\n"
            f"Закройте программу, распакуйте архив поверх папки установки и запустите {exe}.\n"
            "Загрузите каталог из XLSX во вкладке «Управление базой».\n"
            "При открытии «Расшифровка MPN» программа добавит новые правила из "
            "data/decoders/release-rules.json и сохранит ваши правила и настройки.\n"
            "Для завершения работы закройте вкладки программы.\n",
            encoding="utf-8-sig",
        )
        staged_zip = staging / archive.name
        with ZipFile(staged_zip, "w", compression=ZIP_DEFLATED) as bundle:
            for file in (Path(exe), BUNDLED_RULES, guide):
                bundle.write(package / file, Path(name) / file)

        package.rename(release)
        try:
            staged_zip.rename(archive)
        except OSError:
            release.rename(package)
            raise
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", help="Версия выпуска, например 2.2.1")
    parser.add_argument("--rules", required=True, type=Path, help="Проверенная библиотека правил для распространения")
    args = parser.parse_args()
    version = args.version
    if not re.fullmatch(r"(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}", version):
        parser.error("Укажите версию из трёх чисел через точку, например 2.2.1.")
    if any(int(part) > 65535 for part in version.split(".")):
        parser.error("Каждая часть версии должна быть не больше 65535.")
    try:
        print(f"Готово: {build_release(version, args.rules)}")
    except (OSError, ValueError, subprocess.CalledProcessError) as error:
        parser.exit(1, f"Сборка не завершена: {error}\n")


if __name__ == "__main__":
    main()
