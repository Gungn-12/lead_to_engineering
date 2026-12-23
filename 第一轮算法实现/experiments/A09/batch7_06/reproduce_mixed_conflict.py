"""Batch 7_06 - reproduce A09 Spec3: sync group + alternating relation share group id.

Mirrors reports/codex_review/batch7_06/extra.py (A09 cases only) on the
current A09-B7-R4 code before the fix.  Synthetic in-memory only.
"""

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
    out = {"probe": "A09 batch7_06 mixed-mode same group_event_id before fix", "phase": "before_fix", "cases": {}}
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
            out["cases"][api + "_" + style] = {
                "before": before,
                "after": after,
                "changed": v.changed,
                "notes": list(v.notes),
                "receipts": [dict(x) for x in v.receipt_results],
            }
    out["reproduced"] = any(
        (not (c["before"] == c["after"])) and c["changed"]
        for k, c in out["cases"].items()
        if "conflict" in k
    )
    print(json.dumps(out, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
