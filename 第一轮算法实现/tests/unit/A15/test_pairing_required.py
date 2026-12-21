"""Required A15 bilateral checks: missing #5, no ordinal shift, near-tie refusal."""

from __future__ import annotations

import pytest

from a15_helpers import (
    CLOCK_GROUP,
    SESSION_ID,
    SET_ID,
    side_event,
    ten_right_missing_left_fifth,
    tied_pair,
)
from smartmuscle.coordination import CoordinationInputError, pair_bilateral
from smartmuscle.core import validate_record


def test_right_ten_left_missing_fifth_gives_nine_pairs_one_right_unpaired():
    left, right = ten_right_missing_left_fifth()
    # Test precondition: tolerance is less than half the 2000 ms period.
    assert 600.0 < 2_000.0 / 2.0
    result = pair_bilateral(left, right, "synchronous", None)
    assert result.status == "partial"
    assert len(result.matches) == 9
    assert len(result.unpaired) == 1
    assert [(u.id, u.side) for u in result.unpaired] == [("R5", "right")]
    assert result.unpaired[0].reason == "no_compatible_counterpart_within_limits"

    pairs = [(m.left_id, m.right_id) for m in result.matches]
    assert pairs == [
        ("L1", "R1"),
        ("L2", "R2"),
        ("L3", "R3"),
        ("L4", "R4"),
        ("L6", "R6"),
        ("L7", "R7"),
        ("L8", "R8"),
        ("L9", "R9"),
        ("L10", "R10"),
    ]
    # After the gap, #6 must not slide onto R5; ordinal labels never drive matching.
    assert ("L6", "R6") in pairs and ("L6", "R5") not in pairs
    assert len({m.left_id for m in result.matches}) == 9
    assert len({m.right_id for m in result.matches}) == 9
    assert all(m.iou > 0.0 and abs(m.lag_ms - 20.0) < 1e-9 for m in result.matches)

    paired = [r for r in result.receipts if r["payload"]["pairing_status"] == "paired"]
    unpaired = [
        r for r in result.receipts if r["payload"]["pairing_status"] == "unpaired"
    ]
    assert len(paired) == 9 and len(unpaired) == 1
    assert unpaired[0]["payload"]["member_ids"] == ["R5"]
    assert unpaired[0]["payload"]["reason"] == "no_compatible_counterpart_within_limits"
    assert all(validate_record(record).valid for record in result.receipts)
    assert result.mode == "synchronous"
    assert result.config_version == "A15-CFG-B6-R1"
    assert result.pairing_version.startswith("A15-B6-R1:")


def test_reversed_arrival_order_gives_same_version_and_same_pairs():
    left, right = ten_right_missing_left_fifth()
    first = pair_bilateral(left, right)
    # Delivery order is reversed on both inputs; monotone DP must sort by time.
    second = pair_bilateral(list(reversed(left)), list(reversed(right)))
    first_pairs = [(m.left_id, m.right_id) for m in first.matches]
    second_pairs = [(m.left_id, m.right_id) for m in second.matches]
    assert second.input_reordered is True
    assert second.status == first.status and second_pairs == first_pairs
    assert second.pairing_version == first.pairing_version
    assert second.unpaired == first.unpaired


def test_two_equal_cost_alignments_are_ambiguous_and_not_silently_chosen():
    left, right = tied_pair()
    result = pair_bilateral(left, right, "synchronous", {"ambiguity_margin": 0.01})
    assert result.status == "ambiguous"
    assert result.matches == ()
    assert len(result.unpaired) == 3
    assert {item.reason for item in result.unpaired} == {"ambiguous_pairing_near_tie"}
    assert result.ambiguity is not None
    assert result.ambiguity["cost_gap"] == pytest.approx(0.0)
    assert result.ambiguity["best_cost"] == pytest.approx(
        result.ambiguity["runner_up_cost"]
    )
    best = {(x["left_id"], x["right_id"]) for x in result.ambiguity["best_alignment"]}
    runner = {
        (x["left_id"], x["right_id"]) for x in result.ambiguity["runner_up_alignment"]
    }
    assert best != runner
    assert best == {("L1", "R9")} and runner == {("L2", "R9")}

    # Pending single-member receipts can never group in A09.
    assert len(result.receipts) == 3
    assert all(item["status"] == "pending" for item in result.receipts)
    assert all(len(item["payload"]["member_ids"]) == 1 for item in result.receipts)
    assert all(
        item["payload"]["pairing_status"] == "unpaired" for item in result.receipts
    )
    assert all(validate_record(item).valid for item in result.receipts)


def test_zero_ambiguity_margin_still_rejects_exact_tie():
    left, right = tied_pair()
    result = pair_bilateral(left, right, limits={"ambiguity_margin": 0.0})
    assert result.status == "ambiguous"
    assert result.matches == ()


