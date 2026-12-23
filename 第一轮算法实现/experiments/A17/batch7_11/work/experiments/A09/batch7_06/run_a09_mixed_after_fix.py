"""Batch 7_06 A09 Spec3 after-fix replay: mixed-mode same group id rejected."""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / "tests" / "unit" / "A09")]

import test_pairing_revision as a  # noqa: E402


def state(ledger):
    view = ledger.active_reps()
    return {
        "units": view.counts.event_units,
        "groups": [list(g.member_ids) for g in view.bilateral_groups],
        "alternating": [
            {"group_event_id": r.group_event_id, "member_ids": list(r.member_ids), "mode": r.mode}
            for r in view.alternating_relations
        ],
        "history": len(view.superseded_bilateral_groups),
        "notices": len(ledger.recompute_notices()),
        "evidence": len(ledger._evidence),
        "receipt_results": [dict(x) for x in view.receipt_results],
    }


def main():
    out = {"probe": "A09 batch7_06 mixed-mode same group_event_id after fix", "phase": "after_fix", "cases": {}}
    checks = {}
    for api in ("replan", "replace"):
        for style in ("control", "conflict", "conflict_reverse"):
            _, ledger, first, snap = a._ledger_after_l1r2()
            ledger.ingest_candidates(main=[a.candidate("left", "L2", 1000.0, 2200.0)])
            orig = next(r for r in snap if r["payload"]["pairing_status"] == "paired")
            new = copy.deepcopy(orig)
            ids = ["rep-L2", "rep-R1"]
            new.update(id="aaa", source_ids=ids, interval={"start_ms": 1000.0, "end_ms": 2200.0})
            p = new["payload"]
            p.update(
                member_ids=ids,
                member_roles=dict(zip(ids, ["left", "right"])),
                left_id=ids[0],
                right_id=ids[1],
                left_revision=1,
                right_revision=1,
                left_index=1,
                right_index=0,
                left_minus_right_onset_ms=0.0,
                interval_overlap_ms=1200.0,
                interval_iou=1.0,
                match_cost=0.0,
                mode="alternating",
                summary_suggestion="keep_side_counts",
                counts_as_single_event_suggestion=False,
            )
            if style == "control":
                p["group_event_id"] = "bg-independent"
            send = (
                ledger.replan_pairing_receipts
                if api == "replan"
                else lambda r, target=ledger: target.ingest_pairing_receipts(r, replace_existing=True)
            )
            before = state(ledger)
            v = send([new, orig] if style.endswith("reverse") else [orig, new])
            after = state(ledger)
            rec = {
                "before": before,
                "after": after,
                "changed": v.changed,
                "notes": list(v.notes),
                "receipts": [dict(x) for x in v.receipt_results],
            }
            if style == "control":
                checks[api + "_control_accepts_alt"] = (
                    v.changed is True
                    and after["units"] == 3
                    and after["groups"] == [["rep-L1", "rep-R2"]]
                    and len(after["alternating"]) == 1
                    and after["alternating"][0]["group_event_id"] == "bg-independent"
                )
                repeat = send([new, orig] if style.endswith("reverse") else [orig, new])
                rec["repeat_changed"] = repeat.changed
                rec["repeat_state"] = state(ledger)
                checks[api + "_control_repeat_idempotent"] = (
                    repeat.changed is False and rec["repeat_state"] == after
                )
            else:
                checks[api + "_" + style + "_atomic"] = (
                    v.changed is False and before == after
                )
                checks[api + "_" + style + "_reason"] = any(
                    "group_event_id_conflict" in n for n in v.notes
                )
            out["cases"][api + "_" + style] = rec
    out["checks"] = checks
    out["checks_passed"] = sum(1 for x in checks.values() if x)
    out["checks_total"] = len(checks)
    out["status"] = "pass" if all(checks.values()) else "fail"
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
