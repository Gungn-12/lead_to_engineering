"""Required A15 decomposition: left-minus-right, ±60 ms crossing, swap signs."""

from __future__ import annotations

import math

import pytest

from a15_helpers import (
    delay_pair,
    swapped_delay_pair,
    ten_right_missing_left_fifth,
    tied_pair,
)
from smartmuscle.coordination import decompose_delays, pair_bilateral


def test_required_plus120_plus40_crossing_up_duration_only_confirms_left_start_later():
    result = decompose_delays(delay_pair(), {"onset_diff_ms": 40.0, "up_diff_ms": 60.0})
    assert result.status == "available"
    assert result.onset.value == pytest.approx(120.0)
    assert result.onset.uncertainty == pytest.approx(40.0)
    assert result.onset.lower == pytest.approx(80.0)
    assert result.onset.upper == pytest.approx(160.0)
    assert result.onset.includes_zero is False
    assert result.onset.relation == "left_later"
    assert result.onset.claim == "left_started_later"

    # Top difference is +150 ms as a point value, but no ± bound was supplied:
    # it cannot add an order claim.  Keeping it undetermined is conservative.
    assert result.top_entry.value == pytest.approx(150.0)
    assert result.top_entry.status == "undetermined"
    assert result.top_entry.claim is None

    assert result.up_duration.value == pytest.approx(30.0)
    assert result.up_duration.uncertainty == pytest.approx(60.0)
    assert result.up_duration.lower == pytest.approx(-30.0)
    assert result.up_duration.upper == pytest.approx(90.0)
    assert result.up_duration.includes_zero is True
    assert result.up_duration.relation == "uncertain"
    assert result.up_duration.claim is None
    assert result.confirmed_claims == ("left_started_later",)
    # The output must not turn a temporal difference into a physiological claim.
    assert "physiological root cause" in result.interpretation_boundary
    assert "slower" not in result.confirmed_claims


def test_swapping_left_and_right_negates_every_difference_and_flips_claim():
    original = delay_pair()
    original_result = decompose_delays(
        original, {"onset_diff_ms": 40.0, "up_diff_ms": 60.0}
    )
    swapped_result = decompose_delays(
        swapped_delay_pair(original), {"onset_diff_ms": 40.0, "up_diff_ms": 60.0}
    )
    for metric in ("onset", "top_entry", "top_exit", "up_duration", "down_duration"):
        a = getattr(original_result, metric)
        b = getattr(swapped_result, metric)
        assert a.value is not None and b.value == pytest.approx(-a.value)
    assert swapped_result.onset.value == pytest.approx(-120.0)
    assert swapped_result.onset.lower == pytest.approx(-160.0)
    assert swapped_result.onset.upper == pytest.approx(-80.0)
    assert swapped_result.onset.includes_zero is False
    assert swapped_result.onset.relation == "right_later"
    assert swapped_result.onset.claim == "right_started_later"
    assert swapped_result.up_duration.value == pytest.approx(-30.0)
    assert swapped_result.up_duration.lower == pytest.approx(-90.0)
    assert swapped_result.up_duration.upper == pytest.approx(30.0)
    assert swapped_result.up_duration.relation == "uncertain"
    assert swapped_result.confirmed_claims == ("right_started_later",)


def test_top_hold_entry_and_exit_are_explicit_and_down_and_hold_are_not_conflated():
    result = decompose_delays(delay_pair())
    assert result.left_timing["top_entry_ms"] == pytest.approx(1_650.0)
    assert result.left_timing["top_exit_ms"] == pytest.approx(1_750.0)
    assert result.left_timing["hold_duration_ms"] == pytest.approx(100.0)
    assert result.right_timing["hold_duration_ms"] == pytest.approx(100.0)
    assert result.top_exit.value == pytest.approx(150.0)
    assert result.hold_duration.value == pytest.approx(0.0)
    assert result.left_timing["down_duration_ms"] == pytest.approx(950.0)
    assert result.right_timing["down_duration_ms"] == pytest.approx(900.0)
    assert result.down_duration.value == pytest.approx(50.0)
    # Point values exist but absent uncertainty bounds block order claims.
    assert result.top_exit.relation == "undetermined"
    assert result.down_duration.relation == "undetermined"
    assert result.hold_duration.relation == "undetermined"
    assert result.top_entry.claim is result.top_exit.claim is None


