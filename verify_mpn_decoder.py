"""Verify the vendored MPN decoder against the release manifest."""

import argparse
import ast
import hashlib
import json
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parent
PACKAGE = ROOT / "mpn_decoder"
LOCK = ROOT / "mpn_decoder.lock.json"


def digest(data):
    # Git can check out these text files with CRLF on Windows.
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def verify(lock):
    files = {
        path.relative_to(ROOT).as_posix(): digest(path.read_bytes())
        for path in PACKAGE.rglob("*")
        if path.is_file() and "__pycache__" not in path.parts
    }
    if files != lock["files"]:
        changed = sorted(name for name in files.keys() | lock["files"].keys()
                         if files.get(name) != lock["files"].get(name))
        raise SystemExit("MPN decoder does not match the locked release: " + ", ".join(changed))
    module = ast.parse((PACKAGE / "__init__.py").read_text(encoding="utf-8"))
    version = next(
        ast.literal_eval(node.value)
        for node in module.body if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == "__version__" for target in node.targets)
    )
    if lock["tag"] != f"mpn-decoder-v{version}":
        raise SystemExit("MPN decoder version does not match the locked release tag.")
    print(f"MPN decoder matches {lock['tag']}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, help="Official release ZIP used to refresh the pin")
    parser.add_argument("--tag", help="Tag of the release that provides the ZIP")
    args = parser.parse_args()
    if bool(args.archive) != bool(args.tag):
        parser.error("--archive and --tag must be provided together")
    if args.archive:
        with ZipFile(args.archive) as archive:
            lock = {
                "tag": args.tag,
                "archive": args.archive.name,
                "archive_sha256": hashlib.sha256(args.archive.read_bytes()).hexdigest(),
                "files": {name: digest(archive.read(name)) for name in sorted(archive.namelist())
                          if not name.endswith("/")},
            }
        verify(lock)
        LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")
    else:
        verify(json.loads(LOCK.read_text(encoding="utf-8")))
