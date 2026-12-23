"""Публичный API дешифратора MPN."""
from .core import check, decode, validate
from .library import process

__version__ = "0.1.0"
__all__ = ["check", "decode", "validate", "process"]
