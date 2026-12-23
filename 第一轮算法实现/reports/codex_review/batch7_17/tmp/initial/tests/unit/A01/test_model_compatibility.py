from __future__ import annotations

import copy

from smartmuscle.core import (
    COMPATIBILITY_FIELDS,
    check_model_compatibility,
    validate_record,
)


def _codes(result):
    return {issue.code for issue in result.issues}


def test_exact_manifest_requirement_passes(base_by_id):
    manifest = base_by_id["manifest-welch-v04"]
    requirement = {
        "model_id": "fallback_emg_14d",
        "model_version": "1.0.0",
        "feature_id": "emg_stats_14d",
        "feature_version": "1.0.0",
        "feature_scope": "whole_session",
        "mdf_profile": "welch_v04",
        "branch": "raw",
        "algorithm_version": "welch_v04",
        "sampling_rate_hz": 500.0,
        "window_type": "hann_periodic",
        "window_samples": 256,
        "overlap_samples": 128,
        "band_hz": [20, 210],
    }
    assert set(requirement) <= set(COMPATIBILITY_FIELDS)
    result = check_model_compatibility(manifest, requirement)
    assert result.compatible and not result.issues
    assert check_model_compatibility(manifest).compatible


def test_scope_version_profile_and_parameter_mismatches_reject_path(base_by_id):
    manifest = base_by_id["manifest-welch-v04"]
    for field, wrong in [
        ("feature_scope", "phase"),
        ("feature_version", "1.0.1"),
        ("mdf_profile", "history_bin256"),
        ("branch", "filtered"),
        ("window_samples", 512),
    ]:
        result = check_model_compatibility(manifest, {field: wrong})
        assert not result.compatible, field
        assert "MODEL_FIELD_MISMATCH" in _codes(result), (field, result.to_dict())
        assert any(issue.path == f"$.{field}" for issue in result.issues)

    bad_samples = copy.deepcopy(manifest)
    bad_samples["window_samples"] = 512
    result = validate_record(bad_samples)
    assert not result.valid
    assert "PROFILE_PARAMETER_MISMATCH" in {error.code for error in result.errors}

    history_like = copy.deepcopy(manifest)
    history_like["mdf_profile"] = "history_bin256"
    result = validate_record(history_like)
    assert not result.valid
    assert "PROFILE_PARAMETER_MISMATCH" in {error.code for error in result.errors}


def test_missing_required_manifest_field_is_rejected(base_by_id):
    manifest = copy.deepcopy(base_by_id["manifest-welch-v04"])
    manifest.pop("feature_version")
    result = check_model_compatibility(manifest, {"feature_version": "1.0.0"})
    assert not result.compatible
    assert any(issue.code == "SCHEMA_REQUIRED" for issue in result.issues)

    # A mistakenly-required field that the manifest does not declare cannot
    # silently pass by comparing None.
    result2 = check_model_compatibility(
        base_by_id["manifest-welch-v04"],
        {"feature_scope": "whole_session", "nonexistent_field": "x"},
    )
    assert not result2.compatible
    assert "MODEL_FIELD_MISSING" in _codes(result2)


def test_three_mdf_profiles_require_their_own_parameters_and_are_not_interchangeable(
    base_by_id,
):
    welch = base_by_id["manifest-welch-v04"]
    assert validate_record(welch).valid

    history = copy.deepcopy(welch)
    history["mdf_profile"] = "history_bin256"
    history["window_type"] = "hann"
    history["algorithm_version"] = "history_bin256"
    history["feature_scope"] = "rep"
    history_validation = validate_record(history)
    assert history_validation.valid, [e.to_dict() for e in history_validation.errors]
    assert not check_model_compatibility(history, {"mdf_profile": "welch_v04"}).compatible

    app = copy.deepcopy(welch)
    app["mdf_profile"] = "app_legacy"
    app["algorithm_version"] = "app_legacy"
    app["window_type"] = "hann_periodic"
    app["window_samples"] = 256
    app["overlap_samples"] = 128
    app["band_hz"] = [20, 225]
    app["feature_scope"] = "rep"
    app_validation = validate_record(app)
    assert app_validation.valid, [e.to_dict() for e in app_validation.errors]
    assert not check_model_compatibility(app, {"mdf_profile": "history_bin256"}).compatible

    wrong_band = copy.deepcopy(app)
    wrong_band["band_hz"] = [20, 210]
    assert "PROFILE_PARAMETER_MISMATCH" in {
        e.code for e in validate_record(wrong_band).errors
    }

