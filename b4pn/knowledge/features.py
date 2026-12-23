"""Словари, аналитика каталога и журнал изменений."""
from b4pn.storage.data_paths import sibling
import json
import re
from collections import defaultdict, Counter
from datetime import datetime
from b4pn import parsing as pn
from b4pn.storage import records
from b4pn.storage.integrity import save_json

DEFAULTS = {
    "manufacturers": {"TI":["Texas Instruments","Texas Instruments Inc"],"ONSEMI":["ON Semiconductor","ON-SEMI"],
                      "ST":["STMicroelectronics"],"MURATA":["Murata Manufacturing"],"YAGEO":["Yageo Corp"],
                      "NXP":["NXP Semiconductors"]},
    "shortcuts":{"Резистор":["RESIST","R-SMD"],"Конденсатор":["MLCC","CER CAP"],
                 "Ферритовая бусина":["FERRITE BEAD","FB"],"Кварцевый резонатор":["XTAL","CRYSTAL"],
                 "Кварцевый генератор":["OSC","XO"],"Разъём":["CONN","CONNECTOR"],"Диод":["DIO","DIODE"]},
    "required":{}, "preferred_pn":{}, "preference_policy":{}, "corrections":{}, "recognition":{}
}


def config(path):
    cfg = {}
    for key, default in DEFAULTS.items():
        source = sibling(path, key + ".json")
        cfg[key] = records.read(source) if source.exists() else default.copy()
    file=sibling(path,"knowledge.json")
    if file.exists():
        cfg["preferred_pn"] = {key: group.get("preferred_by_type", group.get("preferred"))
                               for key, group in records.read(file)["groups"].items()}
    cfg["preferred_pn"] = {key: preferred_slots(value) for key, value in cfg["preferred_pn"].items()}
    cfg["preference_policy"] = preference_policy(cfg["preference_policy"])
    return cfg


def pn_type(code):
    return "virtual" if pn.is_virtual(code) else "real"


def preferred_slots(value):
    if isinstance(value, dict):
        return {key: value[key] for key in ("virtual", "real") if value.get(key)}
    return {pn_type(value): value} if value else {}


def preference_policy(raw):
    defaults = {"all": "both", "virtual": "virtual", "real": "real"}
    options = {"all": ("both", "virtual", "real", "off"),
               "virtual": ("virtual", "off"), "real": ("real", "off")}
    if not isinstance(raw, dict) or any(k not in options or v not in options[k] for k, v in raw.items()):
        raise ValueError("Некорректные настройки предпочтительных PN.")
    return {**defaults, **raw}


def has_correction(row, entries):
    # При изменении названия старую правку сохраняем, но не подменяем ею новый разбор.
    entry = entries.get(row["pn"])
    return bool(entry and entry.get("name", row["name"]) == row["name"])


class Dictionary:
    def __init__(self, cfg):
        self.corrections=cfg.get("corrections",{})
        self.rules=cfg.get("recognition",{})
        self.rx=re.compile(r"(?<!\w)(?:"+"|".join(map(re.escape,sorted(self.rules,key=len,reverse=True)))+r")(?!\w)") if self.rules else None
        self.patterns = []
        for key in ("shortcuts","manufacturers"):
            lookup = {word.upper():k for k,words in cfg[key].items() for word in [k,*words]}
            pattern = "|".join(map(re.escape, sorted(lookup,key=len,reverse=True))) or "(?!)"
            self.patterns.append((re.compile((r"^\s*" if key=="shortcuts" else r"(?<![\w/-])")+
                                             "("+pattern+r")(?!\w)",re.I),lookup))

    def translate(self, name):
        if self.rx:
            name=self.rx.sub(lambda m:self.rules[m[0]],name)
        (rx,words),(makers,aliases)=self.patterns
        name=rx.sub(lambda m:words[m[1].upper()],name,count=1)
        match=makers.search(name)
        return makers.sub(" ",name).strip(), aliases[match[1].upper()] if match else None

    def enrich(self,row):
        if has_correction(row, self.corrections):
            return dict(row,specs=self.corrections[row["pn"]]["specs"],corrected=True)
        clean,maker=self.translate(row["name"])
        specs=dict(pn.comparable(row.get("specs",{})))
        if maker and specs.get("kind"):
            specs["maker"]=maker
        return dict(row,specs=specs) if specs else row


