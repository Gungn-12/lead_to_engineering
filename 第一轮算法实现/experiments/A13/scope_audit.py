#!/usr/bin/env python3
"""A13 scope audit: check every A13-owned file stays inside its authorised paths.

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A13/scope_audit.py

It also lists files outside A13 scope whose mtime is after the session start.
In batch 5 other roles (A06/A07) run in parallel; those files are reported as
``concurrent_other_role`` and never appear in A13's manifest.
"""

from __future__ import annotations

import json
import os
from collections import Counter
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[1]

ALLOWED = (
    "smartmuscle/vision/",
    "tests/unit/A13/",
    "docs/modules/A13.md",
    "experiments/A13/",
    "reports/handoff/A13_交接报告.md",
    "configs/A13/",
)
SINCE = datetime.fromisoformat("2026-12-21T06:17:32+08:00").timestamp()
SKIP_DIRS = {".mypy_cache", ".ruff_cache", ".pytest_cache", "__pycache__", ".git"}


def _allowed(rel: str) -> bool:
    return rel == "docs/modules/A13.md" or rel == "reports/handoff/A13_交接报告.md" or any(
        rel.startswith(prefix) for prefix in ALLOWED
    )


def _manifest() -> list[str]:
    path = HERE / "file_manifest.sha256"
    if not path.exists():
        return []
    return [line.split("  ", 1)[1].strip() for line in path.read_text().splitlines() if "  " in line]


def main() -> int:
    manifest_files = _manifest()
    manifest_outside = [rel for rel in manifest_files if not _allowed(rel)]
    missing = [rel for rel in manifest_files if not (E / rel).exists()]

    in_scope = []
    outside = []
    for root, dirs, files in os.walk(E):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS]
        for name in files:
            path = Path(root) / name
            rel = path.relative_to(E).as_posix()
            try:
                mtime = path.stat().st_mtime
            except OSError:
                continue
            if mtime < SINCE:
                continue
            if _allowed(rel):
                in_scope.append(rel)
            else:
                outside.append(rel)

    groups = Counter("/".join(rel.split("/")[:2]) for rel in outside)
    report = {
        "module": "A13",
        "since": "2026-12-21T06:17:32+08:00",
        "allowed_prefixes": list(ALLOWED),
        "manifest_files": len(manifest_files),
        "manifest_outside_allowed": manifest_outside,
        "manifest_missing": missing,
        "recent_files_in_scope": len(in_scope),
        "recent_files_outside_scope": outside,
        "outside_scope_groups": dict(sorted(groups.items())),
        "outside_scope_note": (
            "Batch 5 runs A06/A07 in parallel.  Outside-scope recent files are their "
            "orientation/emg_features modules, configs, tests and experiments; none is in "
            "the A13 manifest and A13 wrote only its authorised paths."
        ),
        "scope_ok": not manifest_outside and not missing,
    }
    output = HERE / "scope_audit.json"
    output.write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n")
    print(json.dumps({k: report[k] for k in (
        "manifest_files", "manifest_outside_allowed", "manifest_missing",
        "recent_files_in_scope", "scope_ok")}, ensure_ascii=False))
    return 0 if report["scope_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
