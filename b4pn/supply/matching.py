"""Правила подбора PN для одной поставки без привязки к формату таблицы."""

from b4pn import domain as pn
from b4pn.domain import Matcher
from b4pn.domain.classification import query_specs
from b4pn.domain.comparison import DEFAULT_MODE, compare_specs
from b4pn.domain.schema import FIELDS
from b4pn.knowledge.dictionary import config as load_knowledge
from b4pn.storage.catalog import aliases
from b4pn.storage.json_io import read as read_json
from b4pn.storage.preferences import settings, weights


class SupplyMatcher(Matcher):
    """Адаптер к файловому каталогу и сохранённым снимкам поставки."""

    def __init__(self, path, virtual_only, mappings, ignored=None, real_only=False, config=None):
        cfg = config[2] if config and len(config) > 2 else load_knowledge(path)
        minimum, field_weights = config[:2] if config else (settings(path)[1], weights(path))
        super().__init__(
            read_json(path),
            virtual_only=virtual_only,
            real_only=real_only,
            mappings=mappings,
            ignored=ignored,
            config=cfg,
            minimum=minimum,
            weights=field_weights,
            aliases=aliases(path),
        )


def explain(path, job, name):
    """Повторяем отбор для одной позиции, не меняя результат поставки."""
    matcher = SupplyMatcher(path, job.virtual_only, job.mappings, job.ignored, job.real_only, job.config)
    review = {}
    matcher.resolve(name, 0, review, None)
    hits = review[name]["hits"]
    if review[name]["nameMatches"]:
        steps = [f"PN {code} · {label}" for code, label in review[name]["nameMatches"].items()]
        steps.append(f"Итог автоподбора до применения памяти — {len(hits)}")
        return dict(steps=steps, near=[], query={})
    hints = review[name].get("suggestions", [])
    try:
        clean, maker = matcher.dictionary.translate(name)
        query = query_specs(clean)
        if maker:
            query["maker"] = maker
    except ValueError as exc:
        return dict(steps=[str(exc)], near=[], query={})
    kind = query.get("kind")
    pool = [
        x
        for x in matcher.catalog.values()
        if (not job.virtual_only or pn.is_virtual(x["pn"]))
        and (not job.real_only or not pn.is_virtual(x["pn"]))
    ]
    steps = [f"Каталог — {len(matcher.catalog)}", f"После фильтра PN — {len(pool)}"]
    near = []
    if query.get("marking") or kind in pn.CHIPS:
        steps.append(
            f"Маркировка — {query.get('marking') or 'не найдена'}. Порог подсказок {matcher.minimum}%. Подсказок — {len(hints)}"
        )
    elif kind in FIELDS:
        pool = [r for r in pool if r.get("specs", {}).get("kind") == kind]
        steps.append(f"{kind} — {len(pool)}")
        modes = job.ignored.get(kind, {})
        active = [k for k in FIELDS[kind] if k in query and modes.get(k) != "ignore"]
        for r in pool:
            score, diff = compare_specs(query, r["specs"], job.ignored, matcher.weights)
            if score and any(v is not None or modes.get(k) == "strict" for k, v in diff.items()):
                near.append(dict(pn=r["pn"], score=score, diff=diff))
        near.sort(key=lambda x: (-x["score"], x["pn"]))
        for k in active:
            missing = modes.get(k, DEFAULT_MODE) == "missing"
            pool = [
                r
                for r in pool
                if pn.comparable(r["specs"]).get(k) == query[k] or (missing and k not in r["specs"])
            ]
            steps.append(f"{pn.LABEL[k]} — {len(pool)}" + (" (включая пропуски)" if missing else ""))
        if not active:
            steps.append("Нет включённых параметров для сравнения")
    else:
        steps.append("Тип не определён.")
    required = review[name]["required"]
    if required:
        fields = ", ".join(pn.LABEL.get(field, field) for field in required)
        steps.append(
            f"Обязательно заполнены и совпадают ({fields}) — "
            + str(
                sum(
                    all(
                        query.get(field) and r.get("specs", {}).get(field) == query[field]
                        for field in required
                    )
                    for r in pool
                )
            )
        )
    if matcher.cfg.get("pool_preference") in ("virtual", "real"):
        label = "виртуальные" if matcher.cfg["pool_preference"] == "virtual" else "невиртуальные"
        steps.append(f"Приоритет PN — {label}. При отсутствии совпадений рассматривается второй пул.")
    if review[name]["missing"]:
        steps.append(f"Запомненный PN {review[name]['missing']} отсутствует в каталоге. Требуется проверка.")
    steps.append(f"Итог автоподбора до применения памяти — {len(hits)}")
    return dict(steps=steps, near=near[:5] if not hits else [], query=query)
