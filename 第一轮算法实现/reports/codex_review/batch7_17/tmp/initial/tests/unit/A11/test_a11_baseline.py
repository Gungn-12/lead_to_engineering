"""A11-04 and historical baseline formula/grid tests (synthetic inputs)."""

from __future__ import annotations

import json

import numpy as np
import pytest

from a11_helpers import LabelGuardRep, asymmetric_signals, base_rep
from smartmuscle.core import validate_record
from smartmuscle.phase import (
    PhaseConfig,
    PhaseInputError,
    build_grid,
    resolve_phases,
    turn_candidates,
)


def _reference_historical_candidates(rep, signals):
    """Literal independent transcription for the test oracle (not production)."""

    a, b = int(rep["start_ms"]), int(rep["end_ms"])
    t = np.arange((a + 9) // 10, (b + 9) // 10) * 10
    g = signals["imu"][t // 10, 3:6]
    flex = np.interp(
        t,
        np.arange(a // 20, b // 20 + 1) * 20,
        signals["flex"][a // 20 : b // 20 + 1],
    )
    phase = (t - a) / (b - a)
    mid = (phase >= 0.2) & (phase <= 0.8)

    def smooth(x):
        return np.convolve(x, np.ones(7) / 7, "same")

    def norm(x):
        return (x - x.min()) / max(np.ptp(x), 1e-9)

    amp = norm(smooth(flex)[mid])
    speed = norm(smooth(np.linalg.norm(g, axis=1))[mid])
    axis = g[(phase >= 0.1) & (phase < 0.3)].mean(0) - g[(phase >= 0.7) & (phase < 0.9)].mean(0)
    projected = smooth((g * axis).sum(1))
    signed = norm(abs(projected[mid]))
    costs = {
        "flex_only": 1 - amp,
        "magnitude": speed,
        "magnitude_plus_flex": speed + 1 - amp,
        "axis": signed,
        "axis_plus_flex": signed + 1 - amp,
    }
    return t[mid], costs


def _varying_signals(end_ms=8000):
    rng = np.random.default_rng(20261220)
    t = np.arange(0, end_ms, 10)
    gyro = np.zeros((len(t), 3))
    up = t < 3000
    down = (t >= 3000) & (t < 6200)
    gyro[up, 0] = 0.9 + 0.15 * np.sin(t[up] / 170.0)
    gyro[down, 0] = -0.55 - 0.10 * np.cos(t[down] / 190.0)
    gyro[:, 1] = 0.03 * np.sin(t / 230.0)
    gyro += rng.normal(scale=0.004, size=gyro.shape)
    flex_t = np.arange(0, end_ms + 40, 20)
    flex = (
        100
        + 80
        * np.exp(-(((flex_t - 3000) / 800) ** 2))
        + 0.02 * (flex_t - 3000)
        + rng.normal(scale=0.2, size=len(flex_t))
    )
    return {
        "imu": np.column_stack([np.zeros((len(t), 3)), gyro]),
        "flex": flex,
    }


def test_phase_grid_uses_strict_denominator_and_last_historical_sample():
    rep = base_rep(start_ms=37000, end_ms=37452)  # explicitly not aligned to 10 ms right edge
    signals = {
        "imu": np.zeros((3800, 9)),
        "flex": np.zeros(1900),
    }
    grid = build_grid(rep, signals)
    assert grid.diagnostics.denominator_ms == 452.0
    assert grid.diagnostics.first_t_ms == 37000.0
    assert grid.diagnostics.last_t_ms == 37450.0  # b-2 ms, not b
    assert grid.diagnostics.sample_count == 46
    assert grid.diagnostics.first_phase == 0.0
    assert grid.diagnostics.last_phase == pytest.approx(450.0 / 452.0, abs=1e-15)
    assert np.array_equal(grid.t_ms, np.arange(3700, 3746) * 10)
    # Right edge is a half-open event boundary; the grid never invents b itself.
    assert np.all(grid.t_ms < rep["end_ms"])
    assert grid.diagnostics.last_phase != 1.0
    # Negative control for normalising by the observed first/last sample span.
    assert grid.diagnostics.last_phase != pytest.approx(1.0)
    assert grid.diagnostics.last_phase != pytest.approx(1.0 - 2.0 / (37450 - 37000))


def test_un_aligned_start_phase_is_not_zero_and_denominator_is_still_b_minus_a():
    rep = base_rep(start_ms=37005, end_ms=37452)
    grid = build_grid(rep, {"imu": np.zeros((3800, 9)), "flex": np.zeros(1900)})
    assert grid.diagnostics.first_t_ms == 37010.0
    assert grid.diagnostics.first_phase == pytest.approx(5.0 / 447.0, abs=1e-15)
    assert grid.diagnostics.last_t_ms == 37450.0
    assert grid.diagnostics.last_phase == pytest.approx(445.0 / 447.0, abs=1e-15)
    assert grid.diagnostics.denominator_ms == 447.0


def test_flex_last_anchor_right_clamp_and_next_anchor_value_is_not_read():
    rep = base_rep(start_ms=37000, end_ms=37452)
    rng = np.random.default_rng(41)
    base_flex = np.arange(1900, dtype=float) + rng.uniform(0, 10, 1900)
    changed_flex = base_flex.copy()
    changed_flex[37460 // 20] = -99999.0  # this is source index 1873, past b//20
    imu = np.zeros((3800, 9))
    base_signals = {"imu": imu, "flex": base_flex}
    changed_signals = {"imu": imu, "flex": changed_flex}
    grid = build_grid(rep, base_signals)
    changed_grid = build_grid(rep, changed_signals)
    assert grid.diagnostics.flex_last_source_index == 1872
    assert grid.diagnostics.flex_anchor_last_ms == 37440.0
    assert grid.diagnostics.flex_right_clamped_count == 1
    assert grid.flex_interpolated[-1] == base_flex[1872]
    assert np.array_equal(grid.flex_interpolated, changed_grid.flex_interpolated)
    before = turn_candidates(rep, base_signals).to_dict()
    after = turn_candidates(rep, changed_signals).to_dict()
    assert before == after


def test_missing_flex_terminal_anchor_is_incomplete_not_padded_from_next_sample():
    rep = base_rep(start_ms=37000, end_ms=37452)
    imu = np.zeros((3800, 9))
    imu[:, 3] = np.linspace(-1, 1, len(imu))
    # Need source index 1872 = 37440 ms.  1872 entries only go through 37420.
    short_flex = np.arange(1872, dtype=float)
    grid = build_grid(rep, {"imu": imu, "flex": short_flex})
    assert grid.diagnostics.flex_status == "incomplete"
    assert grid.diagnostics.flex_reason == "flex_samples_missing"
    assert grid.diagnostics.flex_anchor_last_ms is None
    assert grid.flex_interpolated is None
    candidates = turn_candidates(rep, {"imu": imu, "flex": short_flex})
    assert candidates.candidate("axis_plus_flex").available is False
    assert candidates.candidate("axis_plus_flex").reason == "flex_samples_missing"
    assert candidates.preferred == "axis"


def test_historical_five_candidates_match_exact_reference_formula():
    rep = base_rep(end_ms=8000)
    signals = _varying_signals()
    result = turn_candidates(rep, signals)
    expected_t, expected_costs = _reference_historical_candidates(rep, signals)
    assert result.strategy == "historical"
    assert result.status == "available"
    assert result.preferred == "axis_plus_flex"
    assert [c.name for c in result.candidates] == [
        "flex_only",
        "magnitude",
        "magnitude_plus_flex",
        "axis",
        "axis_plus_flex",
    ]
    for candidate in result.candidates:
        cost = expected_costs[candidate.name]
        index = int(np.argmin(cost))
        assert candidate.available is True
        assert candidate.time_ms == pytest.approx(float(expected_t[index]), abs=0.0)
        assert candidate.phase == pytest.approx((float(expected_t[index]) - 0) / 8000, abs=1e-15)
        assert candidate.cost == pytest.approx(float(cost[index]), rel=0.0, abs=1e-14)
        assert 0.0 <= candidate.confidence <= 1.0
        assert candidate.search_low_phase == 0.2 and candidate.search_high_phase == 0.8
    # The axis uses full-precision pre/post mean vectors, not a unit-normalised PCA axis.
    assert result.axis.status == "available"
    assert result.axis.early_sample_count == 160
    assert result.axis.late_sample_count == 160
    # Half-open early/late windows: phase 0.3 is excluded from early; 0.9 from late.
    direct_axis = (
        signals["imu"][np.flatnonzero((np.arange(800) / 800.0 >= 0.1) & (np.arange(800) / 800.0 < 0.3)), 3:6].mean(0)
        - signals["imu"][np.flatnonzero((np.arange(800) / 800.0 >= 0.7) & (np.arange(800) / 800.0 < 0.9)), 3:6].mean(0)
    )
    assert result.axis.vector_rad_s == pytest.approx(tuple(float(v) for v in direct_axis), abs=1e-14)


def test_smoothing_happens_on_signed_projection_before_abs():
    rep = base_rep(end_ms=8000)
    signals = _varying_signals()
    result = turn_candidates(rep, signals)
    expected_t, expected_costs = _reference_historical_candidates(rep, signals)
    correct_index = int(np.argmin(expected_costs["axis"]))
    a, b = 0, 8000
    t = np.arange(0, b, 10)
    g = signals["imu"][t // 10, 3:6]
    phase = (t - a) / (b - a)
    mid = (phase >= 0.2) & (phase <= 0.8)
    axis = g[(phase >= 0.1) & (phase < 0.3)].mean(0) - g[(phase >= 0.7) & (phase < 0.9)].mean(0)
    projected = (g * axis).sum(1)

    def smooth(x):
        return np.convolve(x, np.ones(7) / 7, "same")

    def norm(x):
        return (x - x.min()) / max(np.ptp(x), 1e-9)

    # Deliberate wrong order: absolute value first, then smoothing.
    wrong = norm(smooth(np.abs(projected))[mid])
    wrong_index = int(np.argmin(wrong))
    assert result.candidate("axis").time_ms == float(expected_t[correct_index])
    assert correct_index != wrong_index


def test_cost_tie_selects_first_candidate_sample():
    rep = base_rep(end_ms=6000)
    signals = asymmetric_signals()
    signals["flex"] = np.full(len(signals["flex"]), 123.0)  # flat shape -> all flex_only costs tie
    result = turn_candidates(rep, signals)
    mid_times = np.asarray(build_grid(rep, signals).t_ms)[
        np.asarray(build_grid(rep, signals).phase) >= 0.2
    ]
    candidate = result.candidate("flex_only")
    assert candidate is not None and candidate.available
    assert candidate.time_ms == float(mid_times[0])
    assert candidate.cost == pytest.approx(1.0)


def test_axis_degenerate_zero_and_constant_are_gated_without_plan_labels():
    rep = base_rep()
    original = asymmetric_signals()
    zero_gyro = np.zeros((600, 3))
    for gyro in (zero_gyro, np.tile(np.array([0.0, 0.25, -1.0]), (600, 1))):
        signals = {
            "imu": np.column_stack([np.zeros((600, 3)), gyro]),
            "flex": original["flex"],
        }
        candidates = turn_candidates(rep, signals)
        assert candidates.axis.status == "degenerate"
        assert candidates.axis.reason == "axis_degenerate"
        assert candidates.status == "axis_degenerate"
        assert candidates.preferred is None
        assert candidates.candidate("axis_plus_flex").available is False
        assert candidates.candidate("axis_plus_flex").reason == "axis_degenerate"
        assert candidates.candidate("magnitude").available is True  # diagnostic only
        resolution = resolve_phases(rep, candidates)
        assert resolution.status == "axis_degenerate"
        assert resolution.phases == ()
        assert resolution.four_stage_complete is False


def test_missing_flex_never_fabricates_hold_or_complete_four_stage():
    rep = base_rep()
    signals = {"imu": asymmetric_signals()["imu"]}
    candidates = turn_candidates(rep, signals)
    assert candidates.grid.flex_status == "unavailable"
    assert candidates.candidate("flex_only").available is False
    assert candidates.candidate("axis_plus_flex").available is False
    assert candidates.preferred == "axis"
    assert "flex_unavailable" in candidates.reasons
    resolution = resolve_phases(rep, candidates)
    assert resolution.status == "pending"
    assert "flex_unavailable" in resolution.reasons
    assert resolution.four_stage_complete is False
    assert resolution.phase("top_hold") is None
    assert resolution.rest_interval is None
    assert resolution.turn_time_ms is not None  # independent axis direction evidence
    for phase in resolution.phases:
        assert phase.status == "pending" and phase.reason


def test_missing_imu_short_imu_and_incomplete_flex_do_not_emit_phases():
    rep = base_rep()
    original = asymmetric_signals()
    no_imu = turn_candidates(rep, {"flex": original["flex"]})
    assert no_imu.status == "unavailable"
    assert no_imu.preferred is None
    r = resolve_phases(rep, no_imu)
    assert r.status == "unavailable"
    assert r.phases == () and r.boundaries == ()

    short = turn_candidates(rep, {"imu": original["imu"][:300], "flex": original["flex"]})
    assert short.grid.imu_status == "incomplete"
    assert short.grid.imu_reason == "imu_samples_missing"
    assert short.status == "incomplete" and short.preferred is None
    assert resolve_phases(rep, short).status == "incomplete"
    assert resolve_phases(rep, short).phases == ()

    short_rep = base_rep(end_ms=60)
    tiny = turn_candidates(
        short_rep,
        {"imu": np.zeros((6, 9)), "flex": np.zeros(10)},
    )
    assert tiny.grid.imu_status == "incomplete"
    assert tiny.grid.imu_reason == "too_few_imu_samples_for_smoothing"
    assert tiny.preferred is None
    assert resolve_phases(short_rep, tiny).phases == ()


@pytest.mark.parametrize(
    ("mutation", "code"),
    [
        ({"start_ms": 6000, "end_ms": 6000}, "invalid_rep_interval"),
        ({"start_ms": 0.5, "end_ms": 6000}, "rep_interval_not_integer_ms"),
        ({"start_ms": -10, "end_ms": 6000}, "invalid_rep_interval"),
    ],
)
def test_invalid_rep_intervals_raise_stable_input_codes(mutation, code):
    rep = base_rep()
    rep.update(mutation)
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(rep, asymmetric_signals())
    assert caught.value.code == code


def test_malformed_signal_grid_and_shapes_raise_stable_codes():
    rep = base_rep(end_ms=1000)
    signals = {"imu": np.zeros((100, 9)), "flex": np.zeros(51)}
    bad_time = {"imu": {"values": signals["imu"], "t_ms": np.arange(99, -1, -1) * 10.0}, "flex": signals["flex"]}
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(rep, bad_time)
    assert caught.value.code == "non_native_time_grid"
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(rep, {"imu": np.zeros((100, 4)), "flex": signals["flex"]})
    assert caught.value.code == "invalid_imu_shape"
    broken = signals["imu"].copy()
    broken[5, 3] = np.nan
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(rep, {"imu": broken, "flex": signals["flex"]})
    assert caught.value.code == "signal_not_finite"
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(rep, signals, strategy="made_up")
    assert caught.value.code == "invalid_strategy"
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(rep, signals, target_rhythm_ms=(1000, 5000))
    assert caught.value.code == "target_rhythm_requires_extended"
    with pytest.raises(PhaseInputError) as caught:
        turn_candidates(rep, signals, config=PhaseConfig(smoothing_window_samples=5))
    assert caught.value.code == "unsupported_smoothing_window"


def test_gyro_only_mapping_native_time_and_attribute_rep_are_supported():
    rep = base_rep(end_ms=1000)
    t = np.arange(0, 1000, 10)
    gyro = np.column_stack(
        [np.where(t < 250, 1.0, -0.4), np.zeros(len(t)), np.zeros(len(t))]
    )
    signals = {"gyro": {"values": gyro, "t_ms": t}, "flex": np.linspace(1, 2, 51)}
    result = turn_candidates(rep, signals)
    assert result.status == "available"
    assert result.candidate("axis").available is True
    # Attribute-style rep is also an accepted boundary source.
    from types import SimpleNamespace

    attr_rep = SimpleNamespace(**rep)
    assert turn_candidates(attr_rep, signals).start_ms == 0


def test_predictor_does_not_read_plan_labels_and_outputs_are_json_safe():
    rep = LabelGuardRep(**base_rep())
    signals = _varying_signals()
    candidates = turn_candidates(rep, signals)
    resolution = resolve_phases(rep, candidates)
    assert candidates.status == "available"
    assert resolution.turn_time_ms is not None
    for value in (candidates.to_dict(), resolution.to_dict()):
        encoded = json.dumps(value, ensure_ascii=True, allow_nan=False)
        assert isinstance(encoded, str)
        assert "SIM01" not in encoded and "ecc_start_ms" not in encoded


def test_historical_resolution_can_be_converted_to_valid_pending_a01_records():
    rep = base_rep(end_ms=8000)
    resolution = resolve_phases(rep, turn_candidates(rep, _varying_signals()))
    records = resolution.to_a01_records(rep)
    assert len(records) == 2
    assert [record["phase_type"] for record in records] == ["concentric", "eccentric"]
    assert records[0]["end_ms"] == records[1]["start_ms"]
    assert records[0]["end_ms"] <= records[1]["start_ms"]  # half-open, no overlap
    assert records[1]["end_ms"] == rep["end_ms"]
    for record in records:
        check = validate_record(record)
        assert check.valid, check.to_dict()
        assert record["status"] == "pending"
        assert record["reason"]
        assert record["start_ms"] < record["end_ms"]
    # No caller confirmation is fabricated by this batch.
    with pytest.raises(PhaseInputError) as caught:
        resolution.to_a01_records(rep, record_status="superseded")
    assert caught.value.code == "invalid_record_status"
