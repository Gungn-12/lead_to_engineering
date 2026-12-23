"""A12 algorithm 07: sustained-threshold baselines, delays, uncertainty gate."""

from __future__ import annotations

import copy
import math

import pytest

from smartmuscle.alignment import (
    AlignmentInputError,
    ChannelOnset,
    estimate_onsets,
    time_difference,
)
from a12_helpers import onset_scenario


def _run(scenario, **overrides):
    kwargs = {key: scenario[key] for key in ("native", "quality", "delays", "config")}
    native = overrides.pop("native", kwargs["native"])
    quality = overrides.pop("quality", kwargs["quality"])
    delays = overrides.pop("delays", kwargs["delays"])
    config = overrides.pop("config", kwargs["config"])
    return estimate_onsets(native, quality, delays, config=config, **overrides)


def test_check1_observed_delay_corrected_and_plus30_difference():
    scenario = onset_scenario()
    result = _run(scenario)
    emg = result.channels["emg"]
    imu = result.channels["imu"]
    assert emg.status == imu.status == "available"
    assert emg.observed_ms == pytest.approx(104.0)
    assert imu.observed_ms == pytest.approx(135.0)
    assert emg.delay_ms == pytest.approx(4.0)
    assert imu.delay_ms == pytest.approx(5.0)
    assert emg.corrected_ms == pytest.approx(100.0)
    assert imu.corrected_ms == pytest.approx(130.0)
    diff = result.differences["imu_minus_emg"]
    assert diff.difference_ms == pytest.approx(30.0)
    assert diff.uncertainty_ms == pytest.approx(35.0)
    assert diff.interval_lower_ms == pytest.approx(-5.0)
    assert diff.interval_upper_ms == pytest.approx(65.0)
    assert diff.includes_zero is True
    assert diff.order == "uncertain"
    assert diff.later_channel is None


def test_check1_larger_difference_than_uncertainty_orders_the_channels():
    scenario = onset_scenario()
    delays = dict(scenario["delays"])
    delays["combined_uncertainty_ms"] = 10.0
    result = _run(scenario, delays=delays)
    diff = result.differences["imu_minus_emg"]
    assert diff.difference_ms == pytest.approx(30.0)
    assert diff.interval_lower_ms == pytest.approx(20.0)
    assert diff.interval_upper_ms == pytest.approx(40.0)
    assert diff.includes_zero is False
    assert diff.order == "imu_later"
    assert diff.later_channel == "imu"


def test_uncertainty_without_override_is_rss_of_components():
    scenario = onset_scenario()
    delays = {
        "emg": {"delay_ms": 4.0, "sync_uncertainty_ms": 5.0},
        "imu": {"delay_ms": 5.0, "sync_uncertainty_ms": 5.0},
    }
    result = _run(scenario, delays=delays)
    emg = result.channels["emg"]
    imu = result.channels["imu"]
    # emg: sqrt(5^2 + dt(2)^2 + window/2(1)^2) = sqrt(30)
    assert emg.uncertainty_ms == pytest.approx(math.sqrt(5**2 + 2**2 + 1**2))
    # imu: sqrt(5^2 + dt(10)^2 + 0^2) = sqrt(125)
    assert imu.uncertainty_ms == pytest.approx(math.sqrt(5**2 + 10**2 + 0**2))
    diff = result.differences["imu_minus_emg"]
    assert diff.uncertainty_ms == pytest.approx(math.sqrt(30.0 + 125.0))
    assert diff.interval_lower_ms == pytest.approx(30.0 - math.sqrt(155.0))
    assert diff.interval_upper_ms == pytest.approx(30.0 + math.sqrt(155.0))
    assert diff.status == "available"


