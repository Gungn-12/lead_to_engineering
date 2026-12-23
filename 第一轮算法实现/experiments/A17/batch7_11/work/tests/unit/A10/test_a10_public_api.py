"""Public A10 entry names, frozen labels and a deterministic small call example."""

from __future__ import annotations

import inspect

import smartmuscle.classification as classification


def test_module_version_contract_and_label_dictionary():
    assert classification.__version__ == "A10-B5-R1"
    assert classification.__contract_version__ == "1.0.0"
    assert classification.CLASSES == ("bench", "curl", "fly", "lateral_raise", "shoulder_press")
    assert classification.CLASS_INDEX == {label: index for index, label in enumerate(classification.CLASSES)}
    assert len(classification.CLASSES) == 5
    for name in (
        "train_classifier",
        "extract_features",
        "classify_rep",
        "classify_for_a11",
        "classify_historical_given",
        "apply_a06_review",
        "default_a07_feature_provider",
        "load_classifier_model",
    ):
        assert callable(getattr(classification, name))
        assert name in classification.__all__


def test_public_entry_signature_parameters():
    assert list(inspect.signature(classification.train_classifier).parameters) == [
        "fold", "features", "profile", "n_jobs"
    ]
    assert list(inspect.signature(classification.extract_features).parameters) == ["rep", "signals", "profile"]
    assert list(inspect.signature(classification.classify_rep).parameters) == [
        "rep", "signals", "availability", "models", "review", "a07_feature_provider"
    ]
    assert list(inspect.signature(classification.classify_for_a11).parameters) == [
        "rep", "signals", "availability", "models", "review", "a07_feature_provider"
    ]
    for fn in (classification.train_classifier, classification.classify_rep, classification.classify_for_a11):
        parameters = inspect.signature(fn).parameters
        # Optional injection points are keyword-only.
        for name in ("profile", "n_jobs", "review", "a07_feature_provider"):
            if name in parameters:
                assert parameters[name].kind is inspect.Parameter.KEYWORD_ONLY
    assert inspect.signature(classification.train_classifier).parameters["profile"].default == "BP"
    assert inspect.signature(classification.train_classifier).parameters["n_jobs"].default is None
    assert inspect.signature(classification.classify_rep).parameters["review"].default is None
    assert inspect.signature(classification.classify_rep).parameters["a07_feature_provider"].default is None


def test_minimal_no_label_classification_example_shape(signals):
    from a10_helpers import make_model

    rep = {"start_ms": 5000.0, "end_ms": 5400.0}
    # Synthetic in-memory model; this is an interface example, not historical evidence.
    model = make_model("BP", chosen="bench")
    result = classification.classify_rep(
        rep,
        signals,
        {"mag_valid": True},
        {"BP": model},
    )
    assert result.status == "available"
    assert result.predicted_class == "bench"
    assert result.probabilities["bench"] == 0.8
    assert result.confidence == 0.8
    assert result.path == "imu9_bp"
    assert result.conflict_flags == ()
    assert result.rejected is False
    assert result.conflict is False
    assert result.category == "bench"
    assert result.to_dict()["predicted_class"] == "bench"

    summary = result.for_a11()
    assert summary["predicted_class"] == "bench"
    assert summary["path"] == "imu9_bp"
    assert summary["conflict_flags"] == []

    unavailable = classification.classify_rep(
        rep,
        signals,
        {"mu_available": False, "imu_available": False},
        {},
    )
    assert unavailable.status == "unavailable" and unavailable.predicted_class is None
    assert unavailable.rejected is True and unavailable.category is None
    assert unavailable.to_dict()["rejected"] is True


def test_saved_minimal_example_output_matches_a11_contract_and_is_labeled_in_sample():
    import hashlib
    import json
    from pathlib import Path

    root = Path(__file__).resolve().parents[3]
    output = json.loads((root / "experiments/A10/minimal_example_output.json").read_text(encoding="utf-8"))
    assert output["assertions_passed"] is True
    assert output["evidence_level"] == "interface_demo_in_sample_full_fit_not_performance_evidence"
    assert output["a11_payload"]["predicted_class"] == "curl"
    assert output["a11_payload"]["status"] == "available"
    assert output["a11_payload"]["path"] == "imu9_bp"
    assert output["a11_payload"]["feature_version"] == "1.0.0+imu-bp"
    assert output["a11_payload"]["class_order"] == list(classification.CLASSES)
    assert output["input"]["feature_dimension"] == 43
    source = root.parent / output["input"]["imu_source"]
    assert hashlib.sha256(source.read_bytes()).hexdigest() == output["input"]["imu_source_sha256"]
    assert output["reserved_no_imu_path"]["status"] == "unavailable"
    assert output["reserved_no_imu_path"]["predicted_class"] is None
    assert output["reserved_no_imu_path"]["reason"] == "deployment_backup_model_unavailable"
