"""Правила MPN с фиксированными полями и необязательными суффиксами."""
from decimal import Decimal
import re
import secrets

from data_paths import sibling
from features import Dictionary, config
from integrity import save_json
from matching import FIELDS, PRIMARY, fits, preferences
import pn

UNITS = dict(pn.UNITS, pitch="mm", height="mm", diameter="mm", wavelength="nm",
             intensity="mcd", protection="kV")
FIELDS_BY_KIND = {
    kind: list(dict.fromkeys(fields + pn.DESCRIPTIVE.get(kind, []) + ["packaging", "variant"]))
    for kind, fields in FIELDS.items()
}
LABELS = dict(pn.LABEL, packaging="Упаковка", variant="Исполнение")
FIELDS_BY_KIND["Конденсатор"] += ["height", "internal_code", "product_code"]
LABELS.update(internal_code="Код внутренней конструкции", product_code="Код изделия",
              asymmetric_tolerance="Асимметричный допуск")
METHODS = {"yageo_rc_value", "literal", "dictionary", "number", "digits_multiplier", "decimal", "text", "ignore"}
METHODS.add("samsung_cl_tolerance")
FACTORS = {"R": 1, "K": 1000, "M": 1000000, "U": Decimal("0.000001"),
           "N": Decimal("0.000000001"), "P": Decimal("0.000000000001")}
YAGEO_RC_VALUE = re.compile(r"([0-9]*)([RKM])([0-9]*)")


def text(value, limit=160):
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError("Проверьте заполнение текстовых полей правила.")
    return value.strip()


def numeric(value):
    if not re.fullmatch(r"\d{1,18}(?:[.,]\d{1,12})?", value):
        raise ValueError("Ожидается число без единиц измерения.")
    return pn.number(value)


def validate_entries(rule, fields):
    entries = rule.get("entries")
    if not isinstance(entries, dict) or not entries:
        raise ValueError("Добавьте хотя бы один артикул.")
    normalized = {}
    for raw, row in entries.items():
        code = text(raw).upper()
        if code in normalized or not isinstance(row, dict) or not row:
            raise ValueError(f"{code} — повтор кода или отсутствуют характеристики.")
        values = {}
        for key, value in row.items():
            if key not in fields:
                raise ValueError(f"{code} — недопустимая характеристика {key}.")
            try:
                value = text(value)
                values[key] = numeric(value) if key in UNITS else value
            except ValueError as exc:
                raise ValueError(f"{code} · {LABELS.get(key,key)} — {exc}") from exc
        normalized[code] = values
    rule["entries"] = normalized
    rule["example"] = next(iter(normalized))


