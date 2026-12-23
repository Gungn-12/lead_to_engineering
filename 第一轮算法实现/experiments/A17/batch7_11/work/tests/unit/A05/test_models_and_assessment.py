from __future__ import annotations

import json
import math

import numpy as np
import pytest

from smartmuscle.emg_quality import (
    AutoSegment,
    FEATURE_NAMES_9,
    FEATURE_UNITS_9,
    RawRecording,
    RepWindow,
    assess_auto_rep,
    assess_rep,
    fit_quality,
    load_quality_model,
    save_quality_model,
)
from tests.unit.A05._helpers import fixed_model, synthetic_fold


def _emg_fixture():
    t_ms = np.arange(120, dtype=float) * 2.0
    emg = 50.0 * np.sin(2.0 * np.pi * 10.0 * t_ms / 1000.0) + 5.0
    accel = np.zeros((21, 3), dtype=float)
    accel[:, 0] = np.arange(21, dtype=float) * 0.25
    flex = 100.0 + 2.0 * np.arange(11, dtype=float)
    return emg, accel, flex


def test_fit_quality_uses_the_frozen_forest_and_prefix_order():
    fold = synthetic_fold()
    for fs in (2, 6, 9):
        model = fit_quality(fold, fs)
        assert model.status == "ready" and model.ready
        assert model.feature_set == fs
        assert model.feature_names == FEATURE_NAMES_9[:fs]
        assert model.feature_units == FEATURE_UNITS_9[:fs]
        assert model.threshold == 0.5
        est = model.estimator
        assert est.n_estimators == 80
        assert est.min_samples_leaf == 2
        assert est.class_weight == "balanced_subsample"
        assert est.random_state == 20261219
        assert model.training_rows == len(fold["labels"])
        p = model.predict_probability(fold["features"][0][:fs])
        assert p is not None and math.isfinite(p) and 0.0 <= p <= 1.0
        card = model.metadata()
        assert card["feature_columns"] == list(FEATURE_NAMES_9[:fs])
        assert card["applicable_path"]["streaming_eligible"] is False
        json.dumps(card, allow_nan=False)


def test_fit_quality_refuses_empty_positives_negative_and_missing_prefix_values():
    no_positive = fit_quality(synthetic_fold(no_positive=True), 6)
    assert no_positive.status == "unavailable"
    assert no_positive.reason == "no_positive_class_in_training_fold"
    assert no_positive.estimator is None
    assert no_positive.predict_probability([1, 2, 3, 4, 5, 6]) is None

    no_negative = fit_quality(synthetic_fold(no_negative=True), 6)
    assert no_negative.status == "unavailable"
    assert no_negative.reason == "no_negative_class_in_training_fold"

    # A None in the required 6D prefix is never filled with zero.
    missing6 = fit_quality(synthetic_fold(fs_missing=(3,)), 6)
    assert missing6.status == "unavailable"
    assert missing6.reason == "missing_or_nonfinite_training_features"
    # The same 2D prefix may still fit because columns 0,1 are intact.
    assert fit_quality(synthetic_fold(fs_missing=(3,)), 2).status == "ready"

    with pytest.raises(ValueError):
        fit_quality(synthetic_fold(), 7)


def test_model_roundtrip_is_separate_from_test_double_and_preserves_probability(a05_tmp):
    fold = synthetic_fold()
    model = fit_quality(fold, 9)
    out = a05_tmp / "roundtrip"
    model_path, card_path = save_quality_model(model, out)
    assert model_path.is_file() and card_path.is_file() and model_path.stat().st_size > 0
    loaded = load_quality_model(out)
    assert loaded.model_id == model.model_id and loaded.feature_set == 9
    for row in fold["features"][:8]:
        p1 = model.predict_probability(row[:9])
        p2 = loaded.predict_probability(row[:9])
        assert p1 is not None and p2 is not None
        assert math.isclose(p1, p2, rel_tol=0.0, abs_tol=1e-15)
    assert loaded.metadata()["estimator"]["parameters"]["n_jobs"] == 1


def test_assess_rep_returns_probability_and_only_emg_comparison_gate():
    emg, accel, flex = _emg_fixture()
    raw = RawRecording(emg_uv=emg, accel_m_s2=accel, flex_adc=flex)
    rep = RepWindow(0.0, 200.0, rep_id="rep-17", boundary_source="given")
    hit = assess_rep(raw, rep, fixed_model(0.75, feature_set=9))
    assert hit.status == "contaminated" and hit.is_contaminated is True
    assert hit.probability == pytest.approx(0.75) and hit.threshold == 0.5
    assert hit.affected_metrics.scope == "rep"
    assert hit.affected_metrics.rep_id == "rep-17"
    assert hit.affected_metrics.windows == (rep.to_window(),)
    assert set(hit.restricted_metric_keys) == {"emg.local.*", "emg.cross_modal.*"}
    assert hit.affected_metrics.affects("emg.local.compare") is True
    assert hit.affected_metrics.affects("emg.cross_modal.joint") is True
    for key in ("rep.count", "rep.status", "pace.rhythm", "video.rom", "encoder.speed"):
        assert hit.affected_metrics.affects(key) is False
    # A consumer can gate only these restricted families; its count/speed
    # cache is untouched because A05 returns no delete/retrain operation.
    independent = {"rep.count": 7, "rep.status": "countable", "pace.rhythm": 1.8, "video.rom": 0.9, "encoder.speed": 0.42}
    emg_metrics = {"emg.local.compare": 0.5, "emg.cross_modal.joint": 0.2}
    kept = {k: v for k, v in {**independent, **emg_metrics}.items() if not hit.affected_metrics.affects(k)}
    assert kept == independent
    json.dumps(hit.to_dict(), allow_nan=False)

    clean = assess_rep(raw, rep, fixed_model(0.2, feature_set=9))
    assert clean.status == "clean" and clean.is_contaminated is False
    assert clean.affected_metrics.action == "none" and clean.restricted_metric_keys == ()
    assert assess_rep(raw, rep, fixed_model(0.5, feature_set=9)).is_contaminated is True
    assert assess_rep(raw, rep, fixed_model(0.499, feature_set=9)).is_contaminated is False


