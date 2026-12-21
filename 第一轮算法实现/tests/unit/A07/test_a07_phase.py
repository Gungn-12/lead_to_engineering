"""phase_features: phase-local windows, gaps, quality gates, envelope timing."""

from __future__ import annotations

import inspect
import math

import numpy as np
import pytest

from smartmuscle.emg_features import (
    FEATURE_VERSION,
    EmgFeatureError,
    EmgSignal,
    phase_features,
    phase_feature_spec,
)
from a07_helpers import clean_quality, make_signal, phase, sine


def _phase_call(signal, start=100.0, end=612.0, **kwargs):
    return phase_features(signal, phase(start, end), clean_quality(), **kwargs)


def test_phase_welch_window_is_wholly_inside_phase_and_never_crosses_boundary():
    sig = make_signal(1500)
    r = _phase_call(sig, 100.0, 612.0)
    assert r.status == "available"
    assert r.diagnostics["sample_bounds"] == [50, 306]
    assert r.spectrum["n_windows"] == 1
    assert r.spectrum["window_start_samples"] == [50]
    assert r.spectrum["window_start_ms"] == [100.0]
    assert r.metrics["n_windows"].value == 1.0
    assert r.metrics["mdf_hz"].value == pytest.approx(79.98651575, abs=0.01)

    # A phase whose first sample is t=102ms starts a window at 102ms, not 100.
    r2 = _phase_call(sig, 101.0, 613.0)
    assert r2.spectrum["window_start_samples"] == [51]
    assert r2.spectrum["window_start_ms"] == [102.0]


def test_phase_255_samples_keeps_amplitude_only_and_nulls_welch_reason():
    sig = make_signal(1500)
    r = phase_features(sig, phase(0.0, 510.0), clean_quality())
    assert r.status == "available"
    assert r.metrics["n_windows"].value == 0.0
    assert r.metrics["mdf_hz"].value is None
    assert r.metrics["mdf_hz"].status == "unavailable"
    assert r.metrics["mdf_hz"].reason == "window_too_short"
    for key in ("band_20_60_ratio", "band_60_120_ratio", "band_120_210_ratio"):
        assert r.metrics[key].value is None and r.metrics[key].reason == "window_too_short"
    assert r.metrics["rms_uv"].value is not None
    assert r.metrics["mav_uv"].value is not None
    assert r.metrics["active_duration_ms"].value is not None
    assert r.spectrum["status"] == "unavailable"
    assert r.spectrum["reason"] == "window_too_short"
    assert r.spectrum["n_windows"] == 0
    assert r.spectrum["window_start_samples"] == []


def test_gap_splits_runs_and_400_valid_points_do_not_form_a_256_window():
    x = sine(10.0, 80.0, 500)
    sig_gap = make_signal(500, raw=x, filtered=x, gaps=((400.0, 600.0),))
    # Indices 200..299 (times 400..598 ms) are gap-invalid: valid runs are 200
    # and 200 samples, each below 256, so 400 valid samples cannot make a window.
    r = phase_features(sig_gap, phase(0.0, 1000.0), clean_quality())
    assert r.status == "available"
    assert r.diagnostics["n_valid_samples"] == 400
    assert r.coverage_fraction == pytest.approx(0.8)
    assert r.metrics["n_windows"].value == 0.0
    assert r.metrics["mdf_hz"].value is None
    assert r.metrics["mdf_hz"].reason == "window_too_short"
    assert r.diagnostics["valid_runs_in_phase"] == [[0, 200], [300, 500]]
    # Coverage-aware amplitude uses only valid samples, never inventing missing ones.
    valid = np.r_[x[:200], x[300:500]]
    assert r.metrics["rms_uv"].value == pytest.approx(float(np.sqrt(np.mean(valid ** 2))))

    # Without the gap the same 500 samples form two complete Welch windows.
    sig_flat = make_signal(500, raw=x, filtered=x)
    r_flat = phase_features(sig_flat, phase(0.0, 1000.0), clean_quality())
    assert r_flat.spectrum["n_windows"] == 2
    assert r_flat.spectrum["window_start_samples"] == [0, 128]
    assert r.metrics["n_windows"].value == 0.0


