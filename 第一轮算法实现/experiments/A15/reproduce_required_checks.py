"""Regenerate A15's self-contained synthetic check evidence.

Run from E with bytecode/cache disabled:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A15/reproduce_required_checks.py
No measured dataset, original app, network or mutable read-only upstream is used.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coordination import (  # noqa: E402
    CoordinationConflictError,
    CoordinationLedger,
    CoordinationSessionError,
    CoordinationWatermarkError,
    decompose_delays,
    pair_bilateral,
    shoulder_arm_metrics,
)

SESSION = "sess-a15-synth"
SET = "set-a15-synth"
CLOCK = "clock-group-a15-synth"


def side_event(
    side: str,
    index: int,
    start: float,
    *,
    length: float = 1200.0,
    revision: int = 1,
    prefix: str | None = None,
    **overrides,
):
    prefix = prefix or side[0].upper()
    event = {
        "id": f"{prefix}{index}",
        "revision": revision,
        "side": side,
        "body_site": "upper_arm",
        "start_ms": start,
        "end_ms": start + length,
        "countable": True,
        "status": "confirmed",
        "session_id": SESSION,
        "set_id": SET,
        "clock_group_id": CLOCK,
        "calibration_id": f"cal-{side}-upper-arm",
        "calibration_version": "cal-synth-v1",
        "reference_id": f"ref-{side}-upper-arm",
    }
    event.update(overrides)
    return event


def case(case_id, title, input_value, expected, actual, checks, tolerance):
    return {
        "id": case_id,
        "title": title,
        "input": input_value,
        "expected": expected,
        "actual": actual,
        "checks": checks,
        "tolerance_or_discrete_assertion": tolerance,
        "passed": all(checks.values()),
    }


def delayed_pair():
    return {
        "group_event_id": "bg-a15-delay",
        "pairing_version": "A15-B6-R1:synthetic-delay",
        "left": {
            "id": "rep-L9",
            "side": "left",
            "start_ms": 1120.0,
            "onset_ms": 1120.0,
            "top_entry_ms": 1650.0,
            "top_exit_ms": 1750.0,
            "end_ms": 2700.0,
        },
        "right": {
            "id": "rep-R9",
            "side": "right",
            "start_ms": 1000.0,
            "onset_ms": 1000.0,
            "top_entry_ms": 1500.0,
            "top_exit_ms": 1600.0,
            "end_ms": 2500.0,
        },
    }


def swapped(pair):
    return {
        "group_event_id": pair["group_event_id"],
        "pairing_version": pair["pairing_version"],
        "left": {**pair["right"], "id": "rep-L9", "side": "left"},
        "right": {**pair["left"], "id": "rep-R9", "side": "right"},
    }


def build_checks():
    cases = []
    right = [side_event("right", i, 10_000.0 + i * 2_000.0) for i in range(1, 11)]
    left = [
        side_event("left", i, 10_020.0 + i * 2_000.0) for i in range(1, 11) if i != 5
    ]
    missing = pair_bilateral(left, right)
    expected_pairs = [
        ["L1", "R1"],
        ["L2", "R2"],
        ["L3", "R3"],
        ["L4", "R4"],
        ["L6", "R6"],
        ["L7", "R7"],
        ["L8", "R8"],
        ["L9", "R9"],
        ["L10", "R10"],
    ]
    actual_pairs = [[m.left_id, m.right_id] for m in missing.matches]
    cases.append(
        case(
            "A15-REQ-01-MISSING-FIFTH",
            "right 10, left lacks #5, 2000 ms spacing; 600 ms proposal tolerance < half period",
            {
                "right_count": 10,
                "left_indices": [1, 2, 3, 4, 6, 7, 8, 9, 10],
                "right_starts_ms": [e["start_ms"] for e in right],
                "left_starts_ms": [e["start_ms"] for e in left],
                "limits": missing.limits,
                "evidence_grade": "synthetic",
            },
            {
                "match_count": 9,
                "unpaired": [{"id": "R5", "side": "right"}],
                "pairs": expected_pairs,
                "after_gap_has_L6_R6": True,
            },
            {
                "status": missing.status,
                "match_count": len(missing.matches),
                "pairs": actual_pairs,
                "unpaired": [
                    {"id": u.id, "side": u.side, "reason": u.reason}
                    for u in missing.unpaired
                ],
                "receipt_count": len(missing.receipts),
            },
            {
                "status_partial": missing.status == "partial",
                "nine_pairs": len(missing.matches) == 9,
                "only_R5_empty": [(u.id, u.side) for u in missing.unpaired]
                == [("R5", "right")],
                "pairs_match": actual_pairs == expected_pairs,
                "after_gap_no_shift": ["L6", "R6"] in actual_pairs
                and ["L6", "R5"] not in actual_pairs,
                "receipts_10": len(missing.receipts) == 10,
            },
            "discrete ids/counts; lag tolerance 1e-9 ms",
        )
    )

    tie_left = [
        side_event("left", 1, 1600.0, length=2000.0),
        side_event("left", 2, 2400.0, length=2000.0),
    ]
    tie_right = [side_event("right", 9, 2000.0, length=2000.0)]
    tied = pair_bilateral(tie_left, tie_right)
    cases.append(
        case(
            "A15-REQ-01-NEAR-TIE",
            "two equal-cost symmetric matches for one right event",
            {"events": tie_left + tie_right, "mode": "synchronous"},
            {
                "status": "ambiguous",
                "accepted_matches": 0,
                "cost_gap": 0.0,
                "single_member_pending_receipts": 3,
            },
            {
                "status": tied.status,
                "accepted_matches": len(tied.matches),
                "ambiguity": tied.ambiguity,
                "unpaired": [u.reason for u in tied.unpaired],
                "receipt_statuses": [r["status"] for r in tied.receipts],
                "receipt_member_counts": [
                    len(r["payload"]["member_ids"]) for r in tied.receipts
                ],
            },
            {
                "status_ambiguous": tied.status == "ambiguous",
                "no_match_accepted": len(tied.matches) == 0,
                "cost_gap_zero": tied.ambiguity is not None
                and abs(tied.ambiguity["cost_gap"]) <= 1e-12,
                "distinct_alternatives": tied.ambiguity is not None
                and tied.ambiguity["best_alignment"]
                != tied.ambiguity["runner_up_alignment"],
                "only_single_member_pending": len(tied.receipts) == 3
                and all(r["status"] == "pending" for r in tied.receipts)
                and all(len(r["payload"]["member_ids"]) == 1 for r in tied.receipts),
            },
            "cost gap tolerance 1e-12; discrete refusal",
        )
    )

    pair = delayed_pair()
    uncertainty = {"onset_diff_ms": 40.0, "up_diff_ms": 60.0}
    delay = decompose_delays(pair, uncertainty)
    cases.append(
        case(
            "A15-REQ-02-DELAY-GATE",
            "start difference +120±40, top-entry difference +150, up-duration difference +30±60",
            {
                "pair": pair,
                "uncertainty": uncertainty,
                "convention": "left_minus_right",
            },
            {
                "onset_ms": 120.0,
                "onset_interval_ms": [80.0, 160.0],
                "up_ms": 30.0,
                "up_interval_ms": [-30.0, 90.0],
                "confirmed_claims": ["left_started_later"],
                "top_entry_relation": "undetermined_no_supplied_bound",
            },
            {
                "onset_ms": delay.onset.value,
                "onset_interval_ms": list(delay.onset.interval or []),
                "top_entry_ms": delay.top_entry.value,
                "top_entry_relation": delay.top_entry.relation,
                "up_ms": delay.up_duration.value,
                "up_interval_ms": list(delay.up_duration.interval or []),
                "up_relation": delay.up_duration.relation,
                "confirmed_claims": list(delay.confirmed_claims),
            },
            {
                "onset_value": abs(delay.onset.value - 120.0) <= 1e-9,
                "onset_interval": delay.onset.interval == (80.0, 160.0),
                "top_entry_value": abs(delay.top_entry.value - 150.0) <= 1e-9,
                "top_entry_not_claimed": delay.top_entry.claim is None,
                "up_value": abs(delay.up_duration.value - 30.0) <= 1e-9,
                "up_interval_crosses_zero": delay.up_duration.interval == (-30.0, 90.0)
                and delay.up_duration.includes_zero is True,
                "only_start_claim": delay.confirmed_claims == ("left_started_later",),
            },
            "ms absolute tolerance 1e-9; closed interval includes zero",
        )
    )

    swap = decompose_delays(swapped(pair), uncertainty)
    cases.append(
        case(
            "A15-REQ-02-SWAP",
            "exchange left and right; A15 uses one fixed left-minus-right convention",
            {"pair": swapped(pair), "uncertainty": uncertainty},
            {
                "onset_ms": -120.0,
                "up_ms": -30.0,
                "confirmed_claims": ["right_started_later"],
            },
            {
                "onset_ms": swap.onset.value,
                "up_ms": swap.up_duration.value,
                "up_interval_ms": list(swap.up_duration.interval or []),
                "confirmed_claims": list(swap.confirmed_claims),
            },
            {
                "onset_negated": abs(swap.onset.value + 120.0) <= 1e-9,
                "top_negated": abs(swap.top_entry.value + 150.0) <= 1e-9,
                "up_negated": abs(swap.up_duration.value + 30.0) <= 1e-9,
                "only_right_start_claim": swap.confirmed_claims
                == ("right_started_later",),
                "up_still_crosses": swap.up_duration.relation == "uncertain",
            },
            "ms absolute tolerance 1e-9; discrete flips",
        )
    )

    def node(site, intervals):
        return {
            "id": f"node-{site}",
            "revision": 1,
            "side": "left",
            "body_site": site,
            "calibration_id": f"cal-{site}",
            "calibration_version": "v1",
            "reference_id": f"ref-{site}",
            "activity_intervals_ms": intervals,
        }

    base_pair = {
        "shoulder": node("shoulder", [[0, 100]]),
        "arm": node("upper_arm", [[50, 150]]),
    }
    iou = shoulder_arm_metrics(base_pair)
    cases.append(
        case(
            "A15-REQ-03-IOU",
            "shoulder activity [0,100), arm [50,150), both same left side",
            {"pair": base_pair, "interval_convention": "half_open_session_ms"},
            {
                "iou": 1 / 3,
                "intersection_ms": 50.0,
                "union_ms": 150.0,
                "coverage_shoulder": 2 / 3,
                "coverage_arm": 2 / 3,
            },
            {
                "iou": iou.iou,
                "intersection_ms": iou.intersection_duration_ms,
                "union_ms": iou.union_duration_ms,
                "coverage": {
                    "shoulder": iou.coverage_shoulder,
                    "arm": iou.coverage_arm,
                },
            },
            {
                "coupling": abs(iou.iou - 1 / 3) <= 1e-12,
                "intersection": abs(iou.intersection_duration_ms - 50.0) <= 1e-12,
                "union": abs(iou.union_duration_ms - 150.0) <= 1e-12,
                "coverage_kept_separate": abs(iou.coverage_shoulder - 2 / 3) <= 1e-12
                and abs(iou.coverage_arm - 2 / 3) <= 1e-12,
            },
            "float abs tolerance 1e-12",
        )
    )
    empty_pair = {
        "shoulder": node("shoulder", []),
        "arm": node("upper_arm", []),
        "valid_interval_ms": [0, 150],
    }
    empty = shoulder_arm_metrics(empty_pair)
    cases.append(
        case(
            "A15-REQ-03-EMPTY-UNION",
            "both active lists empty inside explicit [0,150) valid window",
            {"pair": empty_pair},
            {
                "iou": None,
                "union_ms": 0.0,
                "empty_union": True,
                "active_disjoint": False,
            },
            {
                "iou": empty.iou,
                "union_ms": empty.union_duration_ms,
                "empty_union": empty.empty_union,
                "active_disjoint": empty.active_disjoint,
                "iou_reason": empty.iou_reason,
            },
            {
                "iou_null": empty.iou is None,
                "union_zero": empty.union_duration_ms == 0.0,
                "empty_union_flag": empty.empty_union is True,
                "not_classified_as_disjoint_activity": empty.active_disjoint is False,
            },
            "discrete null/boolean",
        )
    )
    disjoint_pair = {
        "shoulder": node("shoulder", [[0, 50]]),
        "arm": node("upper_arm", [[50, 150]]),
        "valid_interval_ms": [0, 150],
    }
    disjoint = shoulder_arm_metrics(disjoint_pair)
    cases.append(
        case(
            "A15-REQ-03-DISJOINT",
            "two valid nonempty activity intervals touch only at the half-open boundary",
            {"pair": disjoint_pair},
            {
                "iou": 0.0,
                "union_ms": 150.0,
                "empty_union": False,
                "active_disjoint": True,
            },
            {
                "iou": disjoint.iou,
                "union_ms": disjoint.union_duration_ms,
                "empty_union": disjoint.empty_union,
                "active_disjoint": disjoint.active_disjoint,
            },
            {
                "iou_zero_not_null": disjoint.iou == 0.0,
                "union_nonzero": disjoint.union_duration_ms == 150.0,
                "nonempty_union": disjoint.empty_union is False,
                "disjoint": disjoint.active_disjoint is True,
            },
            "discrete 0.0 versus None and union boolean",
        )
    )
    both_arms = {
        "shoulder": node("upper_arm", [[0, 100]]),
        "arm": node("upper_arm", [[50, 150]]),
    }
    arms = shoulder_arm_metrics(both_arms)
    cases.append(
        case(
            "A15-REQ-03-TWO-ARMS-ISOLATION",
            "two same-side upper-arm records must not trigger shoulder-arm or bilateral comparison",
            {"pair": both_arms},
            {"status": "unavailable", "reason": "not_shoulder_arm_pair", "iou": None},
            {
                "status": arms.status,
                "reason": arms.reason,
                "iou": arms.iou,
                "onset_order": arms.onset_order,
            },
            {
                "refused": arms.status == "unavailable"
                and arms.reason == "not_shoulder_arm_pair",
                "no_metric": arms.iou is None and arms.onset_difference_ms is None,
            },
            "discrete refusal",
        )
    )

    ledger = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    r1 = side_event("right", 1, 1000.0)
    first_ing = ledger.ingest(r1, message_id="m1", seq=1)
    duplicate = ledger.ingest(copy.deepcopy(r1), message_id="m1", seq=1)
    conflict_code = None
    try:
        ledger.ingest({**r1, "start_ms": 1100.0, "end_ms": 2300.0}, message_id="m1")
    except CoordinationConflictError as exc:
        conflict_code = exc.code
    cases.append(
        case(
            "A15-STATE-DUPLICATE",
            "duplicate message replay and same message id with changed payload",
            {
                "event": r1,
                "message_id": "m1",
                "seq": 1,
                "replayed_event": r1,
                "conflicting_event_start_ms": 1100.0,
            },
            {
                "first_action": "accepted",
                "replay_action": "duplicate_message",
                "replay_changed": False,
                "event_count": 1,
                "conflict_code": "message_id_conflict",
            },
            {
                "first_action": first_ing.action,
                "replay_action": duplicate.action,
                "replay_changed": duplicate.changed,
                "event_count": len(ledger.snapshot().events),
                "conflict_code": conflict_code,
            },
            {
                "first": first_ing.action == "accepted",
                "replay": duplicate.action == "duplicate_message"
                and duplicate.changed is False,
                "one_event": len(ledger.snapshot().events) == 1,
                "conflict": conflict_code == "message_id_conflict",
            },
            "discrete duplicate/conflict",
        )
    )

    wait_led = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    wait_led.ingest(r1, message_id="wait-r1", seq=1)  # end 2200, deadline 2700
    before = wait_led.advance_watermark(2699.0)
    at = wait_led.advance_watermark(2700.0)
    repeated_at = wait_led.advance_watermark(2700.0)
    rewind_code = None
    try:
        wait_led.advance_watermark(2699.0)
    except CoordinationWatermarkError as exc:
        rewind_code = exc.code
    cases.append(
        case(
            "A15-STATE-T3-AND-WATERMARK",
            "T3 wait bounded at end_ms+500 ms; repeated watermark/rewind behavior",
            {
                "event": r1,
                "watermarks_ms": [2699.0, 2700.0, 2700.0, 2699.0],
                "t3_wait_ms": 500.0,
            },
            {
                "before_pending": ["R1"],
                "before_receipts": 0,
                "at_deadline_receipts": 1,
                "at_deadline_status": "unpaired",
                "repeat_new_receipts": 0,
                "rewind_code": "watermark_error",
            },
            {
                "before_pending": list(before.pending_event_ids),
                "before_receipts": len(before.new_receipts),
                "at_deadline_receipts": len(at.new_receipts),
                "at_deadline_status": at.new_receipts[0]["payload"]["pairing_status"]
                if at.new_receipts
                else None,
                "repeat_new_receipts": len(repeated_at.new_receipts),
                "rewind_code": rewind_code,
            },
            {
                "bounded_before": before.pending_event_ids == ("R1",)
                and not before.new_receipts,
                "at_deadline": len(at.new_receipts) == 1
                and at.new_receipts[0]["payload"]["pairing_status"] == "unpaired",
                "repeat_idempotent": not repeated_at.new_receipts,
                "rewind_rejected": rewind_code == "watermark_error",
            },
            "discrete wait/deadline/replay",
        )
    )

    order_led = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    order_led.ingest(r1, message_id="r1", seq=10)
    order_led.advance_watermark(2700.0)
    late = order_led.ingest(side_event("left", 1, 1020.0), message_id="l1", seq=3)
    late_final = order_led.advance_watermark(2720.0)
    cases.append(
        case(
            "A15-STATE-OUT-OF-ORDER",
            "late opposite-side event with lower seq/start is accepted and matched by recomputation",
            {
                "right": r1,
                "right_seq": 10,
                "left": side_event("left", 1, 1020.0),
                "left_seq": 3,
                "watermarks_ms": [2700.0, 2720.0],
            },
            {
                "action": "accepted",
                "out_of_order": True,
                "draft_pair": ["L1", "R1"],
                "new_final_receipt_status": "paired",
            },
            {
                "action": late.action,
                "out_of_order": late.out_of_order,
                "draft_pairs": [[m.left_id, m.right_id] for m in late.pairing.matches],
                "new_final_receipt_status": late_final.new_receipts[0]["payload"][
                    "pairing_status"
                ]
                if late_final.new_receipts
                else None,
            },
            {
                "accepted_flagged": late.action == "accepted"
                and late.out_of_order is True,
                "recomputed_draft_match": [m.left_id for m in late.pairing.matches]
                == ["L1"],
                "final_match": len(late_final.new_receipts) == 1
                and late_final.new_receipts[0]["payload"]["pairing_status"] == "paired",
            },
            "discrete order flags and ids",
        )
    )

    switch_led = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    switch_led.ingest(r1, message_id="switch-message")
    switched = switch_led.start_session("session-two", "set-two")
    mismatch_code = None
    try:
        switch_led.ingest(r1, message_id="switch-message")
    except CoordinationSessionError as exc:
        mismatch_code = exc.code
    cases.append(
        case(
            "A15-STATE-SESSION-SWITCH",
            "start_session clears events/dedupe/watermark and rejects old-session message",
            {"initial_event": r1, "new_session": "session-two", "new_set": "set-two"},
            {
                "generation": 1,
                "clear_events": 0,
                "old_session_code": "session_mismatch",
                "new_pairing_status": "empty",
            },
            {
                "generation": switched.generation,
                "clear_events": len(switched.events),
                "old_session_code": mismatch_code,
                "new_pairing_status": switched.pairing.status,
            },
            {
                "incremented_generation": switched.generation == 1,
                "cleared": not switched.events and switched.pairing.status == "empty",
                "old_rejected": mismatch_code == "session_mismatch",
            },
            "discrete reset",
        )
    )

    reset_led = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    reset_led.ingest(r1, message_id="reset-r1", seq=5)
    reset_led.ingest(side_event("left", 1, 1020.0), message_id="reset-l1", seq=4)
    before_reset = reset_led.advance_watermark(3000.0)
    reset_update = reset_led.reset_stream("left_link_lost", stream_ids=["left-arm"])
    reset_snapshot = reset_led.snapshot()
    replay_after_reset = reset_led.ingest(r1, message_id="reset-r1", seq=5)
    cases.append(
        case(
            "A15-STATE-STREAM-RESET",
            "reset_stream clears watermark but retains complete history and message dedupe",
            {
                "right": r1,
                "left": side_event("left", 1, 1020.0),
                "watermark_ms": 3000.0,
                "reason": "left_link_lost",
            },
            {
                "before_receipts": 1,
                "generation": 1,
                "watermark_ms": None,
                "events_retained": 2,
                "replay_action": "duplicate_message",
            },
            {
                "before_receipts": len(before_reset.new_receipts),
                "generation": reset_snapshot.generation,
                "watermark_ms": reset_snapshot.watermark_ms,
                "events_retained": len(reset_snapshot.events),
                "replay_action": replay_after_reset.action,
                "notes": list(reset_update.notes),
            },
            {
                "generation_and_boundary": reset_snapshot.generation == 1
                and reset_snapshot.watermark_ms is None,
                "history_retained": len(reset_snapshot.events) == 2,
                "dedupe_retained": replay_after_reset.action == "duplicate_message"
                and replay_after_reset.changed is False,
                "no_ordinal_reset_note": any(
                    "no ordinal pairing" in note for note in reset_update.notes
                ),
            },
            "discrete reset/dedupe",
        )
    )

    t4 = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    t4.ingest(side_event("right", 1, 1000.0), message_id="r1", seq=1)
    t4.ingest(side_event("right", 2, 3000.0), message_id="r2", seq=2)
    t4.ingest(side_event("left", 1, 1020.0), message_id="l1", seq=3)
    old_final = t4.advance_watermark(5000.0)
    revision = t4.ingest(
        {**side_event("left", 1, 3020.0), "revision": 2}, message_id="l1-rev2", seq=4
    )
    cases.append(
        case(
            "A15-STATE-T4-REVISION",
            "new side-event revision changes the unique pairing and marks replay required",
            {
                "initial_right": [[1000.0, 2200.0], [3000.0, 4200.0]],
                "left_revision_1": [1020.0, 2220.0],
                "left_revision_2": [3020.0, 4220.0],
            },
            {
                "old_pair": [["L1", 1, "R1", 1]],
                "new_pair": [["L1", 2, "R2", 1]],
                "note": "requires_replay: prior matched receipt membership changed",
            },
            {
                "old_pair": [
                    [m.left_id, m.left_revision, m.right_id, m.right_revision]
                    for m in old_final.pairing.matches
                ],
                "new_pair": [
                    [m.left_id, m.left_revision, m.right_id, m.right_revision]
                    for m in revision.pairing.matches
                ],
                "action": revision.action,
                "notes": list(revision.notes),
                "new_receipts": len(revision.new_receipts),
            },
            {
                "revision_updated": revision.action == "revision_updated",
                "rematched": [
                    [m.left_id, m.left_revision, m.right_id, m.right_revision]
                    for m in revision.pairing.matches
                ]
                == [["L1", 2, "R2", 1]],
                "replay_note": "requires_replay: prior matched receipt membership changed"
                in revision.notes,
            },
            "discrete revision/id/membership",
        )
    )

    alternating_left = [
        side_event("left", i, 2000.0 * i, length=500.0) for i in (1, 2, 3)
    ]
    alternating_right = [
        side_event("right", 1, 1000.0, length=500.0),
        side_event("right", 3, 4000.0, length=500.0),
    ]
    alternating = pair_bilateral(alternating_left, alternating_right, "alternating")
    cases.append(
        case(
            "A15-ALT-NO-ORDINAL-HARD-PAIR",
            "alternating mode: a missing side event breaks strict adjacency and is refused",
            {
                "left_starts_ms": [2000.0, 4000.0, 6000.0],
                "right_starts_ms": [1000.0, 4000.0],
                "mode": "alternating",
            },
            {
                "status": "ambiguous",
                "accepted_matches": 0,
                "reason": "alternating_sequence_break_not_safely_pairable",
            },
            {
                "status": alternating.status,
                "accepted_matches": len(alternating.matches),
                "ambiguity_reason": alternating.ambiguity["reason"]
                if alternating.ambiguity
                else None,
                "unpaired_count": len(alternating.unpaired),
            },
            {
                "refused": alternating.status == "ambiguous"
                and not alternating.matches,
                "all_single_side": len(alternating.receipts) == 5
                and all(
                    len(r["payload"]["member_ids"]) == 1 for r in alternating.receipts
                ),
            },
            "discrete refusal; no sync lag/IoU thresholds used",
        )
    )
    return cases


def main() -> int:
    cases = build_checks()
    payload = {
        "module": "A15",
        "version": "A15-B6-R1",
        "config_version": "A15-CFG-B6-R1",
        "contract_schema_version": "1.0.0",
        "evidence_grade": "synthetic_constructed_only_not_independent_measured",
        "case_count": len(cases),
        "passed": sum(1 for item in cases if item["passed"]),
        "failed": sum(1 for item in cases if not item["passed"]),
        "cases": cases,
    }
    (HERE / "required_checks.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    for item in cases:
        print(f"{item['id']}: {'PASS' if item['passed'] else 'FAIL'}")
    print(
        f"total={payload['case_count']} passed={payload['passed']} failed={payload['failed']}"
    )
    return 0 if payload["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
