"""A12 contract surface, config and config/JSON consistency."""

from __future__ import annotations

import inspect
import json
from dataclasses import fields
from pathlib import Path

import pytest

import smartmuscle.alignment as alignment
from smartmuscle.alignment import (
    AlignmentConfig,
    CONFIG_VERSION,
    CONTRACT_VERSION,
    MODULE_VERSION,
    config_from_mapping,
    config_to_dict,
    estimate_onsets,
    fit_progress,
    load_config,
    parameters_frozen,
    project_features,
    unfrozen_parameters,
)
from smartmuscle.alignment.config import PARAMETER_REGISTRY
from smartmuscle.alignment.errors import AlignmentConfigError

E = Path(__file__).resolve().parents[3]
CONFIG_PATH = E / "configs" / "A12" / "alignment.v1.json"


def test_frozen_entry_names_and_arities():
    assert list(inspect.signature(estimate_onsets).parameters)[:3] == [
        "native",
        "quality",
        "delays",
    ]
    assert list(inspect.signature(fit_progress).parameters)[:1] == ["valid_reps"]
    assert list(inspect.signature(project_features).parameters)[:2] == ["mapping", "features"]
    assert issubclass(AlignmentConfigError, ValueError)


def test_version_constants_and_contract_version():
    assert alignment.__version__ == MODULE_VERSION == "A12-B5-R1"
    assert alignment.__contract_version__ == CONTRACT_VERSION == "1.0.0"
    assert CONFIG_VERSION == "A12-CFG-B5-R1"


def test_config_json_matches_in_code_values_and_registry():
    data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    assert data["values"] == config_to_dict()["values"]
    assert data["parameters"] == config_to_dict()["parameters"]
    assert data["config_version"] == CONFIG_VERSION
    assert data["values"] == {
        f.name: getattr(AlignmentConfig(), f.name) for f in fields(AlignmentConfig)
    }


def test_registry_covers_every_field_with_unit_source_status():
    field_names = {f.name for f in fields(AlignmentConfig)}
    assert field_names == set(PARAMETER_REGISTRY)
    for name, entry in PARAMETER_REGISTRY.items():
        assert entry["unit"], name
        assert entry["source"], name
        assert entry["validation_status"] in (
            "unfrozen_proposal",
            "design_defined",
            "frozen",
        ), name


def test_unfrozen_parameters_are_diagnosed_and_template_count_only_design_defined():
    cfg = load_config()
    assert parameters_frozen(cfg) is False
    names = unfrozen_parameters(cfg)
    assert "emg_envelope_window_ms" in names
    assert "garch_alpha" in names
    assert "template_rep_count" not in names
    assert PARAMETER_REGISTRY["template_rep_count"]["validation_status"] == "design_defined"


def test_config_validation_rejects_non_stationary_garch_and_bad_template_count():
    base = config_to_dict()["values"]
    with pytest.raises(AlignmentConfigError) as exc:
        config_from_mapping({**base, "garch_beta": 0.99, "garch_alpha": 0.02})
    assert exc.value.code == "garch_not_stationary"
    with pytest.raises(AlignmentConfigError):
        config_from_mapping({**base, "emg_threshold_uv": -1.0})
    with pytest.raises(AlignmentConfigError):
        config_from_mapping({**base, "template_rep_count": 2})
    with pytest.raises(AlignmentConfigError):
        config_from_mapping({**base, "not_a_field": 1})


def test_load_config_accepts_flat_values_and_unknown_path_falls_back(tmp_path):
    flat = load_config()
    assert flat.emg_threshold_uv == 20.0
    from_custom = config_from_mapping({"emg_threshold_uv": 7.5})
    assert from_custom.emg_threshold_uv == 7.5
    assert from_custom.imu_threshold_rad_s == flat.imu_threshold_rad_s
    missing = load_config(tmp_path / "missing.json")
    assert missing == flat


def test_estimate_and_fit_results_carry_unfrozen_parameter_diagnostics():
    from a12_helpers import onset_scenario, same_shape_three

    scenario = onset_scenario()
    result = estimate_onsets(
        scenario["native"], scenario["quality"], scenario["delays"], config=scenario["config"]
    )
    assert result.parameters_frozen is False
    assert "emg_envelope_window_ms" in result.unfrozen_parameters
    assert result.diagnostics["unfrozen_parameters"] == list(result.unfrozen_parameters)

    mapping = fit_progress(same_shape_three())
    assert mapping.parameters_frozen is False
    assert "emg_threshold_uv" in mapping.unfrozen_parameters
    assert mapping.diagnostics["unfrozen_parameters"] == list(mapping.unfrozen_parameters)


def test_three_public_entries_are_pure_functions_no_module_state():
    # Calling twice with the same inputs gives equal JSON payloads (no state).
    from a12_helpers import onset_scenario, same_shape_three

    scenario = onset_scenario()
    first = estimate_onsets(
        scenario["native"], scenario["quality"], scenario["delays"], config=scenario["config"]
    )
    second = estimate_onsets(
        scenario["native"], scenario["quality"], scenario["delays"], config=scenario["config"]
    )
    assert first.to_dict() == second.to_dict()
    m1 = fit_progress(same_shape_three())
    m2 = fit_progress(same_shape_three())
    assert m1.to_dict() == m2.to_dict()
    assert m1.mapping_digest == m2.mapping_digest


def test_module_exports_declared_names():
    expected = {
        "estimate_onsets",
        "fit_progress",
        "project_features",
        "OnsetLedger",
        "ChannelOnset",
        "TimeDifference",
        "ProgressMapping",
        "ProjectionResult",
    }
    assert expected.issubset(set(alignment.__all__))
    for name in expected:
        assert hasattr(alignment, name)
