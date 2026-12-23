"""Правила подбора PN для одной поставки без привязки к формату таблицы."""

import re
from collections import defaultdict

from b4pn import parsing as pn
from b4pn.storage import records
from b4pn.knowledge import features
from b4pn.knowledge.mappings import normalized, memory_index, conflict

from b4pn.catalog.import_catalog import aliases
from b4pn.components import FIELDS, PRIMARY, supported, parse_status, query_specs
from b4pn.comparison import DEFAULT_MODE, normalize_rules, settings, weights, key, fits, compare_specs


class SupplyMatcher:
    """Индексы создаются один раз на поставку. Полный каталог нужен для ручного выбора."""

    def __init__(self, path, virtual_only, mappings, ignored=None, real_only=False, config=None):
        if real_only and virtual_only:
            raise ValueError("Выберите один фильтр PN.")
        self.rules = normalize_rules(ignored or {})
        self.cfg = config[2] if config and len(config)>2 else features.config(path)
        self.dictionary = features.Dictionary(self.cfg)
        self.minimum, self.weights = config[:2] if config else (settings(path)[1], weights(path))
        self.lookup = memory_index(mappings)
        self.real_only = real_only
        self.virtual_only = virtual_only
        self.mappings = mappings
        index = defaultdict(list)
        catalog = {x["pn"]: self.dictionary.enrich(pn.with_marking(x)) for x in records.read(path)}
        known = {x["name"].strip() for x in catalog.values() if x.get("specs")}
        exact = defaultdict(list)
        # Старые сессии использовали поиск по названию только для неполных карточек.
        self.exact_name = self.cfg.get("exact_name")
        alternatives = aliases(path)
        chips = []
        self.descriptions = defaultdict(list)
        for item in catalog.values():
            virtual = pn.is_virtual(item["pn"])
            if (not virtual_only or virtual) and (not real_only or not virtual):
                if self.exact_name:
                    exact[self._name_key(item["name"])].append(item)
                if item.get("specs", {}).get("marking"):
                    if self.rules.get(item["specs"]["kind"], {}).get("marking") != "ignore":
                        chips.append(item)
                elif item.get("specs") and parse_status(item["specs"])[0] == "partial":
                    # Сохраняем точный поиск по исходному названию, не подменяем модель корпусом.
                    if self.exact_name is None:
                        exact[self._name_key(item["name"])].append(item)
                    self.descriptions[item["specs"]["kind"]].append(item)
                elif item.get("specs"):
                    spec = item["specs"]
                    index[self.bucket(spec)].append(item)
                elif self.exact_name is None:
                    for alias in alternatives.get(item["pn"], [item["name"]]):
                        exact[alias.strip()].append(item)
        marks = pn.Markings(chips)
        if not catalog:
            raise ValueError("Сначала загрузите базу компонентов.")
        self.catalog = catalog
        self.known = known
        self.exact = exact
        self.index = index
        self.marks = marks

    def _name_key(self, name):
        # Сохраняем пунктуацию и границы слов в маркировках.
        if self.exact_name:
            return " ".join(name.casefold().split())
        return name.strip()

    def bucket(self, specs):
        # Без номинала сравниваем оставшиеся поля в пределах одного типа.
        kind = specs.get("kind")
        if self.rules.get(kind, {}).get(PRIMARY.get(kind)) == "ignore":
            return (kind, None)
        return key(specs) or ((kind, None) if kind else None)

    def similar_descriptions(self, specs):
        """Только подсказки. Совпали хотя бы два поля, явных расхождений нет."""
        kind = specs.get("kind")
        wanted = set(specs) - {"kind", "marking"}
        matches = []
        for row in self.descriptions.get(kind, ()):
            fields = row["specs"]
            common = wanted.intersection(fields)
            if len(common) >= 2 and all(fields[f] == specs[f] for f in common):
                matches.append({"pn": row["pn"], "common": len(common), "total": len(wanted)})
        return sorted(matches, key=lambda s: (-s["common"], s["pn"]))[:40]

    def candidates(self, name):
        """Приблизительные маркировки показываем оператору, но не выдаём за точное совпадение."""
        hits = self.exact.get(self._name_key(name), []).copy()
        if hits:
            return hits, []
        name, maker = self.dictionary.translate(name)
        suggestions = []
        try:
            clean = re.sub(r"^\d{5,6}\s+", "", name)
            possible = supported(clean) or name in self.known
            family, model = pn.query_marking(clean)
            if not hits and family in pn.CHIPS and not model:
                suggestions = self.similar_descriptions(pn.parse_marked_component(clean, family))
            if not hits and model:
                ranked = self.marks.find(model, family, minimum=self.minimum)
                hits = [r for score, r in ranked if score == 100]
                if not hits:
                    suggestions = [
                        {"pn": r["pn"], "score": score, "marking": r["specs"]["marking"],
                         "diff": pn.marking_diff(model, r["specs"]["marking"])}
                        for score, r in ranked
                    ]
            if (
                not hits
                and not suggestions
                and not family
                and possible
            ):
                q = pn.parse(name)
                q["pn"] = ""
                specs = q["specs"]
                if maker:
                    specs["maker"]=maker
                kind = specs.get("kind")
                modes = self.rules.get(kind, {})
                wanted = {f: specs[f] for f in FIELDS.get(kind, ())
                          if f in specs and modes.get(f) != "ignore"}
                k = self.bucket(specs)
                if kind == "Дроссель" and "impedance" in specs and "inductance" not in specs:
                    suggestions = self.similar_descriptions(specs)
                elif k and wanted:
                    pool = self.index[k]
                    if modes.get(PRIMARY[kind], DEFAULT_MODE) == "missing" and k != (kind, None):
                        pool = pool + self.index[kind, None]
                    hits = [r for r in pool if fits(r["specs"], wanted, modes)]
        except ValueError:
            # Конфликтующие номиналы не должны останавливать обработку остальных строк.
            pass
        return hits, suggestions

    def resolve(self, name, row, review, choices):
        """Ручной выбор текущей поставки имеет приоритет над памятью и автоподбором."""
        catalog = self.catalog
        hits, suggestions = self.candidates(name)
        by_name = bool(self.exact.get(self._name_key(name)))
        alias = self.lookup.get(normalized(name))
        source = name if name in self.mappings else alias
        saved = self.mappings.get(source, {}).get("pn")
        try:
            clean, maker = self.dictionary.translate(name)
            specs = query_specs(clean)
            if maker:
                specs["maker"]=maker
        except ValueError:
            specs = {}
        required=self.cfg["required"].get(specs.get("kind"),[])
        before=hits
        if by_name and self.exact_name:
            required = []
        hits=[r for r in hits if all(specs.get(k) and specs[k]==r.get("specs",{}).get(k) for k in required)]
        blocked=bool(before and not hits)
        pool_preference = self.cfg.get("pool_preference")
        if hits and pool_preference in ("virtual", "real"):
            prefer_virtual = pool_preference == "virtual"
            hits = [r for r in hits if pn.is_virtual(r["pn"]) == prefer_virtual] or hits
        signature = features.signature(specs)
        mode = "virtual" if self.virtual_only else "real" if self.real_only else "all"
        policy = self.cfg.get("preference_policy", {}).get(mode, "both" if mode == "all" else mode)
        slots = features.preferred_slots(self.cfg["preferred_pn"].get(signature))
        preferred_codes = {code for slot, code in slots.items() if policy in ("both", slot)}
        preferred_hits = [r for r in hits if r["pn"] in preferred_codes
                          and features.signature(r.get("specs", {})) == signature]
        if by_name:
            preferred_hits = []
        preferred = preferred_hits[0]["pn"] if len(preferred_hits) == 1 else None
        if preferred_hits:
            hits = preferred_hits
        scores = {x["pn"]: compare_specs(specs, x.get("specs", {}), self.rules, self.weights)[0] for x in hits}
        name_matches = {}
        if by_name:
            for hit in hits:
                code = hit["pn"]
                label = "Точное совпадение названия"
                if not hit.get("specs"):
                    label += " · характеристики в базе отсутствуют"
                    scores[code] = None
                name_matches[code] = label
        hits.sort(key=lambda x: (-(scores[x["pn"]] or 0), int(x["pn"]) if x["pn"].isdigit() else 10**20, x["pn"]))
        warning = conflict(name, catalog.get(saved)) if saved else ""
        if blocked:
            warning+=" Не подтверждены обязательные параметры."
        if alias is None and normalized(name) in self.lookup:
            warning = "Разные PN в памяти для похожих названий. " + warning
        # Фильтр виртуальности ограничивает кандидатов, но не ручные решения.
        if saved in catalog and saved not in scores:
            scores[saved] = compare_specs(specs, catalog[saved].get("specs", {}), self.rules, self.weights)[0]
        if saved and saved not in catalog:
            hits = []
        if review is not None:
            group = review.setdefault(
                name,
                {
                    "name": name,
                    "rows": [],
                    "query":specs,"preferred":preferred,"required":required,"modes":self.rules.get(specs.get("kind"),{}),
                    "nameMatches": name_matches,
                    "scores": scores, "warning": warning, "source": source,
                    "hits": [x["pn"] for x in hits],
                    "saved": saved if saved in catalog else None,
                    "missing": saved if saved not in catalog else None,
                },
            )
            if suggestions:
                group["suggestions"] = suggestions
            group["rows"].append(row)
        remembered = False
        if choices and name in choices:
            code = choices[name]
            if code and code not in catalog:
                raise ValueError("PN отсутствует в текущей базе")
            hits = [catalog[code]] if code else []
        elif saved in catalog:
            hits = [catalog[saved]]
            remembered = True
        return hits, remembered


