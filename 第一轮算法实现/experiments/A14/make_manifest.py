#!/usr/bin/env python3
"""Write experiments/A14/file_manifest.sha256 for every A14-owned file."""

from __future__ import annotations

import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
OUT = Path(__file__).resolve().parent / "file_manifest.sha256"


def _iter() -> list[Path]:
    paths: list[Path] = []
    for base in (ROOT / "smartmuscle" / "performance", ROOT / "tests" / "unit" / "A14",
                 ROOT / "configs" / "A14"):
        paths.extend(p for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    experiments = ROOT / "experiments" / "A14"
    paths.extend(
        p for p in experiments.rglob("*")
        if p.is_file() and p.name not in {"file_manifest.sha256", "scope_audit.json"} and "__pycache__" not in p.parts
    )
    for extra in (ROOT / "docs" / "modules" / "A14.md",
                  ROOT / "reports" / "handoff" / "A14_交接报告.md"):
        if extra.exists():
            paths.append(extra)
    return sorted(paths)


def main() -> int:
    lines = []
    for path in _iter():
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        lines.append(f"{digest}  {path.relative_to(ROOT).as_posix()}")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {len(lines)} entries to {OUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
