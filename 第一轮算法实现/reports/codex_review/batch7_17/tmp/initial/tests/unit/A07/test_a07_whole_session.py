"""A10 whole-repetition RMS/MDF provider (welch_v04, scope whole_session)."""

from __future__ import annotations

import json

import numpy as np
import pytest

from smartmuscle.classification.errors import FeatureInputError
from smartmuscle.classification.routing import _feature_vector_from_provider_result, classify_rep
from smartmuscle.classification.specs import CLASSES, get_feature_spec
from smartmuscle.classification.types import ClassifierModel
from smartmuscle.emg_features import (
    phase_features,
    whole_session_emg,
    whole_session_feature_spec,
    whole_session_features,
)
from smartmuscle.emg_features.whole_session import WS_NAMES, WS_UNITS
from smartmuscle.emg_features.whole_session import _relative_profile
from a07_helpers import clean_quality, make_signal, phase


def _signals(n: int = 5000, freq: float = 80.0, amp: float = 20.0):
    t = np.arange(n, dtype=np.float64) / 500.0
    emg = amp * np.sin(2.0 * np.pi * freq * t)
    k = n // 10
    flex = 5.0 + 2.0 * np.sin(np.arange(k) / 20.0) + 0.01 * np.arange(k)
    return {"emg": emg, "flex": flex}


REP = {"start_ms": 1000.0, "end_ms": 2000.0, "rep_id": "rep-1", "set_id": "set-1", "session_id": "sess-1"}


