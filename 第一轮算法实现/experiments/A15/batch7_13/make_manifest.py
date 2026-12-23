"""Write SHA-256 for all files under D except tmp/ and the manifest itself."""

from __future__ import annotations

import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
EXCLUDED_DIRS = {(HERE / "tmp").resolve()}


def main() -> None:
    manifest = HERE / "file_manifest.sha256"
    rows = []
    for path in sorted(HERE.rglob("*")):
        if not path.is_file():
            continue
        if path.resolve() == manifest.resolve():
            continue
        if any(directory in path.resolve().parents for directory in EXCLUDED_DIRS):
            continue
        relative = path.relative_to(ROOT).as_posix()
        rows.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {relative}")
    manifest.write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"batch7_13 manifest entries: {len(rows)}")


if __name__ == "__main__":
    main()
