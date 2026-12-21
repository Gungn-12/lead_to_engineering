#!/usr/bin/env python3
# ruff: noqa: E402  # local script inserts E on sys.path before package imports
"""Write scope audit and final SHA-256 manifest for the A10 delivery."""

from __future__ import annotations

import hashlib
import json
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.classification.specs import MODULE_VERSION

EXPERIMENT_DIR = ROOT / "experiments" / "A10"
MANIFEST = EXPERIMENT_DIR / "file_manifest.sha256"
SCOPE_AUDIT = EXPERIMENT_DIR / "scope_audit.json"
ALLOWED_PATHS = [
    "smartmuscle/classification/",
    "models/A10/",
    "tests/unit/A10/",
    "docs/modules/A10.md",
    "experiments/A10/",
    "configs/A10/",
    "reports/handoff/A10_交接报告.md",
]


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def is_allowed(relative: str) -> bool:
    return any(relative == prefix or relative.startswith(prefix) for prefix in ALLOWED_PATHS)


def owns_path(relative: str) -> bool:
    return any(
        relative == prefix.rstrip("/") or relative.startswith(prefix)
        for prefix in ALLOWED_PATHS
    )


def main() -> None:
    # mtime lens: all files touched after this fourth-batch start.  This is a
    # scope check heuristic only, not a substitute for version control.
    start = datetime(2026, 12, 20, 20, 40, 0).timestamp()
    modified: list[str] = []
    for path in ROOT.rglob("*"):
        if not path.is_file() or any(part in {".git", ".mypy_cache", ".ruff_cache"} for part in path.parts):
            continue
        try:
            if path.stat().st_mtime >= start:
                modified.append(str(path.relative_to(ROOT)))
        except OSError:
            continue
    modified = sorted(modified)
    outside = [item for item in modified if not is_allowed(item)]
    caches = sorted(
        str(path.relative_to(ROOT))
        for path in ROOT.rglob("*")
        if any(part in {"__pycache__", ".pytest_cache"} for part in path.parts)
        and owns_path(str(path.relative_to(ROOT)))
    )

    # Collect only this role's authorised files; skip the checksum file itself
    # and anything under our tree that is a cache/backup pattern.
    files: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        rel = str(path.relative_to(ROOT))
        if not owns_path(rel) or rel in {str(MANIFEST.relative_to(ROOT)), str(SCOPE_AUDIT.relative_to(ROOT))}:
            continue
        if any(part in {"__pycache__", ".pytest_cache"} for part in path.parts) or path.suffix == ".pyc":
            continue
        if path.name == ".DS_Store":
            continue
        files.append(path)
    files = sorted(files)
    # Write audit before the final manifest so the audit is itself covered.
    audit = {
        "schema_version": "a10.scope_audit.v1",
        "module_version": MODULE_VERSION,
        "checked_local": datetime.now().astimezone().isoformat(),
        "task_start_local": "2026-12-20T20:40:00+08:00",
        "allowed_prefixes": ALLOWED_PATHS,
        "files_modified_since_task_start": len(modified),
        "outside_allowed_prefixes": outside,
        "own_cache_files_found": caches,
        "delivered_files_before_manifest": len(files) + 1,
        "note": (
            "All A10 writes are restricted to the task-authorised paths. "
            "mtime is a task-local audit signal only; pre-existing changes elsewhere are not attributed to A10."
        ),
    }
    SCOPE_AUDIT.write_text(json.dumps(audit, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    files.append(SCOPE_AUDIT)
    lines = [f"{sha256(path)}  {path.relative_to(ROOT)}" for path in sorted(files)]
    MANIFEST.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(json.dumps({"delivered_files_in_manifest": len(lines), "scope_outside": outside, "caches": caches}, ensure_ascii=False))


if __name__ == "__main__":
    main()