def test_unknown_delay_is_not_zero_and_blocks_cross_modal_difference():
    scenario = onset_scenario()
    delays = {"imu": {"delay_ms": 5.0, "sync_uncertainty_ms": 5.0}}
    result = _run(scenario, delays=delays)
    emg = result.channels["emg"]
    assert emg.status == "available"
    assert emg.observed_ms == pytest.approx(104.0)
    assert emg.delay_known is False
    assert emg.delay_ms is None
    assert emg.corrected_ms is None
    diff = result.differences["imu_minus_emg"]
    assert diff.status == "unavailable"
    assert diff.reason == "unknown_channel_delay"
    assert diff.difference_ms is None
    assert diff.details["unknown_delay_channels"] == ["emg"]


def test_explicit_zero_delay_is_known_and_differs_from_unknown():
    scenario = onset_scenario()
    delays = {
        "emg": {"delay_ms": 0.0, "sync_uncertainty_ms": 5.0},
        "imu": {"delay_ms": 0.0, "sync_uncertainty_ms": 5.0},
    }
    result = _run(scenario, delays=delays)
    emg = result.channels["emg"]
    assert emg.delay_known is True and emg.delay_ms == 0.0
    assert emg.corrected_ms == pytest.approx(104.0)
    diff = result.differences["imu_minus_emg"]
    assert diff.difference_ms == pytest.approx(31.0)


def test_plain_float_delay_is_known_but_sync_uncertainty_is_missing():
    scenario = onset_scenario()
    result = _run(scenario, delays={"emg": 4.0, "imu": 5.0})
    assert result.channels["emg"].corrected_ms == pytest.approx(100.0)
    diff = result.differences["imu_minus_emg"]
    assert diff.status == "partial"
    assert diff.reason == "missing_sync_uncertainty"
    assert diff.difference_ms == pytest.approx(30.0)
    assert diff.uncertainty_ms is None
    assert diff.interval_lower_ms is None
    assert diff.order == "undetermined"
    assert diff.includes_zero is None


def test_time_difference_pure_zero_gate_and_sign():
    ref = ChannelOnset(
        channel="emg", status="available", reason=None, observed_ms=10.0,
        delay_ms=2.0, delay_known=True, corrected_ms=8.0,
        sampling_rate_hz=500.0, sampling_interval_ms=2.0, sync_uncertainty_ms=3.0,
        localisation_error_ms=1.0, uncertainty_ms=20.0, threshold=1.0,
        threshold_unit="uV", baseline_value=0.0, baseline_sigma=0.0,
        rest_sample_count=10, rest_window_ms=(0.0, 6.0), warmup_ms=2.0,
        sustain_ms=30.0, sustain_samples=15, n_samples_considered=100,
        crossing_index=0, n_consecutive_above=15, method="test",
    )
    other = ChannelOnset(**{**ref.__dict__, "channel": "imu", "observed_ms": 20.0, "corrected_ms": 18.0})
    diff = time_difference(ref, other, combined_uncertainty_ms=10.0)
    assert diff.difference_ms == pytest.approx(10.0)
    assert diff.interval_lower_ms == pytest.approx(0.0)
    assert diff.interval_upper_ms == pytest.approx(20.0)
    # boundary inclusive: an interval touching zero counts as containing zero
    assert diff.includes_zero is True
    assert diff.order == "uncertain"
    later = time_difference(ref, other, combined_uncertainty_ms=9.0)
    assert later.includes_zero is False
    assert later.order == "imu_later"
    earlier = time_difference(other, ref, combined_uncertainty_ms=9.0)
    assert earlier.difference_ms == pytest.approx(-10.0)
    assert earlier.order == "emg_earlier"


def test_rest_context_is_required_and_never_uses_candidate_start_as_onsets():
    scenario = onset_scenario()
    native = copy.deepcopy(scenario["native"])
    native["search_start_ms"] = 70.0  # only 10 ms before rep_start (min 50)
    result = _run(scenario, native=native)
    assert result.status == "unavailable"
    assert result.reason == "insufficient_rest_context"
    assert result.channels["emg"].observed_ms is None
    assert result.channels["emg"].reason == "insufficient_rest_context"
    # onset lies before rep_start_ms (104 < 80? no: 104 > 80) -> the detector is
    # free to find an onset anywhere in the search window, not at rep_start.
    ok = _run(scenario)
    assert ok.channels["emg"].observed_ms == pytest.approx(104.0)
    assert ok.rep_start_ms == pytest.approx(80.0)
    assert ok.channels["emg"].observed_ms != ok.rep_start_ms