def _manual_14(signals, rep):
    emg = np.asarray(signals["emg"], dtype=np.float64)
    flex = np.asarray(signals["flex"], dtype=np.float64)
    a, b = rep["start_ms"], rep["end_ms"]
    i0, i1 = int(np.ceil(a / 2.0)), int(np.ceil(b / 2.0))
    sl = emg[i0:i1]
    rms = float(np.sqrt(np.mean(sl * sl)))
    lo, hi = int(np.ceil(a / 20.0)), int(np.floor(b / 20.0))
    boxes = emg[: (len(emg) // 10) * 10].reshape(-1, 10)
    u = np.sqrt(np.mean(boxes * boxes, axis=1))[lo:hi]
    w = flex[lo:hi] - np.median(flex[:250])
    p = np.percentile(w, [10, 50, 90, 100])
    return rms, u, w, p


def test_whole_session_provider_matches_frozen_a10_feature_spec():
    signals = _signals()
    provider = whole_session_features(REP, signals)
    spec = get_feature_spec("EMG_FLEX_WS")
    for field in (
        "feature_id", "feature_version", "feature_scope", "mdf_profile", "branch",
        "sampling_rate_hz", "window_type", "window_samples", "overlap_samples",
        "algorithm_version",
    ):
        assert provider[field] == getattr(spec, field), field
    assert tuple(provider["band_hz"]) == tuple(spec.band_hz)
    assert provider["feature_scope"] == "whole_session"
    assert provider["mdf_profile"] == "welch_v04"
    assert provider["branch"] == "raw"
    assert provider["algorithm_version"] == "welch_v04"
    assert provider["window_type"] == "hann_periodic"
    assert provider["window_samples"] == 256 and provider["overlap_samples"] == 128
    assert provider["sampling_rate_hz"] == 500.0
    assert tuple(provider["names"]) == spec.names == WS_NAMES
    assert tuple(provider["units"]) == spec.units == WS_UNITS
    assert len(provider["values"]) == 14
    assert all(isinstance(v, float) and np.isfinite(v) for v in provider["values"])
    json.dumps(provider)  # JSON-safe
    fv = _feature_vector_from_provider_result(provider)
    assert fv.spec == spec
    assert len(fv.values) == 14
    assert whole_session_feature_spec() == {
        "feature_id": spec.feature_id,
        "feature_version": spec.feature_version,
        "feature_scope": spec.feature_scope,
        "mdf_profile": spec.mdf_profile,
        "branch": spec.branch,
        "sampling_rate_hz": spec.sampling_rate_hz,
        "window_type": spec.window_type,
        "window_samples": spec.window_samples,
        "overlap_samples": spec.overlap_samples,
        "band_hz": list(spec.band_hz),
        "algorithm_version": spec.algorithm_version,
    }


def test_whole_session_rms_mdf_and_flex_quarter_values_follow_definitions():
    signals = _signals()
    res = whole_session_emg(REP, signals)
    assert res["status"] == "available" and res["reason"] is None
    assert res["n_samples"] == 500  # ceil(1000/2)..ceil(2000/2)
    assert res["n_windows"] == 2
    assert res["window_start_ms"] == [1000.0, 1256.0]
    assert res["rms_uv"] == pytest.approx(
        float(np.sqrt(np.mean(np.asarray(signals["emg"][500:1000]) ** 2)))
    )
    assert res["mdf_hz"] == pytest.approx(79.98651575, abs=0.01)
    rms, u, w, p = _manual_14(signals, REP)
    assert res["rms_uv"] == pytest.approx(rms, rel=1e-14)
    expected = [rms, res["mdf_hz"], *map(float, p)]
    expected += _relative_profile(u) + _relative_profile(w)
    np.testing.assert_allclose(res["values"], expected, rtol=1e-12, atol=1e-15)
    assert res["band_ratios"]["60_120"] > 0.99
    assert sum(res["band_ratios"].values()) == pytest.approx(1.0, abs=1e-12)
    assert res["diagnostics"]["emg_sample_range"] == [500, 1000]
    assert res["diagnostics"]["emg_bin_range"] == [50, 100]
    assert res["diagnostics"]["n_20ms_bins"] == 50
    assert res["diagnostics"]["flex_baseline_median_ADC"] == pytest.approx(float(np.median(signals["flex"][:250])))
    assert res["diagnostics"]["mdf_scope"].startswith("whole_session")
    names = res["names"]
    assert names[:6] == ["emg_rms_uV", "emg_mdf_Hz", "flex_delta_p10_ADC", "flex_delta_p50_ADC",
                         "flex_delta_p90_ADC", "flex_delta_p100_ADC"]
    assert names[6:10] == [f"emg_rel_mean_q{i}" for i in (1, 2, 3, 4)]
    assert names[10:14] == [f"flex_rel_mean_q{i}" for i in (1, 2, 3, 4)]


def test_whole_session_mdf_is_not_an_average_of_phase_mdfs():
    emg = np.concatenate([20.0 * np.sin(2 * np.pi * 60.0 * np.arange(2000) / 500.0),
                          20.0 * np.sin(2 * np.pi * 120.0 * np.arange(2000) / 500.0)])
    k = len(emg) // 10
    signals = {"emg": emg, "flex": 5.0 + 2.0 * np.sin(np.arange(k) / 20.0)}
    rep = {"start_ms": 0.0, "end_ms": 8000.0, "rep_id": "rep-x", "session_id": "s", "set_id": "x"}
    whole = whole_session_features(rep, signals)
    sig = make_signal(len(emg), raw=emg, filtered=emg)
    p1 = phase_features(sig, phase(0.0, 4000.0), clean_quality())
    p2 = phase_features(sig, phase(4000.0, 8000.0), clean_quality())
    phase_average = (p1.metrics["mdf_hz"].value + p2.metrics["mdf_hz"].value) / 2.0
    assert whole["feature_scope"] == "whole_session"
    assert p1.spectrum["feature_scope"] == "phase" and p2.spectrum["feature_scope"] == "phase"
    assert whole["values"][1] == pytest.approx(
        __import__("smartmuscle.emg_features.spectrum", fromlist=["welch_v04"]).welch_v04(emg).mdf_hz
    )
    assert abs(whole["values"][1] - phase_average) > 1.0
    assert "never an average of phase MDF" in whole["diagnostics"]["mdf_scope"]


def test_whole_session_null_reasons_for_short_zero_low_power_and_low_amplitude():
    signals = _signals()
    short = whole_session_emg({"start_ms": 1000.0, "end_ms": 1500.0, "rep_id": "r"}, signals)
    assert short["status"] == "unavailable" and short["reason"] == "window_too_short"
    assert short["values"] is None and short["mdf_hz"] is None

    zero_sig = {"emg": np.zeros(5000), "flex": signals["flex"]}
    z = whole_session_emg(REP, zero_sig)
    assert z["status"] == "unavailable" and z["reason"] == "zero_power"
    assert z["values"] is None

    tiny = {"emg": 1e-8 * signals["emg"], "flex": signals["flex"]}
    t = whole_session_emg(REP, tiny)
    assert t["status"] == "unavailable" and t["reason"] in {"low_power", "low_signal_amplitude"}
    assert t["values"] is None

    flat_flex = {"emg": signals["emg"], "flex": np.zeros(500)}
    f = whole_session_emg(REP, flat_flex)
    assert f["status"] == "unavailable" and f["reason"] == "low_signal_amplitude"

    no_flex = {"emg": signals["emg"]}
    nf = whole_session_emg(REP, no_flex)
    assert nf["status"] == "unavailable" and nf["reason"] == "flex_signal_unavailable"

    no_emg = {"flex": signals["flex"]}
    ne = whole_session_emg(REP, no_emg)
    assert ne["status"] == "unavailable" and ne["reason"] == "emg_signal_unavailable"

    short_flex = {"emg": signals["emg"], "flex": signals["flex"][:200]}
    sf = whole_session_emg(REP, short_flex)
    assert sf["status"] == "unavailable" and sf["reason"] == "flex_baseline_too_short"


def test_whole_session_provider_raises_a10_feature_input_error_with_code():
    signals = _signals()
    short_rep = {"start_ms": 1000.0, "end_ms": 1500.0}
    with pytest.raises(FeatureInputError) as excinfo:
        whole_session_features(short_rep, signals)
    assert excinfo.value.code == "window_too_short"
    with pytest.raises(FeatureInputError) as e2:
        whole_session_features(REP, {"emg": signals["emg"]})
    assert e2.value.code == "flex_signal_unavailable"
    with pytest.raises(FeatureInputError) as e3:
        whole_session_features(REP, {"emg": {"values": signals["emg"], "t_ms": np.arange(5000) * 2.0 + 1.0},
                                     "flex": signals["flex"]})
    assert e3.value.code == "non_native_time_grid"
    with pytest.raises(FeatureInputError) as e4:
        whole_session_features({"start_ms": 2000.0, "end_ms": 1000.0}, signals)
    assert e4.value.code == "invalid_rep_interval"


def test_whole_session_emg_shapes_mapping_channels_and_bounds():
    signals = _signals()
    e = whole_session_emg(REP, {"emg": {"values": signals["emg"]}, "flex": {"samples": signals["flex"]}})
    assert e["status"] == "available" and e["mdf_hz"] is not None
    out_of_bounds = whole_session_emg({"start_ms": 0.0, "end_ms": 20000.0}, signals)
    assert out_of_bounds["status"] == "unavailable" and out_of_bounds["reason"] == "emg_window_out_of_bounds"
    short_emg = whole_session_emg(REP, {"emg": signals["emg"][:600], "flex": signals["flex"]})
    assert short_emg["status"] == "unavailable" and short_emg["reason"] == "emg_window_out_of_bounds"
    # no exception for non-finite arrays: status + reason is returned
    bad = signals["emg"].copy()
    bad[10] = np.nan
    r = whole_session_emg(REP, {"emg": bad, "flex": signals["flex"]})
    assert r["status"] == "unavailable" and r["reason"] == "signal_not_finite"


class _DummyEstimator:
    classes_ = np.asarray(list(CLASSES))

    def predict_proba(self, matrix):
        matrix = np.asarray(matrix)
        out = np.full((matrix.shape[0], len(CLASSES)), 0.05, dtype=np.float64)
        out[:, 1] = 0.80
        return out


def test_a10_classify_rep_accepts_this_provider_for_no_imu_backup_route():
    signals = _signals()
    model = ClassifierModel(
        model_id="a07-synthetic-dummy", model_version="test-only",
        spec=get_feature_spec("EMG_FLEX_WS"), classes=CLASSES, estimator=_DummyEstimator(),
        applicable_path="test_only_synthetic",
    )
    availability = {
        "imu_available": False, "emg_available": True, "flex_available": True,
        "flex_calibrated": True, "emg_artifact": False,
    }
    result = classify_rep(
        REP, signals, availability, {"EMG_FLEX_WS": model},
        a07_feature_provider=whole_session_features,
    )
    assert result.status == "available", result.reason
    assert result.path == "emg_flex_whole_session"
    assert result.predicted_class == "curl"
    assert result.confidence == pytest.approx(0.80)

    # A data-domain refusal becomes an unavailable classification, not an exception.
    refused = classify_rep(
        {"start_ms": 1000.0, "end_ms": 1500.0}, signals, availability,
        {"EMG_FLEX_WS": model}, a07_feature_provider=whole_session_features,
    )
    assert refused.status == "unavailable"
    assert refused.predicted_class is None
    assert refused.reason == "window_too_short"
