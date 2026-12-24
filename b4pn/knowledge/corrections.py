"""Проверка и сохранение ручных исправлений характеристик."""

import re
from datetime import datetime

from b4pn import domain as pn
from b4pn.domain.knowledge import Dictionary
from b4pn.paths import sibling
from b4pn.storage.json_io import read as read_json
from b4pn.storage.json_io import save_json


def correction(path, data, cfg):
    """Полный снимок ручной карточки. Исходная строка и PN неизменяемы."""
    import secrets

    from b4pn.domain.classification import classify
    from b4pn.domain.schema import FIELDS

    entries = cfg["corrections"]
    if data["action"] == "corrections":
        return entries
    code = data["code"]
    row = next((x for x in read_json(path) if x["pn"] == code), None)
    if not row:
        raise ValueError("PN отсутствует в базе")
    current = entries.get(code, {})
    fields = {
        kind: list(
            dict.fromkeys(
                keys
                + pn.DESCRIPTIVE.get(kind, [])
                + ["maker", "marking"]
                + (["impedance"] if kind == "Дроссель" else ["package_alt"] if kind == "Резистор" else [])
            )
        )
        for kind, keys in FIELDS.items()
    }
    units = dict(
        pn.UNITS, protection="kV", pitch="mm", height="mm", diameter="mm", wavelength="nm", intensity="mcd"
    )
    if data["action"] == "edit_info":
        _, _, suggestion = classify(row["name"], Dictionary(cfg), existing=True)
        return dict(
            row=row,
            effective=pn.with_marking(row).get("specs", {}),
            current=current,
            suggestion=suggestion,
            fields=fields,
            units=units,
            labels=pn.LABEL,
        )
    if current.get("revision") != data.get("revision"):
        raise ValueError("Правку уже изменили. Откройте карточку заново.")
    if data.get("remove"):
        entries.pop(code, None)
    else:
        kind = data["kind"]
        if kind not in fields:
            raise ValueError("Выберите тип компонента")
        specs = {"kind": kind}
        for k, v in data["values"].items():
            v = v.strip()
            if not v:
                continue
            if k not in fields[kind] or len(v) > 300:
                raise ValueError("Недопустимое поле " + k)
            if k in units:
                if re.fullmatch(r"\d+(?:[.,]\d+)?", v):
                    v = pn.number(v)
                elif k not in ("tcr", "wavelength", "intensity", "ppm") or not re.fullmatch(
                    r"[-+\d.,/~± ]+", v
                ):
                    raise ValueError("Проверьте число в поле «" + pn.LABEL[k] + "»")
                specs[k] = dict(value=v, unit=units[k])
            else:
                specs[k] = v.upper() if k in ("marking", "dielectric", "maker") else v
        entries[code] = dict(
            name=row["name"],
            specs=pn.comparable(specs),
            note=data.get("note", "").strip(),
            updated=datetime.now().isoformat(timespec="minutes"),
            revision=secrets.token_hex(8),
        )
    save_json(sibling(path, "corrections.json"), entries)
    return {}