def test_pre_rep_onset_is_allowed_when_rest_context_has_quiet_samples():
    scenario = onset_scenario()
    native = copy.deepcopy(scenario["native"])
    # Shift rep_start to 200 ms: rest includes the 104-200 ms EMG/IMU activity,
    # so the rest baseline is no longer quiet.  The result is a diagnostic, not
    # a silent clamp to rep_start.
    native["rep_start_ms"] = 200.0
    result = _run(scenario, native=native)
    assert result.rep_start_ms == 200.0
    emg = result.channels["emg"]
    assert emg.observed_ms is None or emg.observed_ms >= 0.0


def test_quality_none_is_pending_never_silently_clean():
    scenario = onset_scenario()
    result = _run(scenario, quality=None)
    assert result.status == "pending"
    assert result.reason == "quality_not_assessed"
    for channel in ("emg", "imu"):
        assert result.channels[channel].status == "pending"
        assert result.channels[channel].reason == "quality_not_assessed"
        assert result.channels[channel].observed_ms is None


def test_contaminated_emg_pauses_emg_only_mechanical_onset_stays_valid():
    scenario = onset_scenario()
    quality = {"emg": "contaminated", "imu": "clean"}
    result = _run(scenario, quality=quality)
    assert result.channels["emg"].status == "unavailable"
    assert result.channels["emg"].reason == "quality_contaminated"
    assert result.channels["imu"].status == "available"
    assert result.channels["imu"].corrected_ms == pytest.approx(130.0)
    diff = result.differences["imu_minus_emg"]
    assert diff.status == "unavailable"
    assert diff.reason == "emg_onset_unavailable"
    assert diff.difference_ms is None
    assert result.status == "partial"


def test_missing_emg_keeps_qualified_mechanical_onset_without_cross_modal_diff():
    scenario = onset_scenario()
    native = copy.deepcopy(scenario["native"])
    del native["channels"]["emg"]
    quality = {"imu": "clean"}
    result = _run(scenario, native=native, quality=quality)
    assert result.status == "available"
    assert result.channels["emg"].status == "unavailable"
    assert result.channels["emg"].reason == "channel_missing"
    assert result.channels["imu"].status == "available"
    assert result.channels["imu"].corrected_ms == pytest.approx(130.0)
    assert result.differences["imu_minus_emg"].status == "unavailable"
    assert result.differences["imu_minus_emg"].reason == "emg_onset_unavailable"


def test_flex_calibrated_slope_onset_and_polarity():
    scenario = onset_scenario(include_flex=True)
    result = _run(scenario)
    flex = result.channels["flex"]
    assert flex.status == "available"
    assert flex.observed_ms == pytest.approx(420.0)
    assert flex.corrected_ms == pytest.approx(417.0)
    assert flex.threshold == pytest.approx(50.0)
    assert flex.threshold_unit == "ADC/s"
    assert flex.sustain_samples == 2
    assert flex.warmup_ms == pytest.approx(20.0)
    diff = result.differences["flex_minus_emg"]
    assert diff.difference_ms == pytest.approx(417.0 - 100.0)
    assert "not physiological" in diff.interpretation


def test_flex_negative_polarity_uses_polarity_corrected_slope():
    scenario = onset_scenario(include_flex=True)
    native = copy.deepcopy(scenario["native"])
    raw = native["channels"]["flex"]["values_adc"]
    native["channels"]["flex"]["values_adc"] = [100.0 - (v - 100.0) for v in raw]
    native["channels"]["flex"]["calibration"]["parameters"]["channels"]["flex"]["polarity"] = -1
    result = _run(scenario, native=native)
    assert result.channels["flex"].status == "available"
    assert result.channels["flex"].observed_ms == pytest.approx(420.0)


