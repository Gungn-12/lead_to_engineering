"""Training, exact feature order validation, class-column order and manifests."""

from __future__ import annotations

from dataclasses import replace

import numpy as np
import pytest

from smartmuscle.classification import (
    B_NAMES,
    BP_NAMES,
    CLASSES,
    FeatureInputError,
    FeatureTable,
    FeatureVector,
    ModelArtifactError,
    ModelCompatibilityError,
    a01_model_manifest,
    compatibility_issues,
    extract_features,
    get_feature_spec,
    load_classifier_model,
    save_classifier_model,
    train_classifier,
)
from smartmuscle.core import validate_record

from a10_helpers import make_model, probabilities_for, synthetic_signals


def _small_table(profile: str = "B") -> FeatureTable:
    spec = get_feature_spec(profile)
    rng = np.random.default_rng(10)
    subjects: list[str] = []
    labels: list[str] = []
    rows: list[list[float]] = []
    for subject in ("S1", "S2"):
        for class_index, label in enumerate(CLASSES):
            for replicate in range(2):
                base = np.full(len(spec.names), 0.25 * class_index + 0.05 * replicate, dtype=float)
                rows.append((base + rng.normal(0.0, 0.01, len(spec.names))).tolist())
                subjects.append(subject)
                labels.append(label)
    return FeatureTable(
        spec=spec,
        values=np.asarray(rows, dtype=float),
        subjects=tuple(subjects),
        labels=tuple(labels),
    )


def _small_signals():
    return synthetic_signals()


def test_train_classifier_uses_only_training_fold_and_frozen_rf_parameters():
    table = _small_table("BP")
    model = train_classifier(
        {"fold_id": "LOSO-S2", "held_out_subject": "S2"},
        table,
        profile="BP",
        n_jobs=1,
    )
    assert model.model_id == "a10_bp_loso-s2"
    assert model.model_version == "1.0.0"
    assert model.spec == get_feature_spec("BP")
    assert model.classes == CLASSES
    assert model.training_metadata["fold_id"] == "LOSO-S2"
    assert model.training_metadata["train_subject_ids"] == ["S1"]
    assert model.training_metadata["test_subject_ids"] == ["S2"]
    assert model.training_metadata["train_example_count"] == 10
    assert "S2" not in model.training_metadata["train_subject_ids"]
    # The held-out subject's rows never enter fit; the fit itself has only S1 targets.
    assert len(model.estimator.estimators_) == 100
    assert model.estimator.max_features == "sqrt"
    assert model.estimator.min_samples_leaf == 2
    assert model.estimator.class_weight == "balanced_subsample"
    assert model.estimator.random_state == 20261130
    assert model.estimator.n_estimators == 100
    # A second same-fold fit is deterministic under the frozen seed.
    again = train_classifier({"fold_id": "LOSO-S2", "held_out_subject": "S2"}, table, profile="BP", n_jobs=1)
    fv = FeatureVector(spec=get_feature_spec("BP"), values=tuple(table.values[0]))
    assert model.predict_proba(fv) == again.predict_proba(fv)


def test_train_classifier_rejects_fold_leakage_and_missing_training_classes():
    table = _small_table("B")
    with pytest.raises(FeatureInputError) as error:
        train_classifier({"train_subjects": ["S1"], "test_subjects": ["S1"]}, table, profile="B", n_jobs=1)
    assert error.value.code == "fold_leakage"

    # Build a training fold S1 that lacks "fly"; even if S2 has it, S2 is held out.
    keep = [i for i, (subject, label) in enumerate(zip(table.subjects, table.labels)) if not (subject == "S1" and label == "fly")]
    deficient = FeatureTable(
        spec=table.spec,
        values=table.values[keep],
        subjects=tuple(table.subjects[i] for i in keep),
        labels=tuple(table.labels[i] for i in keep),
    )
    with pytest.raises(FeatureInputError) as error:
        train_classifier({"train_subjects": ["S1"], "test_subjects": ["S2"]}, deficient, profile="B", n_jobs=1)
    assert error.value.code == "training_classes_missing"


def test_train_classifier_rejects_wrong_profile_and_missing_vector_for_mapping_rows():
    table = _small_table("BP")
    with pytest.raises(FeatureInputError) as error:
        train_classifier(["S1"], table, profile="B")
    assert error.value.code == "feature_profile_mismatch"
    row = {
        "subject": "S1",
        "label": "curl",
        "features": [0.0] * (len(BP_NAMES) - 1),
    }
    with pytest.raises(FeatureInputError) as error:
        train_classifier(["S1"], [row] * 2, profile="BP")
    assert error.value.code == "feature_length_mismatch"


