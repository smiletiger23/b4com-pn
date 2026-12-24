"""Чтение XLSX для импорта каталога и обработки поставок."""

import sys
from zipfile import ZipFile

from b4pn.paths import RESOURCE_ROOT

# Зависимости поставляются вместе с приложением, установка через pip не требуется.
sys.path.insert(0, str(RESOURCE_ROOT / "xlsx_lib.zip"))
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

__all__ = ["Alignment", "Font", "PatternFill", "Workbook", "load_workbook", "text", "workbook"]


def workbook(source, readonly=False):
    with ZipFile(source) as archive:
        if sum(i.file_size for i in archive.infolist()) > 200_000_000:
            raise ValueError("Слишком большой объём распакованных данных")
    return load_workbook(source, read_only=readonly, data_only=readonly)


def text(value):
    return "" if value is None else str(value).strip()
