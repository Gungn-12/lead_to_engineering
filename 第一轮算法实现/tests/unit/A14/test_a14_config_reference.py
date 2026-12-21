"""A14 config sync and read-only A16 snapshot adapter."""

from __future__ import annotations

import copy
import json
from dataclasses import fields
from pathlib import Path

import pytest

from a14_helpers import tempo_snapshot
from smartmuscle.performance import (
    CONFIG_VERSION,
    PerformanceConfig,
    config_from_mapping,
    config_to_dict,
    load_config,
    read_reference,
)
from smartmuscle.performance.reference import gate_reference_metric

E = Path(__file__).resolve().parents[3]
A16 = E / "experiments" / "A16" / "round1"
CONFIG_PATH = E / "configs" / "A14" / "performance.v1.json"


def test_config_file_values_match_dataclass_defaults():
    raw = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    assert raw["module"] == "A14"
    assert raw["config_version"] == CONFIG_VERSION
    assert raw["algorithm_version"] == "A14-B6-R1"
    assert raw["contract_version"] == "1.0.0"
    cfg = PerformanceConfig()
    assert set(raw["values"]) == {field.name for field in fields(PerformanceConfig)}
    for name, value in raw["values"].items():
        assert getattr(cfg, name) == pytest.approx(float(value))
    registry = raw["parameter_registry"]
    assert set(registry) == set(raw["values"])
    for name, item in registry.items():
        assert "unit" in item and "source" in item and "validation_status" in item
        if name != "gravity_m_s2":
            assert item["validation_status"] == "example_not_frozen"
    assert raw["values"]["gravity_m_s2"] == 9.80665
    assert raw["values"]["velocity_epsilon_mps"] == 0.02
    assert raw["values"]["fatigue_candidate_min_velocity_loss_pct"] == 5.0


def test_load_config_and_config_to_dict_agree_with_defaults():
    cfg = load_config()
    assert cfg == PerformanceConfig()
    dumped = config_to_dict(cfg)
    assert dumped["config_version"] == CONFIG_VERSION
    assert dumped["values"] == config_to_dict(PerformanceConfig())["values"]


def test_config_from_mapping_accepts_overrides_and_rejects_bad_values():
    cfg = config_from_mapping({"values": {"velocity_epsilon_mps": 0.05}})
    assert cfg.velocity_epsilon_mps == pytest.approx(0.05)

    with pytest.raises(ValueError):
        config_from_mapping({"values": {"unknown_field": 1.0}})
    with pytest.raises(ValueError):
        config_from_mapping({"values": {"velocity_epsilon_mps": -1.0}})
    with pytest.raises(ValueError):
        config_from_mapping({"values": {"high_moment_fraction": 1.5}})
    with pytest.raises(ValueError):
        config_from_mapping({"values": {"deceleration_smoothing_samples": 0}})
    with pytest.raises(ValueError):
        load_config(E / "configs" / "A14" / "missing.json")


def test_read_reference_accepts_reference_snapshot_object_and_both_mappings():
    snap = tempo_snapshot()
    view = read_reference(snap)
    assert view.present is True
    assert view.snapshot_id == snap.snapshot_id
    assert view.revision == snap.revision == 1
    assert view.as_of_ms == snap.as_of_ms == 10000.0
    assert view.comparable is True
    assert view.condition_profile == "tempo"
    assert view.values["concentric_mean_velocity_mps"] == pytest.approx(0.5)
    assert view.measurement_definitions["concentric_mean_velocity_mps"] == "encoder_mean_velocity.v1"
    assert view.contributing_event_versions["concentric_mean_velocity_mps"] == (
        "rep-1@1",
        "rep-2@1",
        "rep-3@1",
    )

    for mapping in (snap.to_a00_context(), snap.to_dict()):
        view2 = read_reference(mapping)
        assert view2.snapshot_id == snap.snapshot_id
        assert view2.revision == snap.revision
        assert view2.comparable is True
        assert view2.values["concentric_mean_velocity_mps"] == pytest.approx(0.5)


def test_read_reference_accepts_a01_reference_snapshot_record_entries_only():
    snapshot = json.loads((A16 / "reference_available.snapshot.json").read_text(encoding="utf-8"))
    record = snapshot["record"]
    view = read_reference(record)
    assert view.present is True
    assert view.snapshot_id == snapshot["snapshot_id"]
    assert view.revision == snapshot["revision"]
    assert view.comparable is None  # the contract record carries no comparability block
    assert view.values["concentric_mean_velocity_mps"] == pytest.approx(0.5)
    assert view.statuses["concentric_mean_velocity_mps"] == "available"
    gate = gate_reference_metric(view, "concentric_mean_velocity_mps", expected_unit="m/s")
    assert gate["available"] is False
    assert gate["reason"] == "comparability_unknown"


def test_read_reference_none_is_explicit_and_not_a_zero_reference():
    view = read_reference(None)
    assert view.present is False
    gate = gate_reference_metric(view, "concentric_mean_velocity_mps")
    assert gate == {
        "available": False,
        "value": None,
        "status": "unavailable",
        "reason": "reference_missing",
    }


def test_gate_reference_metric_covers_pending_unavailable_and_gate_order():
    insufficient = json.loads(
        (A16 / "reference_insufficient.snapshot.json").read_text(encoding="utf-8")
    )
    view = read_reference(insufficient)
    gate = gate_reference_metric(view, "concentric_mean_velocity_mps", expected_unit="m/s")
    assert gate["status"] == "pending"
    assert gate["reason"] == "insufficient_valid_repetitions"
    assert gate["value"] is None

    gate_rom = gate_reference_metric(view, "elbow_rom_deg", expected_unit="deg")
    assert gate_rom["status"] == "unavailable"
    assert gate_rom["reason"] == "no_observations_visible"


def test_read_reference_does_not_mutate_the_snapshot_dataclass_or_mapping():
    snap = tempo_snapshot()
    before_dict = snap.to_dict()
    view = read_reference(snap)
    _ = gate_reference_metric(view, "concentric_mean_velocity_mps", expected_unit="m/s")
    assert snap.to_dict() == before_dict
    assert snap.revision == 1
    assert snap.values["concentric_mean_velocity_mps"] == 0.5

    mapping = snap.to_a00_context()
    before = copy.deepcopy(mapping)
    read_reference(mapping)
    assert mapping == before


def test_reference_revisions_are_read_as_given_and_old_snapshot_unchanged():
    before = json.loads(
        (A16 / "revision_invalidation.before.snapshot.json").read_text(encoding="utf-8")
    )
    after = json.loads(
        (A16 / "revision_invalidation.after.snapshot.json").read_text(encoding="utf-8")
    )
    view_before = read_reference(before)
    view_after = read_reference(after)
    assert view_before.snapshot_id == view_after.snapshot_id
    assert view_before.revision == 1
    assert view_after.revision == 2
    assert view_after.as_of_ms >= view_before.as_of_ms
    assert before["values"] != after["values"] or before["contributing_event_versions"] != after[
        "contributing_event_versions"
    ]
