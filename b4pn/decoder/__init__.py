"""Публичный API дешифратора MPN."""
from .core import check, decode, validate
from .library import process

__all__ = ["check", "decode", "validate", "process"]