def validate(rule):
    if not isinstance(rule, dict) or rule.get("kind") not in FIELDS_BY_KIND:
        raise ValueError("Выберите тип компонента.")
    fields = FIELDS_BY_KIND[rule["kind"]]
    for key in ("manufacturer", "series"):
        rule[key] = text(rule.get(key))
    if type(rule.get("enabled")) is not bool or not isinstance(rule.get("source", ""), str):
        raise ValueError("Проверьте статус и источник правила.")
    if rule.get("mode") == "lookup":
        return validate_entries(rule, fields)
    rule["example"] = text(rule.get("example"))
    segments = rule.get("segments")
    if not isinstance(segments, list) or not 1 <= len(segments) <= 40:
        raise ValueError("Нужно от 1 до 40 сегментов.")
    used = set()
    optional = False
    for i, seg in enumerate(segments, 1):
        if not isinstance(seg, dict) or seg.get("type") not in METHODS:
            raise ValueError(f"Сегмент {i}. Неизвестный метод.")
        size = seg.get("length")
        if type(size) is not int or not 1 <= size <= 160:
            raise ValueError(f"Сегмент {i}. Проверьте длину.")
        if optional and not seg.get("optional"):
            raise ValueError("Необязательные сегменты размещаются в конце.")
        optional = bool(seg.get("optional"))
        if type(seg.get("optional", False)) is not bool:
            raise ValueError("Проверьте признак необязательного сегмента.")
        method = seg["type"]
        if method == "literal":
            if len(text(seg.get("value"))) != size:
                raise ValueError(f"Сегмент {i}. Длина константы отличается от заданной.")
            continue
        if method == "ignore":
            continue
        field = seg.get("field")
        if field not in fields or field in used:
            raise ValueError(f"Сегмент {i}. Выберите уникальную характеристику.")
        used.add(field)
        if method == "yageo_rc_value":
            suffix = segments[i:]
            if (field != "resistance" or len(suffix) != 1 or not isinstance(suffix[0], dict)
                    or suffix[0].get("type") != "literal" or suffix[0].get("value") not in ("L", "P")
                    or (suffix[0]["value"] == "P" and suffix[0].get("optional"))):
                raise ValueError("После номинала Yageo RC нужен суффикс L или обязательный P.")
        if method == "samsung_cl_tolerance" and (field != "tolerance" or "capacitance" not in {
            previous.get("field") for previous in segments[:i - 1]
        }):
            raise ValueError("Для допуска Samsung CL сначала задайте ёмкость в пФ.")
        if method in ("dictionary", "samsung_cl_tolerance"):
            values = seg.get("values")
            if not isinstance(values, dict) or not values:
                raise ValueError(f"Сегмент {i}. Заполните словарь.")
            clean = {}
            for code, value in values.items():
                code = text(code).upper()
                if len(code) != size or code in clean:
                    raise ValueError(f"Сегмент {i}. Проверьте длину и уникальность кода {code}.")
                value = text(value)
                if field == "tolerance" and rule["kind"] == "Конденсатор" and value.endswith(" pF"):
                    clean[code] = numeric(value[:-3]) + " pF"
                elif method == "samsung_cl_tolerance" and code == "Z" and value == "+80/-20":
                    clean[code] = value
                else:
                    clean[code] = numeric(value) if field in UNITS else value
            seg["values"] = clean
        if method in ("number", "digits_multiplier", "decimal"):
            seg["factor"] = numeric(text(seg.get("factor", "1")))
            if seg["factor"] == "0":
                raise ValueError("Коэффициент должен быть положительным.")
    if sum(seg["length"] for seg in segments) != len(rule["example"]):
        raise ValueError("Длина образца должна включать все сегменты, в том числе суффиксы.")
    if not used or not any(s["type"] in ("literal", "dictionary") and not s.get("optional") for s in segments):
        raise ValueError("Добавьте характеристику и обязательный признак серии — константу или словарь.")


def convert(seg, raw, specs):
    method = seg["type"]
    if method in ("dictionary", "samsung_cl_tolerance"):
        if raw not in seg["values"]:
            raise ValueError("Код отсутствует в словаре")
        if method == "samsung_cl_tolerance" and raw == "F":
            if "capacitance" not in specs:
                raise ValueError("Для кода F нужна расшифрованная ёмкость")
            return "1 pF" if Decimal(specs["capacitance"]["value"]) < 10 else "1"
        return seg["values"][raw]
    if method == "text":
        return numeric(raw) if seg["field"] in UNITS else raw
    if method == "yageo_rc_value":
        match = YAGEO_RC_VALUE.fullmatch(raw)
        if not match or not 2 <= len(raw) <= 4:
            raise ValueError("Ожидается номинал Yageo RC, например 4K7 или 56R")
        return pn.number((match[1] or "0") + "." + (match[3] or "0"), FACTORS[match[2]])
    factor = Decimal(seg["factor"])
    if method == "digits_multiplier" and seg["field"] == "capacitance" and "R" in raw:
        whole, fraction = raw.split("R", 1)
        if not fraction:
            raise ValueError("Ожидаются цифры после R")
        return pn.number(numeric((whole or "0") + "." + fraction), factor)
    if method == "digits_multiplier":
        if len(raw) < 2 or not re.fullmatch(r"[0-9]+", raw):
            raise ValueError("Нужны цифры номинала и степени")
        raw, factor = raw[:-1], factor * 10 ** int(raw[-1])
    if method == "decimal":
        match = re.fullmatch(r"(\d*)([RKMUNP])(\d*)", raw)
        if not match or not (match[1] or match[3]):
            raise ValueError("Ожидается код вида 4R7")
        raw = (match[1] or "0") + "." + (match[3] or "0")
        factor *= FACTORS[match[2]]
    return pn.number(numeric(raw), factor)