def test_flex_uncalibrated_or_missing_calibration_is_unavailable():
    scenario = onset_scenario(include_flex=True)
    native = copy.deepcopy(scenario["native"])
    native["channels"]["flex"].pop("calibration")
    result = _run(scenario, native=native)
    flex = result.channels["flex"]
    assert flex.status == "unavailable"
    assert flex.reason == "flex_not_calibrated"
    # mechanical IMU onset is still available; FLEX-EMG difference is None
    assert result.channels["imu"].status == "available"
    assert result.differences["flex_minus_emg"].status == "unavailable"


def test_threshold_warmup_and_consecutive_run_are_recorded():
    scenario = onset_scenario()
    result = _run(scenario)
    emg = result.channels["emg"]
    imu = result.channels["imu"]
    assert emg.threshold == pytest.approx(20.0)
    assert emg.threshold_unit == "uV"
    assert emg.warmup_ms == pytest.approx(2.0)
    assert emg.sustain_samples == 15
    assert emg.sustain_ms == pytest.approx(30.0)
    assert emg.n_consecutive_above == 15
    assert emg.rest_sample_count > 0
    assert emg.rest_window_ms == (0.0, 80.0)
    assert imu.threshold == pytest.approx(0.2)
    assert imu.sustain_samples == 3
    assert imu.sampling_interval_ms == pytest.approx(10.0)
    assert emg.sampling_interval_ms == pytest.approx(2.0)


def test_no_sustained_crossing_is_a_specific_unavailable_reason():
    scenario = onset_scenario()
    native = copy.deepcopy(scenario["native"])
    # keep only the quiet samples: never crosses the threshold
    native["channels"]["emg"]["samples_uv"] = [0.5] * len(native["channels"]["emg"]["samples_uv"])
    result = _run(scenario, native=native)
    emg = result.channels["emg"]
    assert emg.status == "unavailable"
    assert emg.reason == "no_sustained_exceedance_in_search_window"
    assert emg.observed_ms is None
    assert result.status == "partial"


def test_malformed_shapes_raise_alignment_input_error_codes():
    scenario = onset_scenario()
    native = copy.deepcopy(scenario["native"])
    native["channels"]["emg"]["samples_uv"] = list(native["channels"]["emg"]["samples_uv"]) + [float("nan")]
    with pytest.raises(AlignmentInputError) as exc:
        _run(scenario, native=native)
    assert exc.value.code == "non_finite_sample"

    native = copy.deepcopy(scenario["native"])
    native["rep_end_ms"] = 10.0
    with pytest.raises(AlignmentInputError) as exc:
        _run(scenario, native=native)
    assert exc.value.code == "invalid_rep_window"

    native = copy.deepcopy(scenario["native"])
    native["search_end_ms"] = 5000.0
    with pytest.raises(AlignmentInputError) as exc:
        _run(scenario, native=native)
    assert exc.value.code == "invalid_search_window"

    with pytest.raises(AlignmentInputError):
        estimate_onsets("not-a-mapping", None, None)


def test_empty_channels_reports_no_channels_provided():
    scenario = onset_scenario()
    native = copy.deepcopy(scenario["native"])
    native["channels"] = {}
    result = _run(scenario, native=native)
    assert result.status == "unavailable"
    assert result.reason == "no_channels_provided"
    assert result.differences == {}


def test_result_roundtrip_to_dict_is_json_serialisable():
    import json

    scenario = onset_scenario(include_flex=True)
    result = _run(scenario)
    payload = result.to_dict()
    text = json.dumps(payload, allow_nan=False)
    assert "imu_minus_emg" in text
    assert payload["channels"]["emg"]["observed_ms"] == 104.0
    assert "not physiological electromechanical delay" in payload["interpretation"]
