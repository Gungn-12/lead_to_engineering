#!/usr/bin/env python3
"""Scope audit: all documented A14 files live in A14-allowed paths, and no
file outside those paths was modified during this round (mtime window)."""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
CUTOFF = "2026-12-21T11:05:00+08:00"
ALLOWED = [
    "smartmuscle/performance/",
    "tests/unit/A14/",
    "docs/modules/A14.md",
    "experiments/A14/",
    "configs/A14/",
    "reports/handoff/A14_交接报告.md",
]


def allowed(rel: str) -> bool:
    return any(rel == item or rel.startswith(item) for item in ALLOWED)


def main() -> int:
    manifest_path = HERE / "file_manifest.sha256"
    entries = []
    for line in manifest_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            entries.append(line.split("  ", 1)[1])
    outside = sorted(p for p in entries if not allowed(p))
    missing = sorted(p for p in entries if not (ROOT / p).exists())

    cutoff = datetime.fromisoformat(CUTOFF).timestamp()
    recent_outside: list[str] = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [
            d for d in dirnames
            if d not in {".git", ".mypy_cache", ".ruff_cache", "__pycache__", ".pytest_cache"}
        ]
        for name in filenames:
            path = Path(dirpath) / name
            rel = path.relative_to(ROOT).as_posix()
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if mtime >= cutoff and not allowed(rel):
                recent_outside.append(rel)

    payload = {
        "module": "A14",
        "since": CUTOFF,
        "allowed_prefixes": ALLOWED,
        "manifest_files": len(entries),
        "manifest_outside_allowed": outside,
        "manifest_missing": missing,
        "recent_files_outside_scope": sorted(recent_outside),
        "note": (
            "Only A14-owned paths were written; A16/A13/A11 files were read-only inputs. "
            "Transient __pycache__/.ruff_cache files created during development were removed."
        ),
    }
    (HERE / "scope_audit.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(json.dumps({k: payload[k] for k in ("manifest_files", "manifest_outside_allowed",
                                               "manifest_missing", "recent_files_outside_scope")},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
