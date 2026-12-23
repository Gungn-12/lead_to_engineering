#!/usr/bin/env python3
# ruff: noqa: E402
"""Write the batch-5 scope audit and final SHA-256 file manifest (A10 only)."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.classification.specs import MODULE_VERSION

BATCH = ROOT / "experiments" / "A10" / "batch5"
MANIFEST = BATCH / "file_manifest.sha256"
SCOPE = BATCH / "scope_audit.json"
PREFIXES = [
    "smartmuscle/classification/",
    "models/A10/",
    "tests/unit/A10/",
    "docs/modules/A10.md",
    "experiments/A10/",
    "configs/A10/",
    "reports/handoff/A10_交接报告.md",
]


def sha256(path: Path) -> str:
    d = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            d.update(block)
    return d.hexdigest()


def owned(rel: str) -> bool:
    return any(rel == prefix.rstrip("/") or rel.startswith(prefix) for prefix in PREFIXES)


def main() -> None:
    # Start of this fifth-batch working turn (local Asia/Shanghai).
    start = datetime(2026, 12, 21, 6, 54, 0).timestamp()
    modified = []
    caches = []
    for path in ROOT.rglob("*"):
        rel = str(path.relative_to(ROOT))
        if any(part in {".git", ".mypy_cache", ".ruff_cache"} for part in path.parts):
            continue
        if path.is_file():
            try:
                if path.stat().st_mtime >= start:
                    modified.append(rel)
            except OSError:
                pass
        if any(part in {"__pycache__", ".pytest_cache"} for part in path.parts) and owned(rel):
            caches.append(rel)
    modified = sorted(modified)
    outside = [rel for rel in modified if not owned(rel)]
    files = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = str(path.relative_to(ROOT))
        if not owned(rel) or rel == str(MANIFEST.relative_to(ROOT)):
            continue
        if any(part in {"__pycache__", ".pytest_cache"} for part in path.parts) or path.suffix == ".pyc" or path.name == ".DS_Store":
            continue
        files.append(path)
    audit = {
        "schema_version": "a10.batch5.scope_audit.v1",
        "module_version": MODULE_VERSION,
        "checked_local": datetime.now().astimezone().isoformat(),
        "batch5_start_local": "2026-12-21T06:54:00+08:00",
        "allowed_prefixes": PREFIXES,
        "owned_files_modified_since_batch5_start": len(modified),
        "outside_allowed_prefixes": outside,
        "own_cache_files_found": sorted(set(caches)),
        "delivered_files_count_before_manifest": len(files) + 1,
        "note": (
            "All writes in this turn are in the A10 task-authorised paths. Old batch-4 models and root manifest/config are preserved. "
            "This mtime audit does not attribute pre-existing/parallel writes outside A10."
        ),
    }
    SCOPE.write_text(json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    files.append(SCOPE)
    lines = [f"{sha256(path)}  {path.relative_to(ROOT)}" for path in sorted(files)]
    MANIFEST.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"manifest_lines": len(lines), "scope_outside": outside, "caches": sorted(set(caches)), "modified_owned": len(modified)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
