"""Write batch7_15 manifest relative to E: modified files + D evidence, excluding manifest/tmp."""

from __future__ import annotations

import hashlib
from pathlib import Path

D = Path(__file__).resolve().parent
ROOT = D.parents[2]
EXTRA_MODIFIED = [
    "smartmuscle/repetitions/ledger.py",
    "tests/unit/A09/test_pairing_revision.py",
    "docs/modules/A09.md",
    "reports/handoff/A09_交接报告.md",
]


def main():
    files = []
    for rel in EXTRA_MODIFIED:
        p = ROOT / rel
        if p.is_file():
            files.append(p)
    for p in D.rglob("*"):
        rel = p.relative_to(D)
        if p.is_file() and rel.parts[0] != "tmp" and rel.name != "file_manifest.sha256":
            files.append(p)
    unique = sorted(set(files))
    lines = []
    for p in unique:
        lines.append(f"{hashlib.sha256(p.read_bytes()).hexdigest()}  {p.relative_to(ROOT).as_posix()}\n")
    (D / "file_manifest.sha256").write_text("".join(lines), encoding="utf-8")
    print(f"wrote {D / 'file_manifest.sha256'} ({len(unique)} files, relative to E)")


if __name__ == "__main__":
    main()