def signature(specs):
    return json.dumps(pn.comparable(specs),sort_keys=True,ensure_ascii=False)


def log(path, action, **details):
    file=sibling(path, "history.json")
    from app_version import VERSION
    save_json(file,[dict(date=datetime.now().isoformat(timespec="seconds"),action=action,
                         version=VERSION,**details),*records.read(file)])


DICTIONARIES = ("manufacturers", "shortcuts", "required", "recognition")


def manage(path, data):
    action = data["action"]
    if action == "history":
        return records.read(sibling(path, "history.json"))
    cfg = config(path)
    if action == "dictionary":
        return dictionaries(path, data, cfg)
    if action in ("edit_info", "correct", "corrections"):
        return correction(path, data, cfg)

    dictionary = Dictionary(cfg)
    rows = [dictionary.enrich(pn.with_marking(r)) for r in records.read(path)]
    if action == "prefer":
        return prefer(path, data, cfg, rows)
    if action == "inspect":
        codes = set(data["codes"])
        return {
            r["pn"]: r.get("specs", {}) for r in rows
            if (data["kind"] and r.get("specs", {}).get("kind") == data["kind"])
            or r["pn"] in codes
        }
    if action == "analytics":
        return analytics(cfg, rows)
    raise ValueError("Неизвестная операция с базой знаний.")


def dictionaries(path, data, cfg):
    """Сначала проверяем все словари, затем записываем изменения."""
    from b4pn.supply.matching import FIELDS
    for key in DICTIONARIES:
        if key not in data:
            continue
        entries=data[key]
        seen=set()
        if not isinstance(entries,dict):
            raise ValueError("Ожидается словарь")
        for k,words in entries.items():
            if key=="recognition":
                if not k.strip() or not isinstance(words,str) or not words.strip() or max(len(k),len(words))>150:
                    raise ValueError("Укажите исходное выражение и замену до 150 символов.")
                continue
            if not isinstance(words,list) or not k.strip() or any(not isinstance(w,str) or not w.strip() for w in words):
                raise ValueError("Проверьте список обозначений")
            if key!="manufacturers" and k not in FIELDS:
                raise ValueError("Неизвестный тип "+k)
            if key=="required":
                if set(words)-set(FIELDS[k]):
                    raise ValueError("Неизвестная характеристика")
            else:
                for w in [k,*words]:
                    if w.upper() in seen:
                        raise ValueError("Повтор обозначения "+w)
                    seen.add(w.upper())
        cfg[key]=entries
    for key in DICTIONARIES:
        if key in data:
            save_json(sibling(path, key+".json"),cfg[key])
    return {k:cfg[k] for k in DICTIONARIES}


def prefer(path, data, cfg, rows):
    selected=next((r for r in rows if r["pn"]==data["code"]),None)
    if not selected or not selected.get("specs"):
        raise ValueError("Обновите список групп.")
    key=signature(selected["specs"])
    if key!=data.get("key",key):
        raise ValueError("Характеристики изменились. Откройте список заново.")
    members=sorted(r["pn"] for r in rows if signature(r.get("specs",{}))==key)
    if len(members)<2:
        raise ValueError("Группа больше не содержит дублей.")
    file=sibling(path,"knowledge.json")
    if file.exists():
        groups=records.read(file)["groups"]
    else:
        # Сохраняем решения из прежнего preferred_pn.json вместе с составом групп.
        groups={k:dict(preferred_by_type=v,members=[]) for k,v in cfg["preferred_pn"].items()}
        for row in rows:
            old_key=signature(row.get("specs",{}))
            if old_key in groups:
                groups[old_key]["members"].append(row["pn"])
    group = groups.get(key, {})
    slots = preferred_slots(group.get("preferred_by_type", group.get("preferred")))
    slot = pn_type(data["code"])
    if "previous" in data and slots.get(slot) != data["previous"]:
        raise ValueError("Выбор изменён в другой вкладке. Откройте список заново.")
    if data.get("remove"):
        slots.pop(slot, None)
    else:
        slots[slot] = data["code"]
    groups[key] = dict(members=members, preferred_by_type=slots,
                       updated=datetime.now().isoformat(timespec="seconds"))
    save_json(file,dict(groups=groups))
    return {}


