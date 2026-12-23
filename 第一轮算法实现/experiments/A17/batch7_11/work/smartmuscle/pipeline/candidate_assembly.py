"""Batch-seven retry 1: A00-owned no-scale candidate assembly *preparation*.

This is deliberately a declaration and diagnostics surface, not a production
pipeline.  It does not auto-discover modules, wrap upstream handlers, dispatch
business messages, or enable an edge takeover.  ``build_pipeline()`` keeps its
existing bootstrap behaviour and empty-config diagnostics.

The later formal integration must replace each declared node with a reviewed
module binding and record concrete input/output handoff evidence.  Until then
``CandidateAssembly.dispatch_enabled`` and ``ready`` are always false.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .config import PROJECT_ROOT
from .errors import ConfigError

CANDIDATE_ASSEMBLY_SCHEMA_VERSION = "a00.candidate_assembly_config.v1"
CANDIDATE_DIAGNOSTICS_SCHEMA_VERSION = "a00.candidate_assembly_diagnostics.v1"
DEFAULT_CANDIDATE_ASSEMBLY_CONFIG = (
    PROJECT_ROOT / "configs" / "runtime" / "no_scale_candidate.v1.json"
)


class CandidateAssemblyError(ConfigError):
    """A candidate-assembly declaration is malformed or crosses its boundary."""


def _strings(value: Any, label: str, *, allow_empty: bool = True) -> tuple[str, ...]:
    if not isinstance(value, (list, tuple)) or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise CandidateAssemblyError(f"{label} must be a list of non-empty strings")
    result = tuple(value)
    if not allow_empty and not result:
        raise CandidateAssemblyError(f"{label} must not be empty")
    if len(set(result)) != len(result):
        raise CandidateAssemblyError(f"{label} contains duplicates")
    return result


@dataclass(frozen=True, slots=True)
class CandidateNode:
    node_id: str
    owner: str
    stage: str
    bindings: tuple[str, ...]
    source_paths: tuple[str, ...]
    time_scales: tuple[str, ...]
    inputs: tuple[str, ...]
    outputs: tuple[str, ...]
    status: str
    evidence_source: tuple[str, ...]
    missing: tuple[str, ...]
    degradation: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "node_id": self.node_id,
            "owner": self.owner,
            "stage": self.stage,
            "bindings": list(self.bindings),
            "source_paths": list(self.source_paths),
            "time_scales": list(self.time_scales),
            "inputs": list(self.inputs),
            "outputs": list(self.outputs),
            "status": self.status,
            "evidence_source": list(self.evidence_source),
            "missing": list(self.missing),
            "degradation": list(self.degradation),
        }


@dataclass(frozen=True, slots=True)
class CandidateHandoff:
    source: str
    target: str
    payload: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {"from": self.source, "to": self.target, "payload": list(self.payload)}


@dataclass(frozen=True, slots=True)
class CandidateDegradation:
    absent: str
    affected: tuple[str, ...]
    fallback: str

    def as_dict(self) -> dict[str, Any]:
        return {
            "absent": self.absent,
            "affected": list(self.affected),
            "fallback": self.fallback,
        }


@dataclass(frozen=True, slots=True)
class CandidateAssemblyConfig:
    """Validated candidate-only declaration loaded from runtime config."""

    schema_version: str
    profile: str
    candidate_id: str
    candidate_version: str
    contract_version: str
    status: str
    candidate_only: bool
    final_freeze: bool
    production_takeover: bool
    a19_included: bool
    pending_repair_confirmation: tuple[str, ...]
    required_contracts: tuple[str, ...]
    nodes: tuple[CandidateNode, ...]
    handoffs: tuple[CandidateHandoff, ...]
    degradation_paths: tuple[CandidateDegradation, ...]
    notes: tuple[str, ...]

    def as_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "profile": self.profile,
            "candidate_id": self.candidate_id,
            "candidate_version": self.candidate_version,
            "contract_version": self.contract_version,
            "status": self.status,
            "candidate_only": self.candidate_only,
            "final_freeze": self.final_freeze,
            "production_takeover": self.production_takeover,
            "a19_included": self.a19_included,
            "pending_repair_confirmation": list(self.pending_repair_confirmation),
            "required_contracts": list(self.required_contracts),
            "nodes": [node.as_dict() for node in self.nodes],
            "handoffs": [edge.as_dict() for edge in self.handoffs],
            "degradation_paths": [item.as_dict() for item in self.degradation_paths],
            "notes": list(self.notes),
        }


@dataclass(frozen=True, slots=True)
class CandidateAssembly:
    """Callable, read-only diagnostic surface for candidate assembly.

    It has no handler/dispatch API on purpose: all upstream adapters and the
    A09/A11/A16/A17 repairs still need one unified confirmation before wiring.
    """

    config: CandidateAssemblyConfig
    config_path: str
    @property
    def ready(self) -> bool:
        return False

    @property
    def dispatch_enabled(self) -> bool:
        return False

    def diagnostics(self) -> dict[str, Any]:
        nodes = self.config.nodes
        return {
            "schema_version": CANDIDATE_DIAGNOSTICS_SCHEMA_VERSION,
            "candidate_id": self.config.candidate_id,
            "candidate_version": self.config.candidate_version,
            "config_path": self.config_path,
            "candidate_only": self.config.candidate_only,
            "status": self.config.status,
            "ready": self.ready,
            "dispatch_enabled": self.dispatch_enabled,
            "final_freeze": self.config.final_freeze,
            "production_takeover": self.config.production_takeover,
            "a19_included": self.config.a19_included,
            "pending_repair_confirmation": list(self.config.pending_repair_confirmation),
            "node_count": len(nodes),
            "nodes": [node.as_dict() for node in nodes],
            "unattached_nodes": [node.node_id for node in nodes],
            "handoff_count": len(self.config.handoffs),
            "degradation_path_count": len(self.config.degradation_paths),
            "missing_by_owner": {
                owner: sorted({node.node_id for node in nodes if node.owner == owner and node.missing})
                for owner in sorted({node.owner for node in nodes})
                if any(node.owner == owner and node.missing for node in nodes)
            },
            "empty_config_preserved": True,
            "notes": list(self.config.notes),
        }


def _node(raw: Any, index: int) -> CandidateNode:
    label = f"nodes[{index}]"
    if not isinstance(raw, Mapping):
        raise CandidateAssemblyError(f"{label} must be an object")
    required = {
        "node_id", "owner", "stage", "bindings", "source_paths", "time_scales",
        "inputs", "outputs", "status", "evidence_source", "missing", "degradation",
    }
    missing = sorted(required - set(raw))
    unknown = sorted(set(raw) - required)
    if missing or unknown:
        raise CandidateAssemblyError(
            f"{label} keys mismatch; missing={missing}, unknown={unknown}"
        )
    for key in ("node_id", "owner", "stage", "status"):
        if not isinstance(raw[key], str) or not raw[key].strip():
            raise CandidateAssemblyError(f"{label}.{key} must be a non-empty string")
    for key in ("bindings", "source_paths"):
        _strings(raw[key], f"{label}.{key}", allow_empty=False)
    for source in raw["source_paths"]:
        if not (PROJECT_ROOT / source).is_file():
            raise CandidateAssemblyError(f"{label}.source_paths is not a file: {source}")
    return CandidateNode(
        node_id=raw["node_id"], owner=raw["owner"], stage=raw["stage"],
        bindings=_strings(raw["bindings"], f"{label}.bindings", allow_empty=False),
        source_paths=tuple(raw["source_paths"]),
        time_scales=_strings(raw["time_scales"], f"{label}.time_scales", allow_empty=False),
        inputs=_strings(raw["inputs"], f"{label}.inputs", allow_empty=False),
        outputs=_strings(raw["outputs"], f"{label}.outputs", allow_empty=False),
        status=raw["status"],
        evidence_source=_strings(raw["evidence_source"], f"{label}.evidence_source"),
        missing=_strings(raw["missing"], f"{label}.missing"),
        degradation=_strings(raw["degradation"], f"{label}.degradation"),
    )


def _candidate_config_from_mapping(raw: Any) -> CandidateAssemblyConfig:
    if not isinstance(raw, Mapping):
        raise CandidateAssemblyError("candidate config must be a JSON object")
    if raw.get("schema_version") != CANDIDATE_ASSEMBLY_SCHEMA_VERSION:
        raise CandidateAssemblyError("unsupported candidate config schema_version")
    if raw.get("contract_version") != "1.0.0":
        raise CandidateAssemblyError("candidate config must target contract 1.0.0")
    # These guards are intentional: a prepared proposal must not become a
    # production/final artifact by editing one boolean in the candidate file.
    if raw.get("candidate_only") is not True or raw.get("final_freeze") is not False:
        raise CandidateAssemblyError("candidate config must be candidate_only and not final freeze")
    if raw.get("production_takeover") is not False or raw.get("a19_included") is not False:
        raise CandidateAssemblyError("candidate config must not enable takeover or A19")
    if raw.get("status") != "prepared_not_integrated":
        raise CandidateAssemblyError("candidate config status must be prepared_not_integrated")
    allowed = {
        "schema_version", "profile", "candidate_id", "candidate_version",
        "contract_version", "status", "candidate_only", "final_freeze",
        "production_takeover", "a19_included", "pending_repair_confirmation",
        "required_contracts", "notes", "nodes", "handoffs", "degradation_paths",
    }
    if set(raw) != allowed:
        raise CandidateAssemblyError(
            f"candidate config keys mismatch; missing={sorted(allowed - set(raw))}, "
            f"unknown={sorted(set(raw) - allowed)}"
        )
    nodes = tuple(_node(item, i) for i, item in enumerate(raw["nodes"]))
    if not nodes:
        raise CandidateAssemblyError("candidate config nodes must not be empty")
    ids = [node.node_id for node in nodes]
    if len(ids) != len(set(ids)):
        raise CandidateAssemblyError("candidate config duplicate node_id")
    known = set(ids)

    handoffs: list[CandidateHandoff] = []
    for i, item in enumerate(raw["handoffs"]):
        if not isinstance(item, Mapping) or set(item) != {"from", "to", "payload"}:
            raise CandidateAssemblyError(f"handoffs[{i}] must have from/to/payload only")
        source_id, target_id = item["from"], item["to"]
        if source_id not in known or target_id not in known:
            raise CandidateAssemblyError(f"handoffs[{i}] references unknown node")
        payload = _strings(item["payload"], f"handoffs[{i}].payload", allow_empty=False)
        handoffs.append(CandidateHandoff(source_id, target_id, payload))

    degradations = []
    for i, item in enumerate(raw["degradation_paths"]):
        if not isinstance(item, Mapping) or set(item) != {"absent", "affected", "fallback"}:
            raise CandidateAssemblyError(f"degradation_paths[{i}] keys mismatch")
        affected = _strings(item["affected"], f"degradation_paths[{i}].affected", allow_empty=False)
        if not set(affected) <= known:
            raise CandidateAssemblyError(f"degradation_paths[{i}] unknown affected node")
        if not isinstance(item["fallback"], str) or not item["fallback"].strip():
            raise CandidateAssemblyError(f"degradation_paths[{i}].fallback must be text")
        degradations.append(CandidateDegradation(item["absent"], affected, item["fallback"]))

    for path_value in _strings(raw["required_contracts"], "required_contracts", allow_empty=False):
        if not (PROJECT_ROOT / path_value).is_file():
            raise CandidateAssemblyError(f"required contract file missing: {path_value}")
    return CandidateAssemblyConfig(
        schema_version=raw["schema_version"], profile=raw["profile"],
        candidate_id=raw["candidate_id"], candidate_version=raw["candidate_version"],
        contract_version=raw["contract_version"], status=raw["status"],
        candidate_only=raw["candidate_only"], final_freeze=raw["final_freeze"],
        production_takeover=raw["production_takeover"], a19_included=raw["a19_included"],
        pending_repair_confirmation=_strings(raw["pending_repair_confirmation"], "pending_repair_confirmation"),
        required_contracts=tuple(raw["required_contracts"]), nodes=nodes,
        handoffs=tuple(handoffs), degradation_paths=tuple(degradations),
        notes=_strings(raw["notes"], "notes"),
    )



def load_candidate_assembly_config(
    path: str | os.PathLike[str] | None = None,
) -> CandidateAssemblyConfig:
    """Load and validate the candidate-only no-scale declaration.

    This is *not* a normal runtime configuration (it is intentionally separate
    from ``runtime.v1``): it has no task routes and cannot be passed to
    ``build_pipeline`` as an executable config.
    """

    source = DEFAULT_CANDIDATE_ASSEMBLY_CONFIG if path is None else Path(path)
    try:
        raw = json.loads(source.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise CandidateAssemblyError(f"cannot load candidate config {source}: {exc}") from exc
    return _candidate_config_from_mapping(raw)


def build_candidate_assembly(
    config: CandidateAssemblyConfig | Mapping[str, Any] | str | os.PathLike[str] | None = None,
) -> CandidateAssembly:
    """Return the callable, read-only candidate diagnostic entry.

    A mapping/path is validated through the same candidate-only loader.  This
    function never builds or mutates a regular ``Pipeline`` and never calls
    upstream business handlers.
    """

    if config is None:
        cfg = load_candidate_assembly_config()
        source = str(DEFAULT_CANDIDATE_ASSEMBLY_CONFIG.relative_to(PROJECT_ROOT))
    elif isinstance(config, CandidateAssemblyConfig):
        cfg = config
        source = "in-memory"
    elif isinstance(config, Mapping):
        # Validate in memory; never create a temp file outside the project.
        cfg = _candidate_config_from_mapping(config)
        source = "in-memory"
    elif isinstance(config, (str, os.PathLike)):
        cfg = load_candidate_assembly_config(config)
        source = str(Path(config))
    else:
        raise CandidateAssemblyError(
            "config must be None, CandidateAssemblyConfig, mapping, or path"
        )
    return CandidateAssembly(config=cfg, config_path=source)
