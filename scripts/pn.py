"""Разобрать наименование без чтения и миграции данных."""

import json
import sys

from b4pn.domain import parse

if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit("Укажите наименование компонента.")
    print(json.dumps(parse(" ".join(sys.argv[1:])), ensure_ascii=False, indent=2))
