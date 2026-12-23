import sys
from pathlib import Path
from b4pn.supply.batch import match_file
from b4pn.storage.data_paths import prepare

if __name__ == "__main__":
    src = Path(sys.argv[1])
    out = src.with_name(src.stem + "_PN.xlsx")
    if out.exists():
        sys.exit("Такой файл уже есть. Переименуйте его.")
    print(match_file(src, out, prepare(), column=sys.argv[2] if len(sys.argv) > 2 else ""))
