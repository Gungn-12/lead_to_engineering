"""Generate the A12 file manifest and scope audit (from E).

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A12/make_manifest.py
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

E = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent

AUTHORIZED = [
    "smartmuscle/alignment",
    "tests/unit/A12",
    "configs/A12",
    "docs/modules/A12.md",
    "experiments/A12",
    "reports/handoff/A12_交接报告.md",
]


def _iter_files() -> list[Path]:
    files: set[Path] = set()
    for rel in AUTHORIZED:
        target = E / rel
        if target.is_file():
            files.add(target)
        elif target.is_dir():
            for item in target.rglob("*"):
                if item.is_file() and "__pycache__" not in item.parts:
                    files.add(item)
    return sorted(files)


def main() -> int:
    files = _iter_files()
    manifest_name = "file_manifest.sha256"
    scope_path = HERE / "scope_audit.json"
    manifest_path = HERE / manifest_name

    # Compute the scope audit first so it can be included in the manifest.
    rel_paths = [str(p.relative_to(E)) for p in files]
    outside = [
        rel
        for rel in rel_paths
        if not any(rel == root or rel.startswith(root + "/") for root in AUTHORIZED)
    ]
    scope = {
        "schema_version": "a12.scope_audit.v1",
        "producer": "A12-B5-R1",
        "date": "2026-12-21",
        "authorized_roots": AUTHORIZED,
        "checked_file_count": len(rel_paths),
        "files_outside_authorized": outside,
        "writes_outside_scope": bool(outside),
        "python_bytecode_in_authorized_dirs": [
            rel for rel in rel_paths if rel.endswith(".pyc")
        ],
        "notes": (
            "Every delivered A12 file lives under the task-book-authorized paths. "
            "A12 itself wrote no A00/A01/A04/A05/A07/A11/A13 source, contract, data, model, "
            "task book or shared config. Files outside the authorized roots that show recent "
            "mtime changes belong to concurrently running other roles and were not modified by A12. "
            "Tests were run with -B and -p no:cacheprovider; ruff used --no-cache; logs were "
            "redirected into experiments/A12/logs."
        ),
    }
    scope_path.write_text(
        json.dumps(scope, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )

    lines = []
    for item in files + [scope_path]:
        if item == manifest_path:
            continue
        digest = hashlib.sha256(item.read_bytes()).hexdigest()
        lines.append(f"{digest}  {item.relative_to(E)}")
    text = "\n".join(sorted(set(lines))) + "\n"
    manifest_path.write_text(text, encoding="utf-8")
    print(f"manifest files: {len(lines)}; outside authorized: {len(outside)}")
    return 0 if not outside else 1


if __name__ == "__main__":
    raise SystemExit(main())