def decode(rule, code):
    code = code.strip().upper()
    parts = []
    specs = {"kind": rule["kind"]}
    if rule.get("mode") == "lookup":
        row = rule["entries"].get(code)
        if row is None:
            return None
        for key, value in row.items():
            specs[key] = dict(value=value, unit=UNITS[key]) if key in UNITS else value
            parts.append(dict(raw="", type="lookup", field=key))
        return dict(code=code, parts=parts, specs=pn.comparable(specs), complete=True, lookup=True)
    offset = 0
    for index, seg in enumerate(rule["segments"]):
        if offset == len(code) and seg.get("optional"):
            break
        if seg["type"] == "yageo_rc_value":
            suffix = rule["segments"][index + 1]
            raw = code[offset:]
            if raw.endswith(suffix["value"]):
                raw = raw.removesuffix(suffix["value"])
            elif not suffix.get("optional") or not YAGEO_RC_VALUE.fullmatch(raw):
                return None
            if not 2 <= len(raw) <= 4:
                return None
        else:
            raw = code[offset:offset + seg["length"]]
            if len(raw) != seg["length"]:
                return None
        offset += len(raw)
        part = {"raw": raw, "type": seg["type"]}
        parts.append(part)
        if seg["type"] == "literal":
            if raw != seg["value"].upper():
                return None
        elif seg["type"] != "ignore":
            field = seg["field"]
            part["field"] = field
            try:
                value = convert(seg, raw, specs)
                if seg["type"] == "samsung_cl_tolerance" and value == "+80/-20":
                    field, value = "asymmetric_tolerance", "+80/-20 %"
                    part["field"] = field
                elif field == "tolerance" and value.endswith(" pF"):
                    field, value = "capacitance_tolerance", value[:-3]
                    part["field"] = field
                specs[field] = dict(value=value, unit=UNITS[field]) if field in UNITS else value
                if seg["type"] == "yageo_rc_value" and value == "0":
                    specs.pop("tolerance", None)
                    for previous in parts:
                        if previous.get("field") == "tolerance":
                            previous.pop("field")
            except ValueError as exc:
                part["error"] = str(exc)
    if offset != len(code):
        return None
    return dict(code=code, parts=parts, specs=pn.comparable(specs),
                complete=not any("error" in p for p in parts))


def check(rule):
    validate(rule)
    tests = rule.setdefault("tests", [])
    if not isinstance(tests, list) or len(tests) > 300:
        raise ValueError("Проверьте список примеров.")
    checks = []
    for case in [{"code":rule["example"], "expected":{}}, *tests]:
        if not isinstance(case, dict) or not isinstance(case.get("expected"), dict):
            raise ValueError("Проверьте формат теста.")
        code = text(case.get("code"))
        result = decode(rule, code)
        errors = []
        if not result or not result["complete"]:
            errors.append("Маркировка разобрана не полностью")
        for field, expected in case["expected"].items():
            actual = result["specs"].get(field) if result else None
            if isinstance(actual, dict):
                actual = actual["value"]
            if actual != text(expected):
                errors.append(f"{LABELS.get(field,field)} — ожидалось {expected}, получено {actual or '—'}")
        checks.append(dict(code=code, errors=errors, result=result))
    return checks


