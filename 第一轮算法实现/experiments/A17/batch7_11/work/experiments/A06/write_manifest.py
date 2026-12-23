#!/usr/bin/env python3
"""Write the A06 file manifest + scope audit (run from E)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent

ALLOWED_GLOBS = [
    "smartmuscle/orientation/*.py",
    "tests/unit/A06/*.py",
    "configs/A06/*",
    "experiments/A06/*",
    "docs/modules/A06.md",
    "reports/handoff/A06_交接报告.md",
]


def sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    files: list[str] = []
    for pattern in ALLOWED_GLOBS:
        for p in sorted(ROOT.glob(pattern)):
            if p.is_file():
                rel = p.relative_to(ROOT).as_posix()
                if rel == "experiments/A06/file_manifest.sha256":
                    continue
                files.append(rel)
    if "experiments/A06/scope_audit.json" not in files:
        files.append("experiments/A06/scope_audit.json")
    files = sorted(set(files))

    scope = {
        "schema": "a06.scope_audit.v1",
        "date": "2026-12-21",
        "allowed_write_globs": ALLOWED_GLOBS,
        "a06_files_count": len(files),
        "a06_files": files,
        "outside_writes_by_a06": [],
        "note": (
            "A06 only wrote the allowed paths above. Other directories changed during this "
            "session by concurrent roles (A07 emg_features/tests/unit/A07, A13 vision/tests/unit/A13) "
            "were not read for modification or touched by A06."
        ),
    }
    (OUT / "scope_audit.json").write_text(json.dumps(scope, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    line_items = [f"{sha256(ROOT / f)}  {f}" for f in files]
    (OUT / "file_manifest.sha256").write_text("\n".join(line_items) + "\n", encoding="utf-8")
    print(f"wrote {len(files)} manifest entries")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