def test_same_events_replayed_twice_in_one_pure_input_are_deduplicated():
    left, right = ten_right_missing_left_fifth()
    result = pair_bilateral(left + left[:2], right + right[:1])
    assert result.status == "partial"
    assert result.duplicate_input_count == 3
    assert len(result.matches) == 9 and len(result.unpaired) == 1
    assert len(result.receipts) == 10


def test_limits_are_not_hidden_constants_and_unknown_limit_is_rejected():
    left, right = ten_right_missing_left_fifth()
    # The 20 ms offset is below the 600 ms config proposal, but above 10 ms override.
    tight = pair_bilateral(left, right, limits={"max_time_diff_ms": 10.0})
    assert tight.status == "unpaired"
    assert tight.matches == () and len(tight.unpaired) == 19
    assert all(
        item.reason == "no_compatible_counterpart_within_limits"
        for item in tight.unpaired
    )
    assert tight.limits["max_time_diff_ms"] == 10.0
    with pytest.raises(CoordinationInputError) as caught:
        pair_bilateral(left, right, limits={"silently_relax_everything": True})
    assert caught.value.code == "unknown_limit"


def test_negative_sequence_axis_and_invalid_intervals_are_structural_errors():
    base = side_event("left", 1, 1_000.0)
    with pytest.raises(CoordinationInputError) as caught:
        pair_bilateral([{**base, "end_ms": 1_000.0}], [])
    assert caught.value.code == "invalid_interval"
    with pytest.raises(CoordinationInputError) as caught:
        pair_bilateral([{**base, "side": "right"}], [])
    assert caught.value.code == "side_bucket_mismatch"
    with pytest.raises(CoordinationInputError) as caught:
        pair_bilateral([{**base, "revision": 0}], [])
    assert caught.value.code == "invalid_revision"


def test_eligibility_requires_independent_calibration_clock_site_and_countable_leaf():
    left = side_event("left", 1, 1_000.0)
    right = side_event("right", 1, 1_020.0)
    # Same calibration or reference across sides blocks all pairing.
    shared_cal = pair_bilateral(
        [{**left, "calibration_id": "same-cal"}],
        [{**right, "calibration_id": "same-cal"}],
    )
    assert shared_cal.status == "blocked" and shared_cal.matches == ()
    assert "calibration_not_independent_across_sides" in shared_cal.blocking_reasons
    assert all(len(r["payload"]["member_ids"]) == 1 for r in shared_cal.receipts)
    shared_ref = pair_bilateral(
        [{**left, "reference_id": "same-ref"}],
        [{**right, "reference_id": "same-ref"}],
    )
    assert shared_ref.status == "blocked" and shared_ref.matches == ()
    assert "reference_not_independent_across_sides" in shared_ref.blocking_reasons

    missing_clock = pair_bilateral([{**left, "clock_group_id": None}], [right])
    assert missing_clock.status == "blocked"
    assert "clock_group_missing" in missing_clock.blocking_reasons
    wrong_site = pair_bilateral([{**left, "body_site": "shoulder"}], [right])
    assert wrong_site.status == "blocked"
    assert "body_site_not_upper_arm" in wrong_site.blocking_reasons
    not_countable = pair_bilateral([{**left, "countable": False}], [right])
    assert not_countable.status == "blocked"
    assert "not_countable_leaf" in not_countable.blocking_reasons
    cross_session = pair_bilateral([left], [{**right, "session_id": "other-session"}])
    assert cross_session.status == "blocked"
    assert "session_ids_not_comparable" in cross_session.blocking_reasons
    mismatch_context = pair_bilateral(
        [left], [right], limits={"clock_group_id": "a-different-clock-group"}
    )
    assert mismatch_context.status == "blocked"
    assert "clock_context_mismatch" in mismatch_context.blocking_reasons


def test_default_context_is_echoed_and_valid_receipts_are_schema_valid():
    left = side_event("left", 1, 1_000.0)
    right = side_event("right", 1, 1_020.0)
    result = pair_bilateral(
        [left],
        [right],
        limits={
            "session_id": SESSION_ID,
            "set_id": SET_ID,
            "clock_group_id": CLOCK_GROUP,
        },
    )
    assert result.status == "matched"
    assert (result.session_id, result.set_id) == (SESSION_ID, SET_ID)
    assert len(result.receipts) == 1
    receipt = result.receipts[0]
    assert receipt["payload"]["member_ids"] == ["L1", "R1"]
    assert (
        receipt["payload"]["left_revision"] == receipt["payload"]["right_revision"] == 1
    )
    assert receipt["payload"]["summary_suggestion"] == "count_as_one_bilateral_parent"
    assert validate_record(receipt).valid
