"""Подключение дешифратора MPN к каталогу приложения."""

from functools import partial

from b4pn import domain as pn
from b4pn.domain.comparison import fits
from b4pn.domain.knowledge import Dictionary
from b4pn.domain.schema import FIELDS, PRIMARY
from b4pn.knowledge.dictionary import config
from b4pn.paths import sibling
from b4pn.storage import rules as decoder
from b4pn.storage.json_io import read as read_json
from b4pn.storage.preferences import preferences


def candidates(path, specs, mode):
    kind = specs["kind"]
    modes = preferences(path).get(kind, {})
    fields = FIELDS[kind] + pn.DESCRIPTIVE.get(kind, [])
    wanted = {k: specs[k] for k in fields if k in specs and modes.get(k) != "ignore"}
    cfg = config(path)
    dictionary = Dictionary(cfg)
    required = cfg["required"].get(kind, [])
    hits = []
    if not wanted:
        raise ValueError("Включите для сравнения хотя бы одну расшифрованную характеристику.")
    for row in read_json(path):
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
    return decoder.process(sibling(path, "decoders.json"), data, match_candidates=partial(candidates, path))
