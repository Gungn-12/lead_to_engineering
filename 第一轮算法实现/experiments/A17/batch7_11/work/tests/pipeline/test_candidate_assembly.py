"""A00 batch-7 retry-1 preparation: candidate assembly declaration only.

These tests do not invoke business handlers or run a full no-scale chain.  The
candidate map is a callable, fail-closed diagnostic surface for the later
formal integration gate.
"""

from __future__ import annotations

import copy
import importlib
import json
from pathlib import Path
from typing import Any

import pytest

from smartmuscle.pipeline import (
    CANDIDATE_ASSEMBLY_SCHEMA_VERSION,
    DEFAULT_CANDIDATE_ASSEMBLY_CONFIG,
    CandidateAssemblyError,
    build_candidate_assembly,
    build_pipeline,
    load_candidate_assembly_config,
)

ROOT = Path(__file__).resolve().parents[2]


def _raw() -> dict[str, Any]:
    return json.loads(DEFAULT_CANDIDATE_ASSEMBLY_CONFIG.read_text(encoding="utf-8"))


def _resolve_dotted(dotted: str) -> Any:
    """Resolve a Python dotted symbol, including a module path with classes.

    Try package attrs before importing a same-named submodule: for example
    ``smartmuscle.calibration.calibrate`` must resolve to the exported
    function, not to the implementation module of the same name.
    """

    parts = dotted.split(".")
    for length in range(len(parts) - 1, 0, -1):
        try:
            value: Any = importlib.import_module(".".join(parts[:length]))
        except ModuleNotFoundError:
            continue
        try:
            for part in parts[length:]:
                value = getattr(value, part)
        except AttributeError:
            continue
        return value
    raise AssertionError(f"cannot resolve {dotted}")


def test_candidate_config_is_preparation_only_and_roundtrips() -> None:
    raw = _raw()
    cfg = load_candidate_assembly_config()

    assert cfg.schema_version == CANDIDATE_ASSEMBLY_SCHEMA_VERSION
    assert cfg.candidate_only is True
    assert cfg.final_freeze is False
    assert cfg.production_takeover is False
    assert cfg.a19_included is False
    assert cfg.status == "prepared_not_integrated"
    assert cfg.pending_repair_confirmation == ("A09", "A11", "A16", "A17")
    assert cfg.contract_version == "1.0.0"
    assert len(cfg.nodes) == 16
    assert len(cfg.handoffs) == 25
    assert len(cfg.degradation_paths) == 8
    assert cfg.as_dict() == raw


def test_candidate_entry_is_callable_read_only_and_never_ready() -> None:
    candidate = build_candidate_assembly()
    report = candidate.diagnostics()

    assert candidate.ready is False
    assert candidate.dispatch_enabled is False
    assert not hasattr(candidate, "process_stream")
    assert report["schema_version"] == "a00.candidate_assembly_diagnostics.v1"
    assert report["candidate_only"] is True
    assert report["status"] == "prepared_not_integrated"
    assert report["ready"] is False
    assert report["dispatch_enabled"] is False
    assert report["final_freeze"] is False
    assert report["production_takeover"] is False
    assert report["a19_included"] is False
    assert report["node_count"] == 16
    assert report["handoff_count"] == 25
    assert report["degradation_path_count"] == 8
    assert report["empty_config_preserved"] is True
    assert report["pending_repair_confirmation"] == ["A09", "A11", "A16", "A17"]
    assert "A09" in report["missing_by_owner"]
    assert "A17" in report["missing_by_owner"]
    assert report["unattached_nodes"] == [node.node_id for node in candidate.config.nodes]


def test_candidate_bindings_resolve_or_are_explicit_javascript_paths() -> None:
    cfg = load_candidate_assembly_config()
    python_nodes = 0
    for node in cfg.nodes:
        for binding in node.bindings:
            if binding.startswith("smartmuscle."):
                assert callable(_resolve_dotted(binding)), binding
                python_nodes += 1
            else:
                # JS adapters are declared as path#symbol and are never wrapped
                # by this Python-only candidate entry.
                source, marker, symbol = binding.partition("#")
                assert marker == "#" and symbol, binding
                assert (ROOT / source).is_file(), source
    assert python_nodes >= 20


def test_handoff_graph_and_pending_repairs_are_visible() -> None:
    cfg = load_candidate_assembly_config()
    ids = {node.node_id for node in cfg.nodes}
    for edge in cfg.handoffs:
        assert edge.source in ids and edge.target in ids
        assert edge.payload
    statuses = {node.node_id: node.status for node in cfg.nodes}
    for node_id in ("A09.repetitions", "A11.phase", "A16.coaching", "A17.edge_shadow"):
        assert statuses[node_id] == "pending_repair_confirmation"
    by_id = {node.node_id: node for node in cfg.nodes}
    assert any("GAP-01" in item for item in by_id["A09.repetitions"].missing)
    assert any("GAP-02" in item for item in by_id["A09.repetitions"].missing)
    assert any("P2" in item and "P3" in item for item in by_id["A16.coaching"].missing)
    assert any("S1-S4" in item for item in by_id["A17.edge_shadow"].missing)
    assert any("P6" in item for item in by_id["A11.phase"].missing)


def test_degradation_map_keeps_missing_as_missing_and_no_a19() -> None:
    cfg = load_candidate_assembly_config()
    absent = {item.absent for item in cfg.degradation_paths}
    assert {
        "camera_or_keypoints", "calibration", "flex", "imu", "vqf",
        "a05_deployable_model", "as_of_reference", "independent_acceptance",
    } <= absent
    assert cfg.a19_included is False
    assert not any("A19" in node.node_id or "scale" in node.node_id for node in cfg.nodes)
    # Empty/unknown inputs cannot be filled from the candidate declaration itself.
    assert all("不" in item.fallback or "无" in item.fallback or "缺" in item.fallback
               for item in cfg.degradation_paths)


def test_empty_bootstrap_diagnostics_are_preserved() -> None:
    pipeline = build_pipeline()
    report = pipeline.diagnostics()
    assert report.state == "empty"
    assert report.ok is True
    assert report.registered_modules == ()
    assert report.usable_modules == ()
    assert report.tasks == ()
    assert report.as_dict()["schema_version"] == "a00.diagnostics.v1"


@pytest.mark.parametrize(
    "field, value",
    [
        ("candidate_only", False),
        ("final_freeze", True),
        ("production_takeover", True),
        ("a19_included", True),
        ("status", "integrated"),
    ],
)
def test_candidate_guardrails_reject_production_or_freeze_upgrade(field: str, value: Any) -> None:
    raw = copy.deepcopy(_raw())
    raw[field] = value
    with pytest.raises(CandidateAssemblyError):
        build_candidate_assembly(raw)


def test_candidate_handoff_rejects_unknown_node() -> None:
    raw = copy.deepcopy(_raw())
    raw["handoffs"][0]["to"] = "A99.unknown"
    with pytest.raises(CandidateAssemblyError, match="unknown node"):
        build_candidate_assembly(raw)
