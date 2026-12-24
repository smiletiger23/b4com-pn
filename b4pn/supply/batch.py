"""Пакетный подбор и запись результатов в два дополнительных столбца Excel."""

import json
from collections import Counter

from b4pn import domain as pn
from b4pn.excel_io import Alignment, PatternFill, text, workbook
from b4pn.knowledge.mappings import load_mappings
from b4pn.paths import DB
from b4pn.supply.matching import SupplyMatcher

HEADERS = ("Подобранные PN", "Наименования из базы")
NAMES = (
    "название",
    "наименование",
    "наименование компонента",
    "название компонента",
    "наименование товара",
    "описание",
    "description",
    "name",
    "product name",
)


def locate(book, column=""):
    for sheet in book.worksheets:
        for row in sheet.iter_rows(max_row=min(30, sheet.max_row or 30)):
            cells = {text(c.value).casefold(): c for c in row if text(c.value)}
            if any(h.casefold() in cells for h in HEADERS):
                raise ValueError("Столбцы результата уже есть. Выберите исходный файл.")
            if column:
                if column.casefold() in cells:
                    c = cells[column.casefold()]
                    return sheet, c.row, c.column
            else:
                for name in NAMES:
                    if name in cells:
                        c = cells[name]
                        return sheet, c.row, c.column
    raise ValueError("Не найден столбец названия. Введите точный заголовок из таблицы.")


def write_headers(sheet, header, first):
    for offset, title in enumerate(HEADERS):
        cell = sheet.cell(header, first + offset, title)
        sheet.column_dimensions[cell.column_letter].width = (24, 92)[offset]


def write_result(sheet, row, first, name, hits, remembered):
    """Цвет зависит от окончательного выбора. PN и названия выводятся в одном порядке."""
    pn_cell = sheet.cell(row, first)
    if not hits:
        pn_cell.fill = PatternFill("solid", fgColor="FFFF6666")
        return "none"
    if len(hits) > 1:
        pn_cell.fill = PatternFill("solid", fgColor="FFFFA500")
    elif not pn.is_virtual(hits[0]["pn"]):
        pn_cell.fill = PatternFill("solid", fgColor="FFE6D9FF")
        # При совпадении признаков переносим жёлтую метку на название.
        if remembered:
            sheet.cell(row, first + 1).fill = PatternFill("solid", fgColor="FFFFFF00")
    elif remembered:
        pn_cell.fill = PatternFill("solid", fgColor="FFFFFF00")

    for offset, field in enumerate(("pn", "name")):
        value = "\n".join(" ".join(x[field].splitlines()) for x in hits)
        if len(value) > 32767:
            raise ValueError(f"Строка {row} превышает лимит Excel. Уточните наименование.")
        cell = sheet.cell(row, first + offset, value)
        # Исходные названия с ведущим знаком равенства остаются текстом.
        cell.data_type = "s"
        cell.alignment = Alignment(vertical="top", wrap_text=True)
    dim = sheet.row_dimensions[row]
    dim.height = max(dim.height or 15, min(405, 16 * len(hits) + 3))
    return "one" if len(hits) == 1 else "many"


def match_file(
    source,
    target,
    path=DB,
    column="",
    review=None,
    choices=None,
    virtual_only=False,
    mappings=None,
    ignored=None,
    real_only=False,
    config=None,
    progress=None,
    report=False,
):
    if mappings is None:
        mappings = load_mappings(path)
    matcher = SupplyMatcher(path, virtual_only, mappings, ignored, real_only, config)
    book = workbook(source)
    try:
        layout = json.loads(column[4:]) if column.startswith("@pn:") else {}
        if layout:
            sheet = book[layout["sheet"]]
            header, col = layout["header"], layout["col"]
            if any(text(c.value) in HEADERS for c in sheet[header]):
                raise ValueError("В листе уже есть результаты")
        else:
            sheet, header, col = locate(book, column.strip())
        if report:
            audit_row = 2
            audit = book.create_sheet("Отчёт о подборе")
            audit.append(["Строка", "Наименование", "PN", "Способ", "Полнота, %", "Предупреждение"])
            if review is None:
                review = {}
        first = sheet.max_column + 1
        stats = Counter(total=0, one=0, many=0, none=0, remembered=0)
        write_headers(sheet, header, first)
        for row in range(header + 1, sheet.max_row + 1):
            if progress:
                progress(row - header, sheet.max_row - header, "Подбор PN")
            name = text(sheet.cell(row, col).value)
            parts = [text(sheet.cell(row, layout[k]).value) for k in ("model", "maker") if layout.get(k)]
            name = " ".join(filter(None, [name, *parts]))
            if not name:
                continue
            stats["total"] += 1
            hits, remembered = matcher.resolve(name, row, review, choices)
            stats["remembered"] += int(remembered)
            status = write_result(sheet, row, first, name, hits, remembered)
            stats[status] += 1
            if review is not None and layout.get("qty"):
                review[name].setdefault("quantity", {})[row] = text(sheet.cell(row, layout["qty"]).value)
            if report:
                g = review[name]
                method = (
                    "Вручную"
                    if name in (choices or {})
                    else "Из памяти"
                    if remembered
                    else "Предпочтительный"
                    if g["preferred"]
                    else {"one": "Автоматически", "none": "Нет PN", "many": "Несколько"}[status]
                )
                if status == "one" and not remembered and name not in (choices or {}):
                    method = g["nameMatches"].get(hits[0]["pn"], method)
                warning = g["warning"]
                if remembered and (
                    (virtual_only and not pn.is_virtual(g["saved"]))
                    or (real_only and pn.is_virtual(g["saved"]))
                ):
                    warning += " Вне фильтра PN"
                audit.append(
                    [
                        row,
                        name,
                        ", ".join(x["pn"] for x in hits),
                        method,
                        g["scores"].get(hits[0]["pn"]) if len(hits) == 1 else None,
                        warning,
                    ]
                )
                for cell in audit[audit_row]:
                    if cell.data_type == "f":
                        cell.data_type = "s"
                audit_row += 1
        if progress:
            progress(0, None, "Подготовка XLSX")
        book.save(target)
        return dict(stats)
    finally:
        book.close()
