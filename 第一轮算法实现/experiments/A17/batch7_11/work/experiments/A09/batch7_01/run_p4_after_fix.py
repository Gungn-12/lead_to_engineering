"""Batch 7 repair round 1 - replay the P4 T4 replan after the A09 fix.

The before-fix evidence is ``p4_reproduction_before_fix.json`` (captured with
A09-B6).  This after-fix replay uses the new revision-aware receipts and the
atomic ``replan_pairing_receipts`` API, plus the equivalent fresh rebuild.
Writes stdout only; redirect to ``p4_after_fix.json``.
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coordination import CoordinationLedger  # noqa: E402
from smartmuscle.repetitions import MODULE_VERSION, RepetitionLedger  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "a09_batch7_reproduce_p4", Path(__file__).resolve().parent / "reproduce_p4.py"
)
_p4 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_p4)


def _brief(groups):
    return [
        {
            "id": group.id,
            "group_event_id": group.group_event_id,
            "revision": group.revision,
            "status": group.status,
            "member_ids": list(group.member_ids),
            "member_roles": group.roles_mapping(),
            "start_ms": group.start_ms,
            "end_ms": group.end_ms,
            "pairing_version": group.pairing_version,
            "counts_as_single_event": group.counts_as_single_event,
        }
        for group in groups
    ]


def _notices(notices):
    return [
        {
            "notice_id": n.notice_id,
            "set_revision": n.set_revision,
            "reason": n.reason,
            "earliest_affected_ms": n.earliest_affected_ms,
            "affected_ids": list(n.affected_ids),
            "replaces": list(n.replaces),
            "creates": list(n.creates),
        }
        for n in notices
    ]


def main():
    state = CoordinationLedger(
        session_id=_p4.SESSION,
        set_id=_p4.SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": _p4.CLOCK},
    )
    for message_id, item in (
        ("r1", _p4.event("right", 1, 1000.0, prefix="rep-R")),
        ("r2", _p4.event("right", 2, 3000.0, prefix="rep-R")),
        ("l1", _p4.event("left", 1, 1020.0, prefix="rep-L")),
    ):
        state.ingest(item, message_id=message_id)
    first = state.advance_watermark(5000.0)
    ledger = _p4.make_a09()
    first_written = ledger.ingest_pairing_receipts(first.new_receipts)

    revised = state.ingest(
        _p4.event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2",
        seq=10,
    )
    leaf_update = ledger.ingest_candidates(
        main=[_p4.candidate("left", "L1", 3020.0, 4220.0, revision=2)]
    )
    snapshot_receipts = list(state.snapshot().finalized_receipts)
    replan = ledger.replan_pairing_receipts(list(reversed(snapshot_receipts)))
    replay = ledger.replan_pairing_receipts(snapshot_receipts)
    old_replay = ledger.ingest_pairing_receipts(first.new_receipts)

    fresh = RepetitionLedger(session_id=_p4.SESSION, set_id=_p4.SET)
    fresh.ingest_candidates(
        main=[
            _p4.candidate("left", "L1", 1020.0, 2220.0),
            _p4.candidate("right", "R1", 1000.0, 2200.0),
            _p4.candidate("right", "R2", 3000.0, 4200.0),
        ]
    )
    fresh.ingest_candidates(main=[_p4.candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    fresh_written = fresh.ingest_pairing_receipts(snapshot_receipts)

    payload = {
        "probe": "A09 batch7_01 P4 after-fix replay",
        "module_version": MODULE_VERSION,
        "before_fix_evidence": "p4_reproduction_before_fix.json",
        "input": {
            "R1": [1000.0, 2200.0],
            "R2": [3000.0, 4200.0],
            "L1_rev1": [1020.0, 2220.0, 1],
            "L1_rev2": [3020.0, 4220.0, 2],
        },
        "a15_revision": {
            "action": revised.action,
            "notes": list(revised.notes),
            "pairing_version": revised.pairing.pairing_version if revised.pairing else None,
            "new_matches": [
                [m.left_id, m.left_revision, m.right_id, m.right_revision]
                for m in revised.pairing.matches
            ],
            "snapshot_receipt_count": len(snapshot_receipts),
        },
        "a09_initial": {
            "counts": first_written.counts.to_dict(),
            "groups": _brief(first_written.bilateral_groups),
        },
        "a09_after_leaf_revision": {
            "counts": leaf_update.counts.to_dict(),
            "groups": _brief(leaf_update.bilateral_groups),
            "superseded_group_ids": list(leaf_update.superseded_group_ids),
            "rejected_reasons": [
                item.get("reason")
                for item in leaf_update.receipt_results
                if item["status"] == "rejected"
            ],
            "new_notices": _notices(leaf_update.new_notices),
        },
        "a09_after_replan": {
            "changed": replan.changed,
            "counts": replan.counts.to_dict(),
            "groups": _brief(replan.bilateral_groups),
            "receipt_results": list(replan.receipt_results),
            "new_notices": _notices(replan.new_notices),
            "superseded_group_ids": list(replan.superseded_group_ids),
        },
        "history": {
            "superseded_bilateral_groups": _brief(ledger.active_reps().superseded_bilateral_groups),
            "all_notices": _notices(ledger.recompute_notices()),
        },
        "replay": {
            "changed": replay.changed,
            "counts": replay.counts.to_dict(),
            "new_notice_count": len(replay.new_notices),
            "all_notice_count": len(ledger.recompute_notices()),
        },
        "old_receipt_replay": {
            "changed": old_replay.changed,
            "counts": old_replay.counts.to_dict(),
            "group_members": [list(g.member_ids) for g in old_replay.bilateral_groups],
        },
        "equivalent_fresh_rebuild": {
            "counts_equal": fresh_written.counts.to_dict() == ledger.counts().to_dict(),
            "counts": fresh_written.counts.to_dict(),
            "groups": _brief(fresh_written.bilateral_groups),
            "member_sets_equal": [g.member_ids for g in fresh_written.bilateral_groups]
            == [g.member_ids for g in ledger.active_reps().bilateral_groups],
            "pairing_version_equal": fresh_written.bilateral_groups[0].pairing_version
            == ledger.active_reps().bilateral_groups[0].pairing_version,
        },
        "status": "pass"
        if (
            leaf_update.counts.bilateral_groups == 0
            and replan.counts.event_units == 2
            and replan.counts.bilateral_groups == 1
            and replan.bilateral_groups[0].member_ids == ("rep-L1", "rep-R2")
            and replay.changed is False
            and old_replay.changed is False
            and fresh_written.counts.to_dict() == ledger.counts().to_dict()
        )
        else "fail",
    }
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
