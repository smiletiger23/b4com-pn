"""План сведения виртуальных PN. Каталог и приоритеты подбора не меняются."""

import json
from collections import defaultdict
from hashlib import sha256
from io import BytesIO

from b4pn import domain as pn
from b4pn.domain import knowledge
from b4pn.excel_io import Alignment, Workbook
from b4pn.knowledge.dictionary import config as load_knowledge
from b4pn.paths import sibling
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json


def exclusions(path):
    return read_json(sibling(path, "duplicate_exclusions.json")) or {}


def groups(path, ignored=(), fields=None):
    from b4pn.domain.schema import PRIMARY

    dictionary = knowledge.Dictionary(load_knowledge(path))
    targets = read_json(sibling(path, "consolidation.json")) or {}
    excluded = exclusions(path)
    buckets = defaultdict(list)
    for row in read_json(path):
        if not pn.is_virtual(row["pn"]) or row["pn"] in excluded:
            continue
        specs = dictionary.enrich(pn.with_marking(row)).get("specs", {})
        kind = specs.get("kind")
        if specs.get(PRIMARY.get(kind)) or (
            kind == pn.CONNECTOR
            and specs.get("contact_mix")
            and specs.get("height")
            and specs.get("mounting_code")
        ):
            if fields is not None:
                fields.update(specs)
            selected = {k: v for k, v in specs.items() if k == "kind" or k not in ignored}
            if len(selected) <= 1:
                continue
            key = ("Характеристики", knowledge.signature(selected))
        else:
            name = " ".join(row["name"].casefold().split())
            if not name:
                continue
            key = ("Название", name)
        buckets[key].append([row["pn"], row["name"], kind])
    result = []
    for key, items in buckets.items():
        if len(items) < 2:
            continue
        items.sort(key=lambda item: (len(item[0]), item[0]))
        # Новый участник или переименование требует повторного выбора.
        revision = sha256(json.dumps([key, items], ensure_ascii=False).encode()).hexdigest()
        target = targets.get(revision)
        if target not in {item[0] for item in items}:
            target = None
        result.append(
            dict(key=revision, reason=key[0], kind=items[0][2] or "Без типа", items=items, target=target)
        )
    return sorted(result, key=lambda g: (-len(g["items"]), g["items"][0][0]))


def manage(path, data):
    action = data["action"]
    if action == "duplicate_exclusions":
        return exclusions(path)
    if action == "restore_duplicate":
        excluded = exclusions(path)
        excluded.pop(data["code"], None)
        save_json(sibling(path, "duplicate_exclusions.json"), excluded)
        return {}
    fields = set() if data.get("includeFields") else None
    current = groups(path, data.get("ignored", ()), fields)
    if data["action"] == "virtual_groups":
        if fields is not None:
            fields.discard("kind")
            return dict(groups=current, fields={k: pn.LABEL.get(k, k) for k in sorted(fields)})
        return current
    group = next((g for g in current if g["key"] == data["key"]), None)
    if action == "exclude_duplicate":
        item = next((i for i in group["items"] if i[0] == data["code"]), None) if group else None
        if item is None:
            raise ValueError("Состав группы изменился. Обновите список.")
        excluded = exclusions(path)
        excluded[item[0]] = item[1]
        save_json(sibling(path, "duplicate_exclusions.json"), excluded)
        return {}
    if not group or group["target"] != data["previous"]:
        raise ValueError("Группа или выбор изменились. Обновите список.")
    file = sibling(path, "consolidation.json")
    targets = read_json(file) or {}
    code = data["code"]
    if code is None:
        targets.pop(group["key"], None)
    elif code in {item[0] for item in group["items"]}:
        targets[group["key"]] = code
    else:
        raise ValueError("Выберите виртуальный PN из этой группы.")
    save_json(file, targets)
    return {}


def export(path, expected):
    ignored = expected.get("ignored", ())
    if "targets" in expected:
        expected = expected["targets"]
    chosen = [g for g in groups(path, ignored) if g["target"]]
    if not chosen or expected != {g["key"]: g["target"] for g in chosen}:
        raise ValueError("Список решений изменился. Обновите вкладку перед выгрузкой.")
    book = Workbook()
    sheet = book.active
    sheet.title = "Виртуальные PN"
    sheet.append(["PN, который оставляем", "PN, которые переводим на него"])
    sheet.column_dimensions["A"].width = 26
    sheet.column_dimensions["B"].width = 85
    for group in chosen:
        target = group["target"]
        others = ", ".join(item[0] for item in group["items"] if item[0] != target)
        if len(others) > 32767:
            raise ValueError("Слишком много PN для одной ячейки Excel.")
        sheet.append([target, others])
        sheet.cell(sheet.max_row, 2).alignment = Alignment(wrap_text=True)
    output = BytesIO()
    book.save(output)
    return output.getvalue()
