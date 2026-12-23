"""Create D/file_manifest.sha256 relative to E, excluding itself and tmp."""

from __future__ import annotations

import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
MANIFEST = HERE / "file_manifest.sha256"
TMP = (HERE / "tmp").resolve()


def main() -> None:
    rows = []
    for path in sorted(HERE.rglob("*")):
        if not path.is_file() or path.resolve() == MANIFEST.resolve():
            continue
        if TMP in path.resolve().parents:
            continue
        relative = path.relative_to(ROOT).as_posix()
        rows.append(f"{hashlib.sha256(path.read_bytes()).hexdigest()}  {relative}")
    MANIFEST.write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"batch7_14 manifest entries: {len(rows)}")


if __name__ == "__main__":
    main()
