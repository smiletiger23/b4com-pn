"""Поиск по каталогу, фильтры, сортировка и постраничная выдача."""

from collections import Counter
from decimal import Decimal, InvalidOperation

from b4pn import domain as pn
from b4pn.domain.knowledge import has_correction
from b4pn.domain.schema import FIELDS
from b4pn.paths import sibling
from b4pn.storage.catalog import aliases
from b4pn.storage.json_io import read as read_json
from b4pn.storage.preferences import settings

LIMIT = 40


def catalog_value(row, field):
    """Одинаковое представление для списка значений и столбца каталога."""
    value = pn.comparable(row.get("specs", {})).get(field)
    if isinstance(value, dict):
        raw = value.get("value")
        return "" if raw in (None, "") else f"{raw} {value.get('unit', '')}".strip()
    return "" if value is None else str(value).strip()


def numeric(value):
    try:
        n = Decimal(value.split()[0].replace(",", "."))
        return n if n.is_finite() else None
    except (InvalidOperation, IndexError):
        return None


def matches(value, selected):
    if isinstance(selected, str):
        return bool(value) if not selected else selected == "=" + value
    op = selected["op"]
    arg = selected.get("arg", "")
    if op == "empty":
        return not value
    if op == "set":
        return bool(value)
    if not value:
        return False
    if op == "in":
        return not arg or value in arg
    if op == "contains":
        return arg.casefold() in value.casefold()
    if op == "!=":
        return value != arg
    a, b = numeric(value), numeric(arg)
    if a is None or b is None:
        return False
    if op == "range":
        c = numeric(selected.get("end", ""))
        return c is not None and b <= a <= c
    return {">": a > b, "<": a < b, ">=": a >= b, "<=": a <= b}.get(op, False)


def search_by_pn(rows, code: str):
    """Сравниваем строки целиком, сохраняя ведущие нули."""
    return [row for row in rows if row["pn"] == code]


def search_by_marking(rows, model, family, minimum):
    ranked = pn.Markings(rows).find(model, family, limit=len(rows), minimum=minimum)
    return [dict(row, similarity=score) for score, row in ranked]


def search_page(data, path, query):
    """Цифры ищем по PN и маркировке, остальные запросы разбираем как описание."""
    query = query.strip()
    numeric_query = query.isdecimal()
    catalog = read_json(path)
    total = len(catalog)
    overrides = read_json(sibling(path, "corrections.json")) or {}
    rows = [
        dict(r, specs=overrides[r["pn"]]["specs"], corrected=True)
        if has_correction(r, overrides)
        else pn.with_marking(r)
        for r in catalog
    ]
    variants = aliases(path)
    q = {"specs": {}}
    model = None
    if numeric_query:
        model = query
        direct = search_by_pn(rows, query)
        matches_by_model = search_by_marking(rows, model, None, settings(path)[1])
        rows = direct + [row for row in matches_by_model if row["pn"] != query]
    elif query:
        terms = query.casefold().split()
        try:
            q = pn.parse(query)
        except ValueError:
            pass
        family, model = pn.query_marking(query)
        if model:
            found = search_by_marking(rows, model, family, settings(path)[1])
            if found:
                q = {"specs": {"marking": model}}
        else:
            found = pn.search(rows, q)
        matched = {r["pn"] for r in found}

        def contains(row):
            # Текстовый поиск не должен возвращать отфильтрованные варианты модели.
            if model and row.get("specs", {}).get("marking"):
                return False
            words = " ".join([row["name"], *variants.get(row["pn"], [])]).casefold()
            return all(term in words for term in terms)

        rows = found + [r for r in rows if r["pn"] not in matched and contains(r)]
        if not found and rows:
            q = {"specs": {}}
    kind = data.get("kind")
    if kind:
        rows = [r for r in rows if r.get("specs", {}).get("kind", "Без характеристик") == kind]
    virtual = data.get("virtual", "")
    if virtual:
        rows = [r for r in rows if pn.is_virtual(r["pn"]) == (virtual == "yes")]
    filters = data.get("filters", {})
    if data.get("field"):
        filters = {data["field"]: data.get("fieldValue", "")}
    if not isinstance(filters, dict) or any(
        key not in pn.LABEL or key == "kind" or not isinstance(v, (str, dict)) for key, v in filters.items()
    ):
        raise ValueError("Некорректный фильтр характеристик.")
    options = {key: Counter() for key in filters}
    if filters:
        filtered = []
        for row in rows:
            values = {key: catalog_value(row, key) for key in filters}
            failed = [key for key, selected in filters.items() if not matches(values[key], selected)]
            # Для каждого списка считаем варианты с учётом всех остальных условий.
            if not failed:
                row["catalogValues"] = values
                filtered.append(row)
            if len(failed) <= 1:
                for key in failed or filters:
                    options[key][values[key]] += 1
        rows = filtered
    sort = data.get("sort")
    if sort:

        def order(row):
            if sort in ("pn", "name"):
                value = row[sort]
            elif sort == "virtual":
                value = str(pn.is_virtual(row["pn"]))
            else:
                value = catalog_value(row, sort)
            n = numeric(value)
            return n is None, n, value.casefold()

        rows.sort(key=order, reverse=bool(data.get("desc")))
        if numeric_query:
            # Сохраняем точный PN первым и при ручной сортировке остальных строк.
            rows.sort(key=lambda row: row["pn"] != query)
    limit = data.get("limit", LIMIT)
    if limit not in (25, 50, 100, 200):
        limit = LIMIT
    page = max(0, min(int(data.get("page", 0)), (len(rows) - 1) // limit))
    items = rows[page * limit : (page + 1) * limit]
    for r in items:
        if 0 < r.get("similarity", 0) < 100:
            r["diff"] = pn.marking_diff(model, r["specs"]["marking"])
        r["virtual"] = pn.is_virtual(r["pn"])
        r["aliases"] = variants.get(r["pn"], [])[1:]
    return {
        "items": items,
        "fields": {
            kind: list(
                dict.fromkeys(
                    fields
                    + pn.DESCRIPTIVE.get(kind, [])
                    + (["marking"] if kind in pn.MODEL_ONLY else [])
                    + (["impedance"] if kind == "Дроссель" else ["package_alt"] if kind == "Резистор" else [])
                )
            )
            for kind, fields in FIELDS.items()
        },
        "values": options.get(data.get("field"), {}),
        "options": options,
        "count": len(rows),
        "page": page,
        "limit": limit,
        "total": total,
        "parsed": q,
        "labels": pn.LABEL,
        "kinds": list(pn.PARSERS) + ["Без характеристик"],
    }