def test_missing_flex_disables_only_the_joint_9d_model_not_emg_6d_or_independent_outputs():
    emg, accel, flex = _emg_fixture()
    raw_no_flex = RawRecording(emg_uv=emg, accel_m_s2=accel, flex_adc=None)
    raw_with_flex = RawRecording(emg_uv=emg, accel_m_s2=accel, flex_adc=flex)
    rep = RepWindow(0.0, 200.0, rep_id="rep-flex-loss")
    models = {fs: fixed_model(0.75, feature_set=fs) for fs in (2, 6, 9)}

    a2 = assess_rep(raw_no_flex, rep, models[2])
    a6 = assess_rep(raw_no_flex, rep, models[6])
    a9 = assess_rep(raw_no_flex, rep, models[9])
    assert a2.status == "contaminated" and a6.status == "contaminated"
    assert a6.features.values[6] is not None and a6.features.values[7] is None
    assert a9.status == "unavailable" and a9.probability is None and a9.is_contaminated is None
    assert a9.affected_metrics.action == "none" and a9.restricted_metric_keys == ()
    assert "flex_stream_absent" in a9.reason
    # Adding FLEX restores the 9D path, while the 6D result is unchanged.
    a6_full = assess_rep(raw_with_flex, rep, models[6])
    a9_full = assess_rep(raw_with_flex, rep, models[9])
    assert a6_full.probability == a6.probability
    assert a9_full.status == "contaminated" and a9_full.probability == pytest.approx(0.75)
    # No model writes counts/velocity; its only hit output is the EMG gate.
    for assessment in (a2, a6, a9, a9_full):
        assert assessment.affected_metrics.affects("rep.count") is False
        assert assessment.affected_metrics.affects("pace.rhythm") is False


def test_unlocalizable_rep_id_masks_session_family_and_bad_boundaries_refuse():
    emg, accel, flex = _emg_fixture()
    raw = RawRecording(emg_uv=emg, accel_m_s2=accel, flex_adc=flex)
    no_id = assess_rep(raw, RepWindow(0.0, 200.0, rep_id=None), fixed_model(0.75, feature_set=9))
    assert no_id.status == "contaminated" and no_id.affected_metrics.scope == "session"
    assert no_id.affected_metrics.rep_id is None
    assert set(no_id.restricted_metric_keys) == {"emg.local.*", "emg.cross_modal.*"}

    pending = assess_rep(raw, RepWindow(0.0, 200.0, rep_id="pending", status="pending"), fixed_model(0.75, feature_set=9))
    assert pending.status == "unavailable" and pending.probability is None
    assert pending.reason == "rep_not_confirmed:pending"

    unavailable_model = fixed_model(0.75, feature_set=9, status="unavailable")
    refused_model = assess_rep(raw, RepWindow(0.0, 200.0, rep_id="model-bad"), unavailable_model)
    assert refused_model.status == "unavailable" and refused_model.probability is None


def test_auto_segment_entry_refuses_given_model_and_accepts_only_separately_fitted_auto_model():
    emg, accel, flex = _emg_fixture()
    raw = RawRecording(emg_uv=emg, accel_m_s2=accel, flex_adc=flex)
    auto_seg = AutoSegment("a09-seg-0001", 0.0, 200.0, revision=2, rep_id="auto-rep-1")
    given_model = fixed_model(0.75, feature_set=9, boundary_source="given")
    refused = assess_auto_rep(raw, auto_seg, given_model)
    assert refused.status == "unavailable" and refused.probability is None
    assert refused.reason == "model_boundary_source_mismatch"
    assert refused.boundary_source == "a09_auto"

    auto_model = fixed_model(0.75, feature_set=9, boundary_source="a09_auto")
    accepted = assess_auto_rep(raw, auto_seg, auto_model)
    assert accepted.status == "contaminated" and accepted.boundary_source == "a09_auto"
    assert accepted.rep_id == "auto-rep-1"
    assert accepted.affected_metrics.scope == "rep"

    pending_seg = AutoSegment("a09-seg-0002", 0.0, 200.0, status="pending")
    pending = assess_auto_rep(raw, pending_seg, auto_model)
    assert pending.status == "unavailable" and pending.reason == "rep_not_confirmed:pending"
