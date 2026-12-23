"""Hash the read-only inputs used by the batch7_13 A09 probe (before/after)."""

from __future__ import annotations

import datetime
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]

INPUTS = [
    "00_任务管理/DeepSeek任务书/A09_连做拆分与统一计次.md",
    "smartmuscle/repetitions/__init__.py",
    "smartmuscle/repetitions/config.py",
    "smartmuscle/repetitions/evidence.py",
    "smartmuscle/repetitions/grouping.py",
    "smartmuscle/repetitions/ledger.py",
    "smartmuscle/repetitions/models.py",
    "smartmuscle/coordination/__init__.py",
    "smartmuscle/coordination/models.py",
    "smartmuscle/coordination/pairing.py",
    "smartmuscle/coordination/state.py",
    "tests/unit/A09/test_pairing_revision.py",
    "tests/unit/A09/test_a15_pairing_integration.py",
    "tests/unit/A09/test_bilateral_receipt.py",
    "tests/integration/a18_acceptance/batch6.py",
    "experiments/A15/reproduce_a09_integration.py",
    "reports/codex_review/batch7_13/history_probe.py",
    "reports/codex_review/batch7_13/history_probe.json",
    "reports/codex_review/batch7_13/A00集成复核验收.md",
    "experiments/A00/batch7_12/historical_failures.json",
]


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "readonly_input_sha_before.json"
    rows = {}
    for rel in INPUTS:
        path = ROOT / rel
        rows[rel] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "size": path.stat().st_size,
        }
    out = {
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "root": str(ROOT),
        "files": rows,
    }
    target_path = Path(__file__).resolve().parent / target
    target_path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {target_path} ({len(rows)} files)")


if __name__ == "__main__":
    main()
