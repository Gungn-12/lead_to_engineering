"""Batch 7 phase1 followup - A09.1a/1b after-fix replay (10 checks)."""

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
    out = {"probe": "A09 batch7_03 A09.1a/1b after fix", "phase": "after_fix", "cases": {}}
    checks = {}
    for case in ("missing_group_id", "one_member", "empty_restore"):
        for api in ("replan", "replace"):
            _, ledger, first, snap = a._ledger_after_l1r2()
            send = (
                ledger.replan_pairing_receipts
                if api == "replan"
                else lambda r, l=ledger: l.ingest_pairing_receipts(r, replace_existing=True)
            )
            z = copy.deepcopy(snap)
            if case == "empty_restore":
                z = []
            elif case == "missing_group_id":
                pair = next(r for r in z if r["payload"]["pairing_status"] == "paired")
                pair["id"] = "probe-pair"
                del pair["payload"]["group_event_id"]
            else:
                pair = next(r for r in z if r["payload"]["pairing_status"] == "paired")
                pair["id"] = "probe-pair"
                pair["payload"]["member_ids"] = ["rep-L1"]
            before = measure(ledger)
            v = send(z)
            after = measure(ledger)
            rec = {
                "before": before,
                "after": after,
                "changed": v.changed,
                "notes": list(v.notes),
                "receipts": [
                    {"status": x.get("status"), "reason": x.get("reason")}
                    for x in v.receipt_results
                ],
            }
            if case == "empty_restore":
                send(snap)
                rec["restored"] = measure(ledger)
                checks[f"{case}_{api}_withdraw_3"] = after["units"] == 3 and after["groups"] == []
                checks[f"{case}_{api}_restore_2"] = (
                    rec["restored"]["units"] == 2
                    and rec["restored"]["groups"] == [["rep-L1", "rep-R2"]]
                )
            else:
                checks[f"{case}_{api}_unchanged"] = (
                    before == after
                    and v.changed is False
                    and after["units"] == 2
                    and after["groups"] == [["rep-L1", "rep-R2"]]
                )
                checks[f"{case}_{api}_noted"] = any(
                    "stale_pairing_snapshot_rejected" in n for n in v.notes
                )
            out["cases"][f"{case}_{api}"] = rec
    out["checks"] = checks
    out["checks_passed"] = sum(1 for v in checks.values() if v)
    out["checks_total"] = len(checks)
    out["status"] = "pass" if all(checks.values()) else "fail"
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
