"""Запуск интерфейса или разбор строки из командной строки."""
import json
import sys

from b4pn.parsing import parse
from b4pn.storage.data_paths import prepare


if __name__ == "__main__":
    prepare()
    if len(sys.argv) > 1:
        print(json.dumps(parse(" ".join(sys.argv[1:])), ensure_ascii=False, indent=2))
    else:
        from b4pn.web.webapp import run

        run()