def test_valid_mask_warmup_samples_are_never_used_for_welch_or_envelope():
    sig = make_signal(1500)
    mask = [False] * 125 + [True] * (1500 - 125)
    sig = EmgSignal(
        raw_uv=sig.raw_uv, filtered_uv=sig.filtered_uv, start_ms=0.0,
        valid_mask=tuple(mask), source_ids=("emg-1",), session_id="s", rep_id="r",
    )
    r = phase_features(sig, phase(0.0, 1024.0), clean_quality())
    assert r.diagnostics["n_valid_samples"] == 387
    assert r.coverage_fraction == pytest.approx(387.0 / 512.0)
    assert r.spectrum["window_start_samples"] == [125, 253]
    assert r.spectrum["window_start_ms"] == [250.0, 506.0]
    assert r.spectrum["n_windows"] == 2
    assert r.envelope["window_start_ms"][0] == pytest.approx(250.0)
    assert r.metrics["n_envelope_windows"].value == len(r.envelope["time_ms"])
    # first envelope window starts at 125 samples because 125 is on the 5-hop grid
    assert min(r.envelope["window_start_ms"]) == pytest.approx(250.0)


def test_artifact_only_masks_the_affected_phase_not_the_other_phase():
    sig = make_signal(800)
    quality = {
        "status": "clean",
        "quality": 1.0,
        "contaminated_windows": [{"start_ms": 0.0, "end_ms": 600.0}],
    }
    conc = phase_features(sig, phase(0.0, 600.0, "concentric"), quality)
    ecc = phase_features(sig, phase(800.0, 1400.0, "eccentric"), quality)
    assert conc.status == "unavailable" and conc.reason == "emg_artifact_suspected"
    assert conc.metrics["rms_uv"].value is None
    assert conc.metrics["mdf_hz"].value is None
    assert conc.metrics["rms_uv"].reason == "emg_artifact_suspected"
    assert ecc.status == "available"
    assert ecc.metrics["mdf_hz"].value is not None
    assert ecc.metrics["rms_uv"].value is not None
    # Masking never deletes or rewrites samples: the same signal still yields
    # the same value on the clean phase.
    assert ecc.metrics["mdf_hz"].value == pytest.approx(
        phase_features(sig, phase(800.0, 1400.0, "eccentric"), clean_quality()).metrics["mdf_hz"].value
    )


def test_quality_not_assessed_or_unavailable_is_pending_with_null_values():
    sig = make_signal(1500)
    r_none = phase_features(sig, phase(100.0, 612.0), None)
    assert r_none.status == "pending"
    assert r_none.reason == "quality_not_assessed"
    assert all(m.value is None for m in r_none.metrics.values())
    assert all(m.status == "pending" for m in r_none.metrics.values())

    r_un = phase_features(sig, phase(100.0, 612.0), {"status": "unavailable"})
    assert r_un.status == "pending"
    assert r_un.reason == "quality_unavailable"

    r_cont = phase_features(sig, phase(100.0, 612.0), {"status": "contaminated", "reason": "contact"})
    assert r_cont.status == "unavailable"
    assert r_cont.reason == "emg_artifact_suspected"
    assert r_cont.quality == 0.0


def test_phase_pending_status_is_accepted_but_unavailable_status_is_blocked():
    sig = make_signal(1500)
    r = phase_features(sig, phase(100.0, 612.0), clean_quality())
    assert r.phase_status == "pending" and r.status == "available"
    blocked = phase_features(
        sig, phase(100.0, 612.0, status="unavailable", reason="no_turn"), clean_quality()
    )
    assert blocked.status == "unavailable"
    assert blocked.reason == "no_turn"
    assert blocked.metrics["rms_uv"].value is None


