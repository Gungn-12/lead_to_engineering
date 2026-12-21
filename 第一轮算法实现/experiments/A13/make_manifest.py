#!/usr/bin/env python3
"""Write experiments/A13/file_manifest.sha256 for every A13-owned artifact.

Run from E after the final edits:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A13/make_manifest.py
"""

from __future__ import annotations

import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[1]

ALLOWED_ROOTS = (
    "smartmuscle/vision",
    "tests/unit/A13",
    "configs/A13",
    "docs/modules/A13.md",
    "experiments/A13",
    "reports/handoff/A13_交接报告.md",
)
EXCLUDE = {
    "experiments/A13/file_manifest.sha256",
    "experiments/A13/manifest_check.log",
    "experiments/A13/scope_audit.json",
}


def a13_files() -> list[Path]:
    files: list[Path] = []
    for relative in ALLOWED_ROOTS:
        target = E / relative
        if target.is_file():
            files.append(target)
        elif target.is_dir():
            files.extend(p for p in target.rglob("*") if p.is_file())
    keep = []
    for path in files:
        rel = path.relative_to(E).as_posix()
        if rel in EXCLUDE or "__pycache__" in path.parts or path.suffix == ".pyc":
            continue
        keep.append(path)
    return sorted(set(keep))


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def main() -> int:
    lines = [f"{sha256(path)}  {path.relative_to(E).as_posix()}" for path in a13_files()]
    output = HERE / "file_manifest.sha256"
    output.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {output.relative_to(E)}: {len(lines)} files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
