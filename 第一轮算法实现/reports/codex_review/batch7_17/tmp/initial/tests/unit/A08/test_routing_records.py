from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest

from smartmuscle.calibration import Calibration
from smartmuscle.detection import (
    CAUSAL_STREAMING,
    Candidate,
    RecordAdapterError,
    build_base_features,
    candidate_to_contract,
    route_paths,
    watermark_record,
    predict_offline,
    arrays_from_native_view,
    feature_columns,
)
from smartmuscle.detection.routing import no_flex_fallback
from smartmuscle.core import validate_record
from _helpers import FirstFeatureEstimator, make_detector_model

ROOT = Path(__file__).resolve().parents[3]


def _load_calibration(name):
    p = ROOT / "experiments" / "A04" / "samples" / name
    data = json.loads(p.read_text(encoding="utf-8"))
    return Calibration.from_record(data["expected"]["record"])


def test_a04_valid_calibration_routes_main_flex_and_independent_flex():
    cal = _load_calibration("02_three_trials.json")
    d = route_paths(cal)
    assert d.flex_gate["use_flex"] is True
    assert d.primary == "emg_imu_flex"
    assert "emg_imu_flex" in d.allowed_modes and "flex" in d.allowed_modes
    assert d.independent_flex == "flex"
    assert d.disabled_reasons == {}
    assert no_flex_fallback(d.allowed_modes) == ("emg_imu", "imu")


def test_a04_uncalibrated_polarity_selects_no_flex_path_and_explains_reason():
    cal = _load_calibration("05_flex_uncalibrated.json")
    d = route_paths(cal)
    assert d.flex_gate["use_flex"] is False
    assert d.primary == "emg_imu"
    assert d.independent_flex is None
    assert "emg_imu_flex" not in d.allowed_modes and "flex" not in d.allowed_modes
    assert "emg_imu_flex" in d.disabled_reasons
    assert "flex_gate_closed" in d.disabled_reasons["emg_imu_flex"]
    assert "emg_flex" not in d.allowed_modes
    # unavailable modalities / missing calibration also disable flex, never zero-fill
    dn = route_paths(None, available_modalities=("emg", "imu"))
    assert dn.primary == "emg_imu" and dn.flex_gate["use_flex"] is False
    di = route_paths(cal, available_modalities=("imu",))
    assert di.primary == "imu" and di.allowed_modes == ("imu",)


def _candidate():
    return Candidate(
        candidate_id="a08:emg:test:c1",
        path_id="a08:causal_streaming:emg",
        mode="emg",
        profile=CAUSAL_STREAMING,
        source_path="a08:causal_streaming:emg",
        start_ms=100.0, end_ms=300.0, score=0.9,
        status="closed", complete=True, reason="hysteresis_exit_confirmed",
        event_time_ms=100.0, available_at_ms=400.0, onset_available_at_ms=200.0,
        n_bins=2, segment_id=0, session_id="sess-test",
        source_ids=("stream-emg-1",), model_id="test-emg",
    )


def test_candidate_contract_adapter_is_tentative_uncountable_and_schema_valid():
    c = _candidate()
    rec = candidate_to_contract(c, source_ids=["stream-emg-1"], side="right")
    result = validate_record(rec, record_type="candidate")
    assert result.valid, result.errors
    assert rec["countable"] is False
    assert rec["status"] == "tentative"
    assert rec["available_at_ms"] == 400.0 and rec["event_time_ms"] == 100.0
    assert rec["revision_time_ms"] >= rec["available_at_ms"]
    assert rec["source_path"].startswith("a08:causal_streaming:")
    # offline baseline candidates have no causal availability -> adapter must refuse
    bad = c.to_dict()
    bad["available_at_ms"] = None
    with pytest.raises(RecordAdapterError):
        candidate_to_contract(bad, source_ids=["stream-emg-1"])


def test_watermark_record_adapter_validates_min_semantics():
    rec = watermark_record(
        record_id="wm-a08-test-1", session_id="sess-test",
        path_id="a08:causal_streaming:emg_imu",
        source_ids=["stream-emg-1", "stream-imu-1"],
        required_stream_ids=["stream-emg-1", "stream-imu-1"],
        coverage_ids=["cov-emg-1", "cov-imu-1"],
        watermark_ms=250.0, available_at_ms=260.0,
        note="min(coverage_right) of required channels",
    )
    assert validate_record(rec, record_type="watermark").valid
    assert rec["watermark_ms"] == 250.0 and rec["available_at_ms"] >= 250.0


def test_real_a02_inference_view_to_base_and_causal_offline_prediction():
    from datasets import build_manifest, iter_sessions, load_inference_view
    manifest = build_manifest()
    entry = list(iter_sessions(manifest))[0]
    view = load_inference_view(entry)
    arr = arrays_from_native_view(view)
    assert (len(arr.emg), len(arr.imu), len(arr.flex)) == (180000, 36000, 18000)
    assert arr.imu.shape == (36000, 9)
    base, rest = build_base_features(arr.emg, arr.imu, arr.flex)
    assert base["emg"].shape == (3600, 2)
    assert base["imu"].shape == (3600, 7)
    assert base["flex"].shape == (3600, 2)
    assert rest.emg_bins == 50 and rest.flex_raw_points == 250
    cols = feature_columns(CAUSAL_STREAMING, "emg_imu_flex")
    m = make_detector_model("emg_imu_flex", estimator=FirstFeatureEstimator(),
                            enter=0.8, exit=0.4, confirm_frames=1, warmup_bins=50)
    pred = predict_offline(view, m)
    assert pred.profile == CAUSAL_STREAMING and pred.n_bins == 3600
    assert pred.warmup_bins == 50
    assert np.isnan(pred.probabilities[:50]).all()
    assert np.isfinite(pred.probabilities[50:]).all()
    assert pred.streaming_eligible is True
    assert pred.available_at_ms is not None and pred.available_at_ms[0] == 100.0
    assert pred.coverage["probability_bins"] == 3550
    assert pred.coverage["fraction"] == pytest.approx(3550 / 3600)
    assert all(c.available_at_ms is not None for c in pred.candidates)


def test_a04_negative_polarity_still_allows_flex_paths_with_sign_from_calibration():
    data = json.loads((ROOT / "experiments" / "A04" / "samples" /
                       "04_flex_polarity_negative.json").read_text(encoding="utf-8"))
    cal = Calibration.from_record(data["input"]["calibration"])
    assert cal.flex_polarity == -1
    d = route_paths(cal)
    assert d.flex_gate["use_flex"] is True
    assert d.primary == "emg_imu_flex" and d.independent_flex == "flex"