def explain(path, job, name):
    """Повторяем отбор для одной позиции, не меняя результат поставки."""
    matcher = SupplyMatcher(path, job.virtual_only, job.mappings, job.ignored, job.real_only, job.config)
    review={}
    matcher.resolve(name,0,review,None)
    hits=review[name]["hits"]
    if review[name]["nameMatches"]:
        steps = [f"PN {code} · {label}" for code, label in review[name]["nameMatches"].items()]
        steps.append(f"Итог автоподбора до применения памяти — {len(hits)}")
        return dict(steps=steps, near=[], query={})
    hints=review[name].get("suggestions",[])
    try:
        clean,maker=matcher.dictionary.translate(name)
        query = query_specs(clean)
        if maker:
            query["maker"]=maker
    except ValueError as exc:
        return dict(steps=[str(exc)], near=[], query={})
    kind = query.get("kind")
    pool = [x for x in matcher.catalog.values() if
            (not job.virtual_only or pn.is_virtual(x["pn"])) and
            (not job.real_only or not pn.is_virtual(x["pn"]))]
    steps = [f"Каталог — {len(matcher.catalog)}", f"После фильтра PN — {len(pool)}"]
    near = []
    if query.get("marking") or kind in pn.CHIPS:
        steps.append(f"Маркировка — {query.get('marking') or 'не найдена'}. Порог подсказок {matcher.minimum}%. Подсказок — {len(hints)}")
    elif kind in FIELDS:
        pool = [r for r in pool if r.get("specs", {}).get("kind") == kind]
        steps.append(f"{kind} — {len(pool)}")
        modes = job.ignored.get(kind, {})
        active = [k for k in FIELDS[kind] if k in query and modes.get(k) != "ignore"]
        for r in pool:
            score, diff = compare_specs(query, r["specs"], job.ignored, matcher.weights)
            if score and any(v is not None or modes.get(k) == "strict" for k,v in diff.items()):
                near.append(dict(pn=r["pn"], score=score, diff=diff))
        near.sort(key=lambda x: (-x["score"], x["pn"]))
        for k in active:
            missing = modes.get(k, DEFAULT_MODE) == "missing"
            pool = [r for r in pool if pn.comparable(r["specs"]).get(k) == query[k]
                    or (missing and k not in r["specs"])]
            steps.append(f"{pn.LABEL[k]} — {len(pool)}" + (" (включая пропуски)" if missing else ""))
        if not active:
            steps.append("Нет включённых параметров для сравнения")
    else:
        steps.append("Тип не определён.")
    required = review[name]["required"]
    if required:
        fields = ", ".join(pn.LABEL.get(field, field) for field in required)
        steps.append(f"Обязательно заполнены и совпадают ({fields}) — " + str(sum(
            all(query.get(field) and r.get("specs", {}).get(field) == query[field] for field in required)
            for r in pool
        )))
    if matcher.cfg.get("pool_preference") in ("virtual", "real"):
        label = "виртуальные" if matcher.cfg["pool_preference"] == "virtual" else "невиртуальные"
        steps.append(f"Приоритет PN — {label}. При отсутствии совпадений рассматривается второй пул.")
    if review[name]["missing"]:
        steps.append(f"Запомненный PN {review[name]['missing']} отсутствует в каталоге. Требуется проверка.")
    steps.append(f"Итог автоподбора до применения памяти — {len(hits)}")
    return dict(steps=steps, near=near[:5] if not hits else [], query=query)