def test_missing_top_exit_keeps_hold_and_down_null_but_keeps_top_entry_and_up():
    pair = delay_pair()
    pair["left"].pop("top_exit_ms")
    pair["right"].pop("top_exit_ms")
    result = decompose_delays(pair, {"onset_diff_ms": 40.0, "up_diff_ms": 60.0})
    assert result.status == "partial"
    assert result.top_entry.value == pytest.approx(150.0)
    assert result.up_duration.value == pytest.approx(30.0)
    assert result.top_exit.value is None
    assert result.down_duration.value is None
    assert result.hold_duration.value is None
    assert (
        result.down_duration.reason
        == "down_duration_unavailable_top_exit_or_end_missing"
    )
    assert (
        result.hold_duration.reason
        == "hold_duration_unavailable_top_entry_or_exit_missing"
    )
    # No zero was inferred for a top hold that was never observed.
    assert result.left_timing["hold_duration_ms"] is None


def test_uncertainty_interval_touching_zero_is_uncertain_and_has_no_claim():
    result = decompose_delays(
        delay_pair(), {"onset_diff_ms": 120.0, "up_diff_ms": 30.0}
    )
    assert result.onset.value == pytest.approx(120.0)
    assert result.onset.lower == pytest.approx(0.0)
    assert result.onset.upper == pytest.approx(240.0)
    assert result.onset.includes_zero is True
    assert result.onset.relation == "uncertain"
    assert result.onset.claim is None
    assert result.up_duration.lower == pytest.approx(0.0)
    assert result.up_duration.relation == "uncertain"
    assert result.confirmed_claims == ()


def test_missing_uncertainty_reports_point_values_but_never_an_order():
    result = decompose_delays(delay_pair(), {})
    assert result.onset.value == pytest.approx(120.0)
    assert result.onset.uncertainty is None
    assert result.onset.lower is None and result.onset.upper is None
    assert result.onset.includes_zero is None
    assert result.onset.relation == "undetermined"
    assert result.onset.status == "undetermined"
    assert result.onset.claim is None
    assert result.up_duration.value == pytest.approx(30.0)
    assert result.up_duration.claim is None
    assert result.confirmed_claims == ()


def test_conservative_boundary_uncertainty_propagates_by_sums_for_up_duration():
    pair = delay_pair()
    uncertainty = {
        "left": {"onset_ms": 10.0, "top_entry_ms": 20.0},
        "right": {"onset_ms": 30.0, "top_entry_ms": 40.0},
    }
    result = decompose_delays(pair, uncertainty)
    assert result.onset.uncertainty == pytest.approx(40.0)
    assert result.onset.basis == "conservative_sum"
    assert result.top_entry.uncertainty == pytest.approx(60.0)
    assert result.up_duration.uncertainty == pytest.approx(100.0)
    assert result.up_duration.lower == pytest.approx(-70.0)
    assert result.up_duration.upper == pytest.approx(130.0)
    assert result.up_duration.relation == "uncertain"
    # Top entry confirms a separate kinematic relation; onset relation is also confirmed.
    assert result.top_entry.claim == "left_reached_top_entry_later"
    assert result.onset.claim == "left_started_later"
    assert result.confirmed_claims == (
        "left_started_later",
        "left_reached_top_entry_later",
    )


def test_component_bounds_and_rss_combiner_are_explicit():
    pair = delay_pair()
    rss = {
        "left": {"onset_ms": {"sync_ms": 3.0, "sampling_ms": 4.0}},
        "right": {"onset_ms": {"sync_ms": 0.0}},
        "combine": "rss",
    }
    result = decompose_delays(pair, rss)
    assert result.onset.uncertainty == pytest.approx(5.0)
    assert result.onset.basis == "rss"
    assert result.onset.lower == pytest.approx(115.0)
    assert result.onset.upper == pytest.approx(125.0)
    assert result.onset.claim == "left_started_later"


def test_direct_difference_uncertainty_overrides_component_bounds():
    pair = delay_pair()
    uncertainty = {
        "onset_diff_ms": 4.0,
        "left": {"onset_ms": 999.0},
        "right": {"onset_ms": 999.0},
    }
    result = decompose_delays(pair, uncertainty)
    assert result.onset.uncertainty == pytest.approx(4.0)
    assert result.onset.basis == "direct_difference"
    assert result.onset.lower == pytest.approx(116.0)
    assert result.onset.upper == pytest.approx(124.0)


