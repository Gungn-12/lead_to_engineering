"""A16 config, condition keys and comparability primitives."""

from __future__ import annotations

import json

import pytest

from a16_helpers import DEFAULT_CONDITIONS, make_conditions
from smartmuscle.coaching import (
    ALGORITHM_VERSION,
    CONFIG_VERSION,
    CoachingConfig,
    build_context_key,
    condition_key_document,
    config_from_mapping,
    config_to_dict,
    load_config,
)
from smartmuscle.coaching.conditions import (
    build_checks_from_rows,
    compare_conditions,
    normalize_condition_value,
)
from smartmuscle.coaching.config import CONFIG_VERSION as CONFIG_VERSION_CONST


def test_versioned_config_file_matches_dataclass_defaults() -> None:
    cfg = load_config()
    assert CONFIG_VERSION == CONFIG_VERSION_CONST == "A16-CFG-B7FIX-R5"
    assert ALGORITHM_VERSION == "A16-B7FIX-R5"
    assert cfg.reference_aggregate == "median"
    assert cfg.reference_take_first_n == 3
    assert cfg == CoachingConfig()


def test_config_json_roundtrip_and_parameter_registry() -> None:
    raw = json.loads(
        open("configs/A16/coaching.v1.json", encoding="utf-8").read()
    )
    assert raw["module"] == "A16"
    assert raw["contract_version"] == "1.0.0"
    assert raw["status"] == "first_round_project_proposal_not_frozen"
    cfg = config_from_mapping(raw)
    assert cfg == load_config()
    for name in (
        "reference_min_quality",
        "feedback_min_evidence_quality",
        "feedback_cooldown_ms",
        "fast_lowering_ratio_max",
        "review_rom_shrink_tolerance_deg",
    ):
        registry = raw["parameter_registry"][name]
        assert registry["unit"]
        assert registry["source"]
        assert registry["validation_status"] == "example_not_frozen"
    rendered = config_to_dict(cfg)
    assert rendered["condition_profiles"]["standard"] == list(make_conditions().keys()) or len(
        rendered["condition_profiles"]["standard"]
    ) == 7


def test_seven_cross_day_condition_keys_are_exact_and_ordered() -> None:
    cfg = load_config()
    keys = cfg.required_condition_keys("standard")
    assert keys == (
        "action_variant",
        "load_kg",
        "camera_position",
        "side",
        "wear_orientation",
        "strap_tightness",
        "calibration_version",
    )
    assert len(keys) == 7
    assert tuple(DEFAULT_CONDITIONS) == keys
    assert set(keys).issubset(set(cfg.required_condition_keys("tempo")))
    assert cfg.required_condition_keys("tempo") == keys + (
        "target_tempo",
        "rom_band",
        "measurement_method",
    )
    assert "platform_calibration" in cfg.required_condition_keys("support")
    assert "static_stand" not in cfg.required_condition_keys("support")


def test_unknown_condition_profile_and_unknown_config_fields_are_rejected() -> None:
    cfg = load_config()
    with pytest.raises(ValueError):
        cfg.required_condition_keys("no_such_profile")
    raw = json.loads(open("configs/A16/coaching.v1.json", encoding="utf-8").read())
    raw["values"]["not_a_field"] = 1
    with pytest.raises(ValueError):
        config_from_mapping(raw)
    raw = json.loads(open("configs/A16/coaching.v1.json", encoding="utf-8").read())
    raw["condition_profiles"]["mystery"] = ["x"]
    with pytest.raises(ValueError):
        config_from_mapping(raw)


def test_candidate_catalogue_is_priority_ordered_and_text_is_fixed() -> None:
    cfg = load_config()
    ordered = cfg.candidates_in_priority_order()
    assert [item.code for item in ordered] == [
        "rom_short",
        "compensation_obvious",
        "lowering_fast",
        "bilateral_onset_lag",
        "emg_local_clue",
    ]
    assert [item.priority for item in ordered] == [10, 20, 30, 35, 40]
    assert ordered[0].algorithm_refs == ("16",)
    assert ordered[1].algorithm_refs == ("17",)
    assert ordered[2].algorithm_refs == ("11", "13", "18")
    assert ordered[3].algorithm_refs == ("18",)
    assert ordered[4].algorithm_refs == ("01", "06", "08", "15")
    for item in ordered:
        assert item.feedback_key.startswith("a16.")
        assert item.message.endswith("。")
        # every message is a fixed catalogue string, never model-generated
        assert item.message == cfg.candidate(item.code).message


def test_context_key_is_deterministic_and_preserves_missing_keys() -> None:
    cfg = load_config()
    keys = cfg.required_condition_keys("standard")
    first = build_context_key(make_conditions(), keys)
    second = build_context_key(make_conditions(load_kg=8), keys)
    assert first == second  # 8 and 8.0 normalise to the same canonical key
    assert "load_kg=8" in first
    changed = build_context_key(make_conditions(load_kg=9.5), keys)
    assert changed != first
    missing = build_context_key({"side": "right"}, keys)
    assert "action_variant=<missing>" in missing
    assert "calibration_version=<missing>" in missing
    assert build_context_key(None, keys) == "|".join(f"{key}=<missing>" for key in keys)


def test_condition_value_normalisation_handles_nested_and_numeric_values() -> None:
    assert normalize_condition_value(8.0) == normalize_condition_value(8)
    assert normalize_condition_value({"b": [1, 2.0]}) == {"b": [1, 2]}
    with pytest.raises(ValueError):
        normalize_condition_value(float("nan"))


def test_compare_conditions_reports_each_key_match_mismatch_and_missing() -> None:
    keys = load_config().required_condition_keys("standard")
    current = make_conditions()
    equal = compare_conditions(current, make_conditions(), keys)
    assert equal["comparable"] is True and equal["status"] == "comparable"
    assert len(equal["checks"]) == 7
    assert all(item["match"] for item in equal["checks"])

    mismatch = compare_conditions(current, make_conditions(load_kg=12.0), keys)
    assert mismatch["comparable"] is False
    assert mismatch["status"] == "condition_mismatch"
    assert mismatch["mismatched_keys"] == ["load_kg"]

    missing_reference = make_conditions()
    missing_reference.pop("strap_tightness")
    missing = compare_conditions(current, missing_reference, keys)
    assert missing["status"] == "condition_missing"
    assert missing["missing_keys"] == ["strap_tightness"]

    missing_current = make_conditions(calibration_version=None)
    cur_missing = compare_conditions(missing_current, make_conditions(), keys)
    assert cur_missing["status"] == "condition_missing"
    assert "calibration_version" in cur_missing["missing_keys"]


def test_build_checks_from_rows_reports_mixed_reference_values_as_missing() -> None:
    keys = load_config().required_condition_keys("standard")
    rows = [make_conditions(), make_conditions(load_kg=12.0)]
    checks = build_checks_from_rows(make_conditions(), rows, keys)
    assert checks["status"] == "condition_missing"
    assert "load_kg" in checks["missing_keys"]


def test_condition_key_document_is_json_serialisable_and_lists_all_profiles() -> None:
    doc = condition_key_document(load_config())
    assert doc["version"] == "A16-COND-1.0.0"
    assert set(doc["profile_keys"]) == {"standard", "tempo", "support"}
    assert "load_kg" in doc["key_docs"]
    assert "missing" in doc["rule"]
    json.dumps(doc, ensure_ascii=False)
    example = build_context_key(doc["example_conditions"], doc["profile_keys"]["standard"])
    assert "action_variant=" in example and "calibration_version=" in example