def test_phase_out_of_range_and_invalid_interval_error_behavior():
    sig = make_signal(1500)  # 3000 ms
    out = phase_features(sig, phase(2900.0, 3200.0), clean_quality())
    assert out.status == "unavailable" and out.reason == "phase_out_of_signal_range"
    assert out.metrics["mdf_hz"].value is None
    with pytest.raises(EmgFeatureError) as excinfo:
        phase_features(sig, {"start_ms": 200.0, "end_ms": 200.0}, clean_quality())
    assert excinfo.value.code == "invalid_phase_interval"


def test_phase_nonfinite_filtered_values_give_reason_not_nan():
    x = sine(10.0, 80.0, 1500)
    x[300] = np.nan
    sig = make_signal(1500, raw=x, filtered=x)
    r = phase_features(sig, phase(100.0, 612.0), clean_quality())
    assert r.status == "unavailable" and r.reason == "non_finite_emg"
    assert r.metrics["rms_uv"].value is None
    assert r.metrics["rms_uv"].reason == "non_finite_emg"


def test_rms_mav_use_the_selected_branch_and_valid_phase_samples():
    x = sine(10.0, 80.0, 1500)
    y = x * 0.5
    sig = make_signal(1500, raw=x, filtered=y)
    r = phase_features(sig, phase(100.0, 612.0), clean_quality())
    assert r.branch == "filtered"
    expected_slice = y[50:306]
    assert r.metrics["rms_uv"].value == pytest.approx(float(np.sqrt(np.mean(expected_slice ** 2))))
    assert r.metrics["mav_uv"].value == pytest.approx(float(np.mean(np.abs(expected_slice))))
    rr = phase_features(sig, phase(100.0, 612.0), clean_quality(), branch="raw")
    assert rr.branch == "raw"
    assert rr.metrics["rms_uv"].value == pytest.approx(float(np.sqrt(np.mean(x[50:306] ** 2))))
    assert rr.metrics["rms_uv"].value == pytest.approx(2.0 * r.metrics["rms_uv"].value, rel=1e-3)

    # amplitude is slice-based: sample at t=end is excluded (half-open)
    r2 = phase_features(sig, phase(100.0, 110.0), clean_quality())
    assert r2.diagnostics["sample_bounds"] == [50, 55]
    assert r2.metrics["n_samples"].value == 5.0


def test_envelope_times_are_physical_session_ms_and_whole_window_inside_phase():
    sig = make_signal(1500, start_ms=0.0)
    r = phase_features(sig, phase(100.0, 612.0), clean_quality())
    env = r.envelope
    assert env["time_ms"][0] == pytest.approx(125.0)
    assert env["window_start_ms"][0] == pytest.approx(100.0)
    assert env["window_end_ms"][0] == pytest.approx(150.0)
    assert env["hop_ms"] == 10.0 and env["window_ms"] == 50.0
    assert all(a >= 100.0 - 1e-9 and b <= 612.0 + 1e-9 for a, b in zip(env["window_start_ms"], env["window_end_ms"]))
    expected0 = float(np.sqrt(np.mean(np.asarray(sig.filtered_uv[50:75], dtype=float) ** 2)))
    assert env["value_uv"][0] == pytest.approx(expected0)
    assert env["time_ms"][0] == pytest.approx((env["window_start_ms"][0] + env["window_end_ms"][0]) / 2.0)
    assert len(env["time_ms"]) == len(env["value_uv"]) == len(env["window_start_ms"])

    # Physical time shifts with the signal's session origin.
    shifted = make_signal(1500, start_ms=10000.0)
    r2 = phase_features(shifted, phase(10100.0, 10612.0), clean_quality())
    assert r2.envelope["time_ms"][0] == pytest.approx(10125.0)
    assert r2.spectrum["window_start_ms"] == [10100.0]


