"""Hash source/test/review files before and after the batch7_14 A09 repair."""

from __future__ import annotations

import datetime
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
TARGETS = [
    "smartmuscle/repetitions/__init__.py",
    "smartmuscle/repetitions/config.py",
    "smartmuscle/repetitions/errors.py",
    "smartmuscle/repetitions/evidence.py",
    "smartmuscle/repetitions/grouping.py",
    "smartmuscle/repetitions/historical.py",
    "smartmuscle/repetitions/ledger.py",
    "smartmuscle/repetitions/models.py",
    "smartmuscle/repetitions/splitting.py",
    "smartmuscle/coordination/pairing.py",
    "smartmuscle/coordination/state.py",
    "smartmuscle/coordination/models.py",
    "tests/unit/A09/test_pairing_revision.py",
    "tests/unit/A09/test_a15_pairing_integration.py",
    "tests/unit/A09/test_bilateral_receipt.py",
    "tests/unit/A15/test_a09_receipts.py",
    "docs/modules/A09.md",
    "reports/codex_review/batch7_14/pair.py",
    "reports/codex_review/batch7_14/verify.py",
    "reports/codex_review/batch7_14/pair.json",
    "reports/codex_review/batch7_14/verify.json",
    "reports/codex_review/batch7_14/五角色并行核验验收.md",
]


def main():
    target = sys.argv[1]
    rows = {}
    for rel in TARGETS:
        p = ROOT / rel
        rows[rel] = {"sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "size": p.stat().st_size}
    out = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "root": str(ROOT),
        "files": rows,
    }
    (Path(__file__).resolve().parent / target).write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"wrote {target}: {len(rows)} files")


if __name__ == "__main__":
    main()
