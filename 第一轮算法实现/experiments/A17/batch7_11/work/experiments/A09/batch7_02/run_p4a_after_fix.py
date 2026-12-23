"""Batch 7 review 02 - P4a after-fix replay (stale full snapshot rejected)."""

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
        "completed": result.counts.completed_roundtrip,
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
        "notes": list(result.notes),
        "history_count": len(view.superseded_bilateral_groups),
        "notice_count": len(ledger.recompute_notices()),
    }


def main():
    state, ledger, first, _ = a._initial_flow()
    ledger.ingest_candidates(main=[a.candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    latest = list(state.snapshot().finalized_receipts)
    out = {
        "probe": "A09 batch7_02 P4a after-fix replay",
        "status": "pending",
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
    out["both_api_second_check"] = brief(
        ledger.ingest_pairing_receipts(list(first.new_receipts), replace_existing=True),
        ledger,
    )
    repeat = out["steps"]["repeat"]
    old = out["steps"]["old_after_new"]
    checks = {
        "current_units_2": out["steps"]["current"]["units"] == 2,
        "repeat_no_change": repeat["changed"] is False,
        "old_after_new_no_change": old["changed"] is False,
        "old_after_new_units_still_2": old["units"] == 2,
        "old_after_new_group_preserved": old["groups"] == [["rep-L1", "rep-R2"]],
        "old_after_new_no_spurious_history": old["history_count"] == repeat["history_count"],
        "old_after_new_no_spurious_notice": old["notice_count"] == repeat["notice_count"],
        "stale_rejection_noted": any("stale_pairing_snapshot_rejected" in n for n in old["notes"]),
        "restore_no_change": out["steps"]["restore"]["changed"] is False,
        "both_apis_reject_stale": out["both_api_second_check"]["changed"] is False
        and out["both_api_second_check"]["units"] == 2,
    }
    out["checks"] = checks
    out["checks_passed"] = sum(1 for v in checks.values() if v)
    out["checks_total"] = len(checks)
    out["status"] = "pass" if all(checks.values()) else "fail"
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
