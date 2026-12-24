"""Вычисления без сервера, Excel и пользовательских данных."""

from .classification import classify
from .comparison import compare_specs, fits, marking_diff, marking_rank, normalize_rules, normalize_weights
from .matching import DEFAULT_SIMILARITY, Markings, Matcher, search
from .mpn import check, decode, validate
from .parser import (
    CHIPS,
    CONNECTOR,
    DESCRIPTIVE,
    MODEL_ONLY,
    PARSERS,
    marking_family,
    parse,
    parse_marked_component,
    quartz_kind,
    query_marking,
    with_marking,
)
from .schema import LABEL, UNITS, comparable, is_virtual, number

__all__ = [
    "Matcher",
    "LABEL",
    "UNITS",
    "comparable",
    "number",
    "is_virtual",
    "quartz_kind",
    "CHIPS",
    "CONNECTOR",
    "DEFAULT_SIMILARITY",
    "DESCRIPTIVE",
    "MODEL_ONLY",
    "Markings",
    "marking_diff",
    "marking_family",
    "marking_rank",
    "parse_marked_component",
    "query_marking",
    "with_marking",
    "parse",
    "search",
    "PARSERS",
    "classify",
    "compare_specs",
    "fits",
    "normalize_weights",
    "normalize_rules",
    "check",
    "decode",
    "validate",
]