def analytics(cfg, rows):
    from b4pn.supply.matching import FIELDS, PRIMARY
    groups=defaultdict(list)
    stats=defaultdict(Counter)
    for row in rows:
        specs=row.get("specs",{})
        kind=specs.get("kind")
        groups["name",row["name"].strip().casefold()].append(row)
        if kind not in FIELDS:
            continue
        stats[kind]["total"]+=1
        stats[kind].update(k for k in FIELDS[kind] if specs.get(k))
        if specs.get(PRIMARY.get(kind)):
            groups["spec",signature(specs)].append(row)
            groups["maker",signature({k:v for k,v in specs.items() if k!="maker"})].append(row)
        if specs.get("marking"):
            groups["mark",specs["marking"]].append(row)
    result=[]
    for (mode,key),items in groups.items():
        if len(items)<2 or (mode=="maker" and len({r["specs"].get("maker") for r in items})<2):
            continue
        result.append(dict(mode=mode,key=key,kind=items[0].get("specs",{}).get("kind"),items=[[r["pn"],r["name"]] for r in items],
                           preferred={slot: code for slot, code in cfg["preferred_pn"].get(key, {}).items()
                                      if any(r["pn"] == code for r in items)} if mode=="spec" else {}))
    return dict(groups=result,stats=stats,fields=FIELDS)


def correction(path,data,cfg):
    """Полный снимок ручной карточки. Исходная строка и PN неизменяемы."""
    from b4pn.supply.matching import FIELDS
    from b4pn.catalog.import_catalog import classify
    import secrets
    entries=cfg["corrections"]
    if data["action"]=="corrections":
        return entries
    code=data["code"]
    row=next((x for x in records.read(path) if x["pn"]==code),None)
    if not row:
        raise ValueError("PN отсутствует в базе")
    current=entries.get(code,{})
    fields={kind:list(dict.fromkeys(keys+pn.DESCRIPTIVE.get(kind,[])+["maker","marking"]+
             (["impedance"] if kind=="Дроссель" else ["package_alt"] if kind=="Резистор" else [])))
             for kind,keys in FIELDS.items()}
    units=dict(pn.UNITS,protection="kV",pitch="mm",height="mm",diameter="mm",wavelength="nm",intensity="mcd")
    if data["action"]=="edit_info":
        _,_,suggestion=classify(row["name"],Dictionary(cfg),existing=True)
        return dict(row=row,effective=pn.with_marking(row).get("specs", {}),current=current,suggestion=suggestion,fields=fields,units=units,labels=pn.LABEL)
    if current.get("revision")!=data.get("revision"):
        raise ValueError("Правку уже изменили. Откройте карточку заново.")
    if data.get("remove"):
        entries.pop(code,None)
    else:
        kind=data["kind"]
        if kind not in fields:
            raise ValueError("Выберите тип компонента")
        specs={"kind":kind}
        for k,v in data["values"].items():
            v=v.strip()
            if not v:
                continue
            if k not in fields[kind] or len(v)>300:
                raise ValueError("Недопустимое поле "+k)
            if k in units:
                if re.fullmatch(r"\d+(?:[.,]\d+)?",v):
                    v=pn.number(v)
                elif k not in ("tcr","wavelength","intensity","ppm") or not re.fullmatch(r"[-+\d.,/~± ]+",v):
                    raise ValueError("Проверьте число в поле «"+pn.LABEL[k]+"»")
                specs[k]=dict(value=v,unit=units[k])
            else:
                specs[k]=v.upper() if k in ("marking","dielectric","maker") else v
        entries[code]=dict(name=row["name"],specs=pn.comparable(specs),note=data.get("note","").strip(),
                           updated=datetime.now().isoformat(timespec="minutes"),revision=secrets.token_hex(8))
    save_json(sibling(path,"corrections.json"),entries)
    return {}