def test_uniform_amplitude_cog_is_phase_midpoint_and_percent_scale():
    sig = make_signal(1500)
    r = phase_features(sig, phase(100.0, 800.0), clean_quality())
    assert r.metrics["cog_pct"].value == pytest.approx(50.0, abs=0.05)
    assert r.metrics["cog_ms"].value == pytest.approx(450.0, abs=0.3)
    assert 0.0 <= r.metrics["cog_pct"].value <= 100.0
    assert r.metrics["top10_energy_ratio"].value == pytest.approx(0.10, abs=0.01)
    assert r.metrics["top10_count"].value == math.ceil(0.1 * r.metrics["n_envelope_windows"].value)


def test_wavelet_switch_is_independent_and_does_not_change_welch_mdf():
    sig = make_signal(1500)
    off = phase_features(sig, phase(100.0, 612.0), clean_quality(), enable_wavelet=False)
    on = phase_features(sig, phase(100.0, 612.0), clean_quality(), enable_wavelet=True)
    assert off.wavelet is None
    assert "wavelet_d1_ratio" not in off.metrics
    assert on.wavelet["status"] == "available"
    assert "wavelet_d1_ratio" in on.metrics
    a = np.asarray(off.spectrum["psd_uv2_per_hz"], dtype=float)
    b = np.asarray(on.spectrum["psd_uv2_per_hz"], dtype=float)
    np.testing.assert_allclose(a, b, rtol=1e-14, atol=0.0)
    for key in ("mdf_hz", "band_20_60_ratio", "band_60_120_ratio", "band_120_210_ratio"):
        assert off.metrics[key].value == pytest.approx(on.metrics[key].value, rel=0.0, abs=0.0)
    ratio_sum = (
        sum(on.wavelet["detail_energy_ratios"].values()) + on.wavelet["approximation_energy_ratio"]
    )
    assert ratio_sum == pytest.approx(1.0, abs=1e-12)


def test_phase_feature_spec_and_provenance_are_phase_scoped():
    sig = make_signal(1500)
    r = phase_features(sig, phase(100.0, 612.0), clean_quality())
    spec = phase_feature_spec(r)
    assert spec["feature_scope"] == "phase"
    assert spec["mdf_profile"] == "welch_v04"
    assert spec["algorithm_version"] == "welch_v04"
    assert spec["window_type"] == "hann_periodic"
    assert spec["window_samples"] == 256 and spec["overlap_samples"] == 128
    assert spec["sampling_rate_hz"] == 500.0
    assert spec["branch"] == "filtered"
    assert spec["band_hz"] == [20.0, 210.0]
    assert r.mdf_profile == "welch_v04" and r.feature_version == FEATURE_VERSION
    assert r.spectrum["feature_scope"] == "phase"
    assert r.spectrum["mdf_profile"] == "welch_v04"
    assert r.spectrum["status"] == "available"


def test_progress_template_is_not_an_input_and_cannot_change_native_mdf():
    sig = make_signal(1500)
    params = inspect.signature(phase_features).parameters
    assert "progress" not in params and "progress_mapping" not in params and "template" not in params
    base = phase_features(sig, phase(100.0, 612.0), clean_quality())
    stretched_meta = dict(phase(100.0, 612.0))
    stretched_meta["progress_template"] = {"kind": "stretched", "scale": 2.0}
    stretched_meta["progress_mapping"] = [(0.0, 0.0), (0.5, 0.1), (1.0, 1.0)]
    other = phase_features(sig, stretched_meta, clean_quality())
    assert base.metrics["mdf_hz"].value == pytest.approx(other.metrics["mdf_hz"].value, abs=0.0)
    assert base.spectrum["window_start_ms"] == other.spectrum["window_start_ms"]
    assert "progress_template" not in base.diagnostics


def test_phase_features_without_clean_quality_has_no_numeric_metrics():
    sig = make_signal(1500)
    r = phase_features(sig, phase(100.0, 612.0), None)
    assert r.envelope is None and r.spectrum is None
    assert len(r.metrics) >= 20
    assert all(m.value is None for m in r.metrics.values())