def candidates(path, specs, mode):
    kind = specs["kind"]
    modes = preferences(path).get(kind, {})
    fields = FIELDS[kind] + pn.DESCRIPTIVE.get(kind, [])
    wanted = {k:specs[k] for k in fields if k in specs and modes.get(k) != "ignore"}
    cfg = config(path)
    dictionary = Dictionary(cfg)
    required = cfg["required"].get(kind, [])
    hits = []
    if not wanted:
        raise ValueError("Включите для сравнения хотя бы одну расшифрованную характеристику.")
    for row in pn.read(path):
        virtual = pn.is_virtual(row["pn"])
        if (mode == "yes" and not virtual) or (mode == "real" and virtual):
            continue
        actual = dictionary.enrich(pn.with_marking(row)).get("specs", {})
        if actual.get("kind") != kind:
            continue
        if any(k not in specs or actual.get(k) != specs[k] for k in required):
            continue
        primary = PRIMARY.get(kind)
        if primary in wanted and not actual.get(primary):
            continue
        if fits(actual, wanted, modes):
            hits.append([row["pn"], row["name"]])
    if mode in ("prefer-virtual", "prefer-real"):
        hits = [h for h in hits if pn.is_virtual(h[0]) == (mode == "prefer-virtual")] or hits
    return sorted(hits)


def process(path, data):
    file = sibling(path, "decoders.json")
    rules = pn.read(file) if file.exists() else {}
    op = data.get("op")
    if op == "list":
        return dict(rules=rules, fields=FIELDS_BY_KIND, labels=LABELS, units=UNITS)
    if op == "search":
        query = text(data.get("input"), 1000).upper()
        tokens = dict.fromkeys([query, *re.findall(r"[\w+./#-]+", query)])
        found = []
        for key, rule in rules.items():
            if not rule["enabled"] or data.get("id") and key != data["id"]:
                continue
            candidates_mpn = tokens
            if rule.get("mode") == "lookup":
                # Проверяем границы целого артикула и сохраняем значимые разделители.
                candidates_mpn = [code for code in rule["entries"] if code in query and
                                  re.search(r"(?<![\w./#+-])" + re.escape(code) + r"(?![\w./#+-])", query)]
            for token in candidates_mpn:
                result = decode(rule, token)
                if result:
                    found.append(dict(result, id=key, manufacturer=rule["manufacturer"], series=rule["series"]))
        return sorted(found, key=lambda item: (not item.get("lookup"), not item["complete"]))
    if op == "check":
        return check(data["rule"])
    key = data.get("id") or secrets.token_hex(12)
    current = rules.get(key)
    if data.get("id") and (not current or current["revision"] != data.get("revision")):
        raise ValueError("Правило изменилось. Обновите библиотеку.")
    if op in ("match", "delete") and not current:
        raise ValueError("Выберите правило из библиотеки.")
    if op == "match":
        result = decode(current, text(data["code"]))
        if not current["enabled"] or not result or not result["complete"]:
            raise ValueError("Для подбора нужен полный разбор активным правилом.")
        return candidates(path, result["specs"], data["mode"])
    if op == "delete":
        del rules[key]
    elif op == "save":
        rule = data["rule"]
        checks = check(rule)
        if rule["enabled"] and any(c["errors"] for c in checks):
            raise ValueError("Исправьте ошибки примеров или сохраните правило выключенным.")
        if any(k != key and r.get("mode") == rule.get("mode") and (r["manufacturer"].casefold(), r["series"].casefold()) ==
               (rule["manufacturer"].casefold(), rule["series"].casefold()) for k,r in rules.items()):
            raise ValueError("Такое сочетание производителя и серии уже есть в библиотеке.")
        rules[key] = dict(rule, revision=secrets.token_hex(12))
    else:
        raise ValueError("Неизвестная операция.")
    save_json(file, rules)
    return {"id":key}
