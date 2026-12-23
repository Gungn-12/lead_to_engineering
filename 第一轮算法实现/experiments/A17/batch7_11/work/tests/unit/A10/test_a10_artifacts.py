"""Artifact integrity, fold isolation and explicit absence of deployment backup weights."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from smartmuscle.classification import (
    CLASSES,
    ModelCompatibilityError,
    get_feature_spec,
    load_classifier_model,
)
from smartmuscle.core import validate_record

E = Path(__file__).resolve().parents[3]


def _load(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def test_auto_and_given_manifests_have_expected_counts_and_no_deployment_backup():
    auto = _load(E / "models/A10/auto_segment/1.0.0/manifest.json")
    given = _load(E / "models/A10/given_segment/1.0.0/manifest.json")
    assert auto["model_count"] == 63 and auto["loso_model_count"] == 60 and auto["full_model_count"] == 3
    assert given["model_count"] == 42 and given["loso_model_count"] == 40 and given["full_model_count"] == 2
    assert {entry["mode"] for entry in auto["entries"]} == {"B", "BP", "SP"}
    assert {entry["mode"] for entry in given["entries"]} == {"L", "LR"}
    assert "EMG_FLEX_WS" not in {entry["mode"] for entry in given["entries"]}
    assert given["deployment_backup"]["available"] is False
    assert "batch 5 A07" in given["deployment_backup"]["reason"]
    assert not list((E / "models/A10" / "given_segment").glob("**/EMG_FLEX_WS*"))
    # Given-segment historical models are marked non-deployable in every card entry.
    assert given["deployable"] is False
    assert "never_deploy" in given["applicable_path"]
    assert auto["training"]["n_plan_examples"] == 3173
    assert auto["random_forest"]["random_state"] == 20261130
    assert auto["random_forest"]["n_estimators"] == 100
    assert auto["random_forest"]["max_features"] == "sqrt"
    assert auto["random_forest"]["min_samples_leaf"] == 2
    assert auto["random_forest"]["class_weight"] == "balanced_subsample"


def test_every_model_card_weights_digest_and_feature_contract_is_exact():
    manifests = [
        _load(E / "models/A10/auto_segment/1.0.0/manifest.json"),
        _load(E / "models/A10/given_segment/1.0.0/manifest.json"),
    ]
    entries = [entry for manifest in manifests for entry in manifest["entries"]]
    assert len(entries) == 105
    assert len({entry["weights"] for entry in entries}) == 105
    for entry in entries:
        card_path = E / entry["card"]
        weights_path = E / entry["weights"]
        assert card_path.is_file() and weights_path.is_file()
        card = _load(card_path)
        assert card["schema_version"] == "a10.model_card.v1"
        assert card["mode"] == entry["mode"]
        assert card["model_id"] == entry["model_id"]
        assert card["model_version"] == entry["model_version"]
        assert card["classes"] == list(CLASSES)
        assert card["feature_spec"] == get_feature_spec(entry["mode"]).card_dict()
        assert card["feature_spec"]["feature_version"] == entry["feature_version"]
        assert hashlib.sha256(weights_path.read_bytes()).hexdigest() == card["weights_sha256"] == entry["weights_sha256"]
        training = card["training"]
        assert training["fold_id"] == entry["fold_id"]
        assert training["feature_profile"] == entry["mode"]
        if entry["role"] == "loso":
            held_out = entry["held_out_subject"]
            assert training["test_subject_ids"] == [held_out]
            assert held_out not in training["train_subject_ids"]
            assert len(training["train_subject_ids"]) == 19
        else:
            assert entry["fold_id"] == "full"
            assert len(training["train_subject_ids"]) == 20
            assert training["test_subject_ids"] is None


def test_given_segment_cards_have_valid_a01_manifests_and_imu_cards_do_not_invent_a_profile():
    given_manifest = _load(E / "models/A10/given_segment/1.0.0/manifest.json")
    auto_manifest = _load(E / "models/A10/auto_segment/1.0.0/manifest.json")
    for entry in given_manifest["entries"]:
        card = _load(E / entry["card"])
        a01 = card["a01_model_manifest"]
        result = validate_record(a01, record_type="model_manifest")
        assert result.valid, result.to_dict()
        assert a01["mdf_profile"] == "history_bin256"
        assert a01["feature_scope"] == "rep"
        assert a01["algorithm_version"] == "history_bin256"
        assert a01["feature_version"] == "1.0.0+history-bin256"
        assert a01["runtime"] == "python_reference"
        assert a01["model_kind"] == "repetition_classifier"
        assert a01["weights_sha256"] == entry["weights_sha256"]
    for entry in auto_manifest["entries"]:
        card = _load(E / entry["card"])
        assert "a01_model_manifest" not in card
        assert card["feature_spec"]["mdf_profile"] is None
        assert card["feature_spec"]["feature_scope"] == "rep"
    # A history model's manifest is source-model metadata, not a deployment approval.
    notes = _load(E / given_manifest["entries"][0]["card"])["a01_model_manifest"]["notes"]
    assert "not a deployment" in notes.lower() or "historical" in notes.lower()


def test_real_full_auto_and_historical_cards_load_and_predict_through_strict_feature_vector():
    from smartmuscle.classification import extract_features
    from a10_helpers import synthetic_signals

    auto_card = E / "models/A10/auto_segment/1.0.0/full/BP/card.json"
    auto = load_classifier_model(auto_card)
    signals = synthetic_signals()
    fv = extract_features({"start_ms": 5000, "end_ms": 5400}, signals, "BP")
    probs = auto.predict_proba(fv)
    assert list(probs) == list(auto.classes) == list(CLASSES)
    assert sum(probs.values()) == pytest.approx(1.0)
    assert len(auto.estimator.estimators_) == 100

    lr = load_classifier_model(E / "models/A10/given_segment/1.0.0/full/LR/card.json")
    fv_lr = extract_features({"start_ms": 5000, "end_ms": 5400}, signals, "LR")
    probs_lr = lr.predict_proba(fv_lr)
    assert sum(probs_lr.values()) == pytest.approx(1.0)
    with pytest.raises(ModelCompatibilityError) as error:
        lr.predict_proba(fv)
    assert "model_feature_contract_mismatch" in str(error.value)


def test_root_manifest_config_refs_and_feature_order_are_consistent():
    root = _load(E / "models/A10/manifest.json")
    config_path = E / root["config"]["path"]
    assert root["config"]["config_version"] == "A10-CFG-B4-R1"
    assert hashlib.sha256(config_path.read_bytes()).hexdigest() == root["config"]["sha256"]
    config = _load(config_path)
    assert config["module_version"] == "A10-B4-R1"
    assert config["contract_version"] == "1.0.0"
    assert config["class_order"] == list(CLASSES)
    assert root["model_count"] == 105
    assert root["deployment_backup"]["available"] is False
    assert root["families"]["given_segment_historical"]["deployable"] is False
    assert set(root["families"]["auto_segment_imu"]["modes"]) == {"B", "BP", "SP"}
    assert set(root["families"]["given_segment_historical"]["modes"]) == {"L", "LR"}
    orders = _load(E / "experiments/A10/feature_orders.json")
    from smartmuscle.classification import FEATURE_SPECS
    for profile, spec in FEATURE_SPECS.items():
        expected = spec.card_dict()
        assert orders["profiles"][profile] == expected
        assert config["feature_specs"][profile] == expected
    assert config["mdf_profiles"]["interchangeable"] is False
    assert config["future_a07_whole_session"]["current_weights"] is False
    assert config["parameter_registry"]["relative_denominator_eps"]["value"] == 1e-8
    assert config["parameter_registry"]["random_forest_random_state"]["value"] == 20261130
    # Manifest and config digests referenced by family manifests are live.
    for family in ("auto_segment_imu", "given_segment_historical"):
        family_path = E / root["families"][family]["manifest"]
        assert hashlib.sha256(family_path.read_bytes()).hexdigest() == root["families"][family]["sha256"]
        family_manifest = _load(family_path)
        assert family_manifest["config"]["sha256"] == root["config"]["sha256"]
