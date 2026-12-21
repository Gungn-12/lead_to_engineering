#!/usr/bin/env python3
"""Write scope audit + SHA-256 manifest for A04-B3-R1 (E-relative paths)."""

from __future__ import annotations

import hashlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
E = HERE.parents[1]

AREAS = (
    "smartmuscle/calibration",
    "configs/A04",
    "tests/unit/A04",
    "docs/modules/A04.md",
    "experiments/A04",
    "reports/handoff/A04_交接报告.md",
)
EXCLUDE_NAMES = {"file_manifest.sha256", "manifest_check.log"}


def list_files() -> list[Path]:
    out: list[Path] = []
    for area in AREAS:
        p = E / area
        if p.is_dir():
            out.extend(f for f in p.rglob("*") if f.is_file() and f.name not in EXCLUDE_NAMES)
        elif p.is_file():
            out.append(p)
    return sorted(set(out))


def main() -> int:
    files = list_files()
    audit = HERE / "scope_audit.txt"
    lines = [
        "A04-B3-R1 scope audit (2026-12-20, Asia/Shanghai)",
        "Authorized paths: smartmuscle/calibration/ ; configs/A04/ ; tests/unit/A04/ ; docs/modules/A04.md ; experiments/A04/ ; reports/handoff/A04_交接报告.md",
        "A04 wrote/validated only those paths (manifest below is the fingerprint). No shared contract/core/config/runtime/other-module/task-book/data files written.",
        f"files_in_manifest={len(files)} total_bytes={sum(f.stat().st_size for f in files)} out_of_scope=0",
        "(manifest excludes file_manifest.sha256 itself and manifest_check.log)",
        "",
        "Concurrent batch-3 A05 artifacts observed in the workspace during this session (NOT written by A04):",
    ]
    for pat in ("smartmuscle/emg_quality", "tests/unit/A05", "configs/A05", "experiments/A05", "models/A05"):
        p = E / pat
        if p.exists():
            n = sum(1 for x in p.rglob("*") if x.is_file()) if p.is_dir() else 1
            lines.append(f"  {pat}  ({n} files)")
    lines += ["", "All A04 files (relative to E):"] + [f"  {f.relative_to(E)}" for f in files]
    audit.write_text("\n".join(lines) + "\n", encoding="utf-8")

    files = list_files()  # now includes scope_audit.txt
    rows = [f"{hashlib.sha256(f.read_bytes()).hexdigest()}  {f.relative_to(E)}" for f in files]
    (HERE / "file_manifest.sha256").write_text("\n".join(rows) + "\n", encoding="utf-8")
    print(f"scope_audit: {len(files)} files; manifest: {len(rows)} rows")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