def test_feature_order_and_missing_column_are_rejected_not_repaired():
    signals = _small_signals()
    rep = {"start_ms": 5000, "end_ms": 5400}
    fv = extract_features(rep, signals, "BP")
    model = make_model("BP", chosen="bench")

    reordered = FeatureVector(
        spec=replace(fv.spec, names=tuple(reversed(fv.names)), units=tuple(reversed(fv.units))),
        values=tuple(reversed(fv.values)),
    )
    with pytest.raises(ModelCompatibilityError) as error:
        model.predict_proba(reordered)
    assert error.value.code == "model_feature_contract_mismatch:names.order"
    assert any(issue.code == "feature_order_mismatch" for issue in error.value.issues)

    missing = FeatureVector(
        spec=replace(fv.spec, names=fv.names[:-1], units=fv.units[:-1]),
        values=fv.values[:-1],
    )
    with pytest.raises(ModelCompatibilityError) as error:
        model.predict_proba(missing)
    assert any(issue.code == "feature_missing" for issue in error.value.issues)
    assert [issue.field for issue in compatibility_issues(model, missing)][0] == "names.missing"


def test_probability_columns_follow_model_class_order_not_canonical_dictionary_order():
    classes = ("shoulder_press", "bench", "curl", "fly", "lateral_raise")
    probabilities = probabilities_for("bench", classes, high=0.8)
    assert len(classes) == 5 and classes != CLASSES
    model = make_model("B", classes=classes, probabilities=probabilities)
    signals = _small_signals()
    fv = extract_features({"start_ms": 5000, "end_ms": 5400}, signals, "B")
    output = model.predict_proba(fv)
    assert list(output) == list(classes)
    assert output["bench"] == pytest.approx(0.8)
    assert output["curl"] == pytest.approx(0.05)
    assert max(output, key=output.get) == "bench"
    # The estimator's classes_ order must equal the model declaration.
    with pytest.raises(ModelCompatibilityError) as error:
        replace(model, classes=CLASSES)
    assert error.value.code == "model_feature_contract_mismatch:classes"


def test_historical_14d_model_rejects_new_welch_v04_whole_session_features():
    signals = _small_signals()
    rep = {"start_ms": 5000, "end_ms": 5400}
    old = extract_features(rep, signals, "LR")
    new_spec = get_feature_spec("EMG_FLEX_WS")
    new_vector = FeatureVector(spec=new_spec, values=old.values)
    model = make_model("LR", chosen="curl")
    assert old.spec.mdf_profile == "history_bin256"
    assert old.spec.feature_scope == "rep"
    assert new_spec.mdf_profile == "welch_v04"
    assert new_spec.feature_scope == "whole_session"
    with pytest.raises(ModelCompatibilityError) as error:
        model.predict_proba(new_vector)
    assert error.value.issues[0].field == "mdf_profile"
    assert error.value.code == "model_feature_contract_mismatch:mdf_profile"
    fields = {issue.field for issue in error.value.issues}
    assert {"mdf_profile", "feature_scope", "feature_version", "algorithm_version"} <= fields
    # Named feature values alone do not carry provenance; a FeatureVector does.
    with pytest.raises(FeatureInputError) as error:
        model.predict_proba(old.as_array())
    assert error.value.code == "feature_vector_required"


def test_historical_manifest_is_valid_a01_and_imu_manifest_is_not_fabricated():
    model = make_model("LR", chosen="curl")
    manifest = a01_model_manifest(model, manifest_id="manifest-unit-lr")
    result = validate_record(manifest, record_type="model_manifest")
    assert result.valid, result.to_dict()
    assert manifest["mdf_profile"] == "history_bin256"
    assert manifest["feature_scope"] == "rep"
    assert manifest["algorithm_version"] == "history_bin256"
    assert manifest["feature_version"] == "1.0.0+history-bin256"
    with pytest.raises(ModelCompatibilityError):
        a01_model_manifest(make_model("BP"))


def test_save_load_roundtrip_and_weight_digest_rejection(tmp_path):
    table = _small_table("B")
    model = train_classifier(["S1"], table, profile="B", n_jobs=1)
    card = save_classifier_model(model, tmp_path / "B")
    assert card["feature_spec"]["names"] == list(B_NAMES)
    assert card["weights_sha256"]
    loaded = load_classifier_model(tmp_path / "B" / "card.json")
    assert loaded.model_id == model.model_id
    assert loaded.spec == model.spec
    assert loaded.classes == CLASSES
    fv = FeatureVector(spec=table.spec, values=tuple(table.values[0]))
    assert loaded.predict_proba(fv) == model.predict_proba(fv)

    # Tampering weight bytes is rejected; no silent refit/fallback.
    weight_path = tmp_path / "B" / "model.joblib"
    with weight_path.open("ab") as handle:
        handle.write(b"tamper")
    with pytest.raises(ModelArtifactError) as error:
        load_classifier_model(tmp_path / "B" / "card.json")
    assert error.value.code == "model_weights_sha256_mismatch"


def test_loaded_historical_card_and_probability_sanity():
    signals = _small_signals()
    rep = {"start_ms": 5000, "end_ms": 5400}
    fv = extract_features(rep, signals, "LR")
    model = make_model("L", chosen="curl", probabilities=(0.2, 0.2, 0.2, 0.2, 0.2))
    probs = model.predict_proba(FeatureVector(spec=get_feature_spec("L"), values=fv.values[:6]))
    assert len(probs) == 5
    assert sum(probs.values()) == pytest.approx(1.0)
    assert list(probs) == list(CLASSES)
    assert all(0.0 <= value <= 1.0 for value in probs.values())
