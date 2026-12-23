"""Batch 7 phase1 followup - reproduce A09.1a/1b before the fix.

Mirrors reports/codex_review/batch7_03/business.py (A09 cases only).
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "unit" / "A09")]

import test_pairing_revision as a  # noqa: E402


def measure(ledger):
    active = ledger.active_reps()
    return {
        "units": active.counts.event_units,
        "groups": [list(g.member_ids) for g in active.bilateral_groups],
        "history": len(active.superseded_bilateral_groups),
        "notices": len(ledger.recompute_notices()),
        "receipt_results": [dict(x) for x in active.receipt_results],
    }


def main():
    out = {"probe": "A09 batch7_03 A09.1a/1b before fix", "phase": "before_fix", "cases": {}}
    for case in ("missing_group_id", "one_member"):
        for api in ("replan", "replace"):
            _, ledger, first, snap = a._ledger_after_l1r2()
            send = (
                ledger.replan_pairing_receipts
                if api == "replan"
                else lambda r: ledger.ingest_pairing_receipts(r, replace_existing=True)
            )
            z = copy.deepcopy(snap)
            pair = next(r for r in z if r["payload"]["pairing_status"] == "paired")
            pair["id"] = "probe-pair"
            if case == "missing_group_id":
                del pair["payload"]["group_event_id"]
            else:
                pair["payload"]["member_ids"] = ["rep-L1"]
            before = measure(ledger)
            v = send(z)
            after = measure(ledger)
            out["cases"][f"{case}_{api}"] = {
                "before": before,
                "after": after,
                "changed": v.changed,
                "notes": list(v.notes),
                "receipts": [
                    {"status": x.get("status"), "reason": x.get("reason")}
                    for x in v.receipt_results
                ],
            }
    out["reproduced"] = any(
        v["before"] != v["after"] for v in out["cases"].values()
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
