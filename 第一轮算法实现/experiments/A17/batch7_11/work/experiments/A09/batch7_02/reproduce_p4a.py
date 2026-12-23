"""Batch 7 review 02 - reproduce P4a: a stale full snapshot retires the new pair.

Mirrors reports/codex_review/batch7_02/edge.py (A09 case only) on the current
A09 code (A09-B7-R1 before this repair).  Synthetic records only.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "unit" / "A09")]

import test_pairing_revision as a  # noqa: E402


def brief(result, ledger):
    view = ledger.active_reps()
    return {
        "changed": result.changed,
        "units": result.counts.event_units,
        "groups": [list(g.member_ids) for g in result.bilateral_groups],
        "receipts": [
            {
                "receipt_id": x.get("receipt_id"),
                "status": x.get("status"),
                "reason": x.get("reason"),
                "member_ids": x.get("member_ids"),
            }
            for x in result.receipt_results
        ],
        "history_count": len(view.superseded_bilateral_groups),
        "notice_count": len(ledger.recompute_notices()),
        "notice_revisions": [n.set_revision for n in ledger.recompute_notices()],
    }


def main():
    state, ledger, first, _ = a._initial_flow()
    ledger.ingest_candidates(main=[a.candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    latest = list(state.snapshot().finalized_receipts)
    out = {
        "probe": "A09 batch7_02 P4a stale full snapshot",
        "phase": "before_fix",
        "sequence": ["current(new)", "repeat(new)", "old_after_new(old)", "restore(new)"],
        "steps": {},
    }
    for key, snapshot in [
        ("current", latest),
        ("repeat", latest),
        ("old_after_new", list(first.new_receipts)),
        ("restore", latest),
    ]:
        result = ledger.replan_pairing_receipts(snapshot)
        out["steps"][key] = brief(result, ledger)
    out["reproduced"] = (
        out["steps"]["current"]["units"] == 2
        and out["steps"]["repeat"]["units"] == 2
        and out["steps"]["old_after_new"]["units"] == 3
        and out["steps"]["old_after_new"]["groups"] == []
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