def test_rom_left_minus_right_and_unit_mismatch_is_unavailable_not_converted():
    pair = delay_pair(left_rom=140.0, right_rom=125.0)
    result = decompose_delays(pair, {"rom_diff": 10.0})
    assert result.rom.value == pytest.approx(15.0)
    assert result.rom.unit == "deg"
    assert result.rom.interval == pytest.approx((5.0, 25.0))
    assert result.rom.claim == "left_rom_larger"
    swapped = decompose_delays(swapped_delay_pair(pair), {"rom_diff": 10.0})
    assert swapped.rom.value == pytest.approx(-15.0)
    assert swapped.rom.claim == "right_rom_larger"

    pair["right"]["rom"]["unit"] = "rad"
    mismatch = decompose_delays(pair, {"rom_diff": 10.0})
    assert mismatch.rom.value is None
    assert mismatch.rom.reason == "rom_unit_mismatch"
    assert mismatch.rom.claim is None


def test_empty_ambiguous_and_unpaired_pairs_have_no_numeric_differences():
    empty = decompose_delays(None, {"onset_diff_ms": 40.0})
    assert empty.status == "empty" and empty.reason == "empty_pair"
    assert empty.onset.value is None and empty.up_duration.value is None
    assert empty.confirmed_claims == ()

    left, right = tied_pair()
    ambiguous_pairing = pair_bilateral(left, right)
    assert ambiguous_pairing.status == "ambiguous"
    ambiguous = decompose_delays(ambiguous_pairing, {"onset_diff_ms": 40.0})
    assert ambiguous.status == "ambiguous"
    assert ambiguous.reason == "ambiguous_pairing"
    assert ambiguous.onset.value is None and ambiguous.onset.claim is None
    assert ambiguous.up_duration.value is None


def test_bilateral_paired_match_flows_directly_into_decomposition():
    left = {
        "id": "L1",
        "revision": 3,
        "side": "left",
        "body_site": "upper_arm",
        "start_ms": 1_120.0,
        "end_ms": 2_700.0,
        "onset_ms": 1_120.0,
        "top_entry_ms": 1_650.0,
        "top_exit_ms": 1_750.0,
        "countable": True,
        "status": "confirmed",
        "session_id": "sess-a15-synth",
        "set_id": "set-a15-synth",
        "clock_group_id": "clock-group-a15-synth",
        "calibration_id": "cal-left-upper-arm",
        "calibration_version": "cal-synth-v1",
        "reference_id": "ref-left-upper-arm",
    }
    right = {
        "id": "R1",
        "revision": 2,
        "side": "right",
        "body_site": "upper_arm",
        "start_ms": 1_000.0,
        "end_ms": 2_500.0,
        "onset_ms": 1_000.0,
        "top_entry_ms": 1_500.0,
        "top_exit_ms": 1_600.0,
        "countable": True,
        "status": "confirmed",
        "session_id": "sess-a15-synth",
        "set_id": "set-a15-synth",
        "clock_group_id": "clock-group-a15-synth",
        "calibration_id": "cal-right-upper-arm",
        "calibration_version": "cal-synth-v1",
        "reference_id": "ref-right-upper-arm",
    }
    pairing = pair_bilateral([left], [right])
    assert pairing.status == "matched" and len(pairing.matches) == 1
    match = pairing.matches[0]
    result = decompose_delays(match, {"onset_diff_ms": 40.0, "up_diff_ms": 60.0})
    assert result.group_event_id == match.group_event_id
    assert result.pairing_version == pairing.pairing_version
    assert (result.left_id, result.right_id) == ("L1", "R1")
    assert result.onset.value == pytest.approx(120.0)
    assert result.up_duration.value == pytest.approx(30.0)
    assert result.up_duration.relation == "uncertain"
    assert result.confirmed_claims == ("left_started_later",)
    assert not any(math.isnan(v) for v in (result.onset.lower, result.onset.upper))


def test_pairing_result_with_many_matches_is_not_silently_decomposed():
    left, right = ten_right_missing_left_fifth()
    pairing = pair_bilateral(left, right)
    result = decompose_delays(pairing, {"onset_diff_ms": 40.0})
    assert result.status == "unavailable"
    assert result.reason == "one_matched_pair_required"
    assert result.onset.value is None
