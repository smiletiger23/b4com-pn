"""Корень ресурсов в исходниках и во временном каталоге PyInstaller."""
from pathlib import Path

RESOURCE_ROOT = Path(__file__).resolve().parents[1]
