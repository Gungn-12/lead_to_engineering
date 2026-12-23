#!/usr/bin/env python3
"""Recompute every path+sha256 reference in the batch-8 baseline digest.

Read-only: writes only baseline_refs_recheck.json in this batch's own D.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
D = Path(__file__).resolve().parent
DIGEST = E / "experiments/A00/batch7_integration/batch8_baseline_digest.v1.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def find_refs(node: Any, path: str = "") -> list[tuple[str, dict[str, Any]]]:
    found: list[tuple[str, dict[str, Any]]] = []
    if isinstance(node, dict):
        if isinstance(node.get("path"), str) and isinstance(node.get("sha256"), str):
            found.append((path, node))
        for key in node:
            found.extend(find_refs(node[key], f"{path}.{key}".lstrip(".")))
    elif isinstance(node, list):
        for index, value in enumerate(node):
            found.extend(find_refs(value, f"{path}[{index}]".lstrip(".")))
    return found


def main() -> int:
    doc = json.loads(DIGEST.read_text(encoding="utf-8"))
    refs = find_refs(doc)
    rows: list[dict[str, Any]] = []
    for pointer, ref in refs:
        rel = ref["path"]
        target = E / rel
        exists = target.is_file()
        actual = sha(target) if exists else None
        rows.append(
            {
                "pointer": pointer,
                "path": rel,
                "expected_sha256": ref["sha256"],
                "actual_sha256": actual,
                "exists": exists,
                "match": exists and actual == ref["sha256"],
            }
        )
    mismatch = [row for row in rows if not row["match"]]
    missing = [row for row in rows if not row["exists"]]
    result = {
        "schema_version": "a16.batch7_13.baseline_refs_recheck.v1",
        "role": "A16",
        "batch": "batch7_13",
        "checked_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "cwd": os.getcwd(),
        "digest": str(DIGEST.relative_to(E)),
        "digest_sha256": sha(DIGEST),
        "reference_count": len(rows),
        "matched_count": len(rows) - len(mismatch),
        "mismatched_count": len(mismatch),
        "missing_count": len(missing),
        "all_refs_ok": not mismatch and not missing,
        "mismatched": [
            {
                "pointer": row["pointer"],
                "path": row["path"],
                "expected": row["expected_sha256"],
                "actual": row["actual_sha256"],
            }
            for row in mismatch
        ],
        "missing": [row["path"] for row in missing],
        "rows": rows,
    }
    (D / "baseline_refs_recheck.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    print(
        json.dumps(
            {
                "refs": len(rows),
                "matched": result["matched_count"],
                "mismatched_count": len(mismatch),
                "missing_count": len(missing),
                "mismatched_paths": [r["path"] for r in mismatch],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
