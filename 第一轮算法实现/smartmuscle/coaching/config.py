"""A16 versioned configuration (first round, project proposal, not frozen).

Every numeric threshold in ``configs/A16/coaching.v1.json`` carries a unit,
source and validation status.  Nothing in this file is a validated clinical or
deployment threshold.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

MODULE_VERSION = "A16-B7FIX-R5"
CONFIG_VERSION = "A16-CFG-B7FIX-R5"
ALGORITHM_VERSION = "A16-B7FIX-R5"
SCHEMA_VERSION = "1.0.0"
SNAPSHOT_VERSION = "1.0.0"

DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "configs" / "A16" / "coaching.v1.json"
)

STANDARD_CONDITION_KEYS = (
    "action_variant",
    "load_kg",
    "camera_position",
    "side",
    "wear_orientation",
    "strap_tightness",
    "calibration_version",
)
TEMPO_CONDITION_KEYS = STANDARD_CONDITION_KEYS + (
    "target_tempo",
    "rom_band",
    "measurement_method",
)
SUPPORT_CONDITION_KEYS = (
    "platform_calibration",
    "foot_position_orientation",
    "support_condition",
    "support_task",
    "action_variant",
    "loaded_side",
    "load_kg",
    "time_window",
    "filter_version",
)


@dataclass(frozen=True)
class CandidateSpec:
    """One deterministic prompt candidate (text is fixed, never LLM-generated)."""

    code: str
    feedback_key: str
    priority: int
    algorithm_refs: tuple[str, ...]
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "code": self.code,
            "feedback_key": self.feedback_key,
            "priority": self.priority,
            "algorithm_refs": list(self.algorithm_refs),
            "message": self.message,
        }


@dataclass(frozen=True)
class CoachingConfig:
    """Versioned A16 parameters.  Defaults mirror ``coaching.v1.json``."""

    reference_aggregate: str = "median"
    reference_take_first_n: int = 3
    reference_min_quality: float = 0.5
    feedback_min_evidence_quality: float = 0.6
    feedback_cooldown_ms: float = 8000.0
    feedback_cooldown_min_rep_gap: int = 1
    compensation_trunk_lean_deg: float = 15.0
    compensation_arm_forward_deg: float = 25.0
    fast_lowering_ratio_max: float = 0.8
    review_aggregation: str = "mean"
    review_min_metric_quality: float = 0.5
    review_rom_shrink_tolerance_deg: float = 3.0
    review_lean_increase_tolerance_deg: float = 3.0
    condition_profile_standard: tuple[str, ...] = STANDARD_CONDITION_KEYS
    condition_profile_tempo: tuple[str, ...] = TEMPO_CONDITION_KEYS
    condition_profile_support: tuple[str, ...] = SUPPORT_CONDITION_KEYS
    candidates: tuple[CandidateSpec, ...] = (
        CandidateSpec(
            "rom_short",
            "a16.rom_restore.v1",
            10,
            ("16",),
            "下一次动作恢复目标幅度，把动作做完整。",
        ),
        CandidateSpec(
            "compensation_obvious",
            "a16.arm_by_side.v1",
            20,
            ("17",),
            "下一次让上臂留在身侧，保持躯干稳定。",
        ),
        CandidateSpec(
            "lowering_fast",
            "a16.slower_lowering.v1",
            30,
            ("11", "13", "18"),
            "下一次下放放慢一些，保持动作受控。",
        ),
        CandidateSpec(
            "bilateral_onset_lag",
            "a16.start_together.v1",
            35,
            ("18",),
            "下一次左右两侧同时起动，保持两侧同步。",
        ),
        CandidateSpec(
            "emg_local_clue",
            "a16.emg_cue.v1",
            40,
            ("01", "06", "08", "15"),
            "留意目标肌群的发力，保持动作条件一致。",
        ),
    )

    def required_condition_keys(self, profile: str | None) -> tuple[str, ...]:
        name = "standard" if profile is None else str(profile)
        value = getattr(self, f"condition_profile_{name}", None)
        if value is None:
            raise ValueError(f"unknown A16 condition profile: {name!r}")
        return tuple(value)

    def candidate(self, code: str) -> CandidateSpec:
        for item in self.candidates:
            if item.code == code:
                return item
        raise KeyError(code)

    def candidates_in_priority_order(self) -> tuple[CandidateSpec, ...]:
        return tuple(sorted(self.candidates, key=lambda item: item.priority))


_FLOAT_FIELDS = {
    "reference_min_quality",
    "feedback_min_evidence_quality",
    "feedback_cooldown_ms",
    "compensation_trunk_lean_deg",
    "compensation_arm_forward_deg",
    "fast_lowering_ratio_max",
    "review_min_metric_quality",
    "review_rom_shrink_tolerance_deg",
    "review_lean_increase_tolerance_deg",
}
_INT_FIELDS = {"reference_take_first_n", "feedback_cooldown_min_rep_gap"}
_STR_FIELDS = {"reference_aggregate", "review_aggregation"}
_TUPLE_FIELDS = {
    "condition_profile_standard",
    "condition_profile_tempo",
    "condition_profile_support",
}


def _coerce_value(name: str, value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError(f"A16 config field {name!r} must not be boolean")
    if name in _FLOAT_FIELDS:
        if not isinstance(value, (int, float)):
            raise ValueError(f"A16 config field {name!r} must be numeric")
        out = float(value)
        if out != out or out in (float("inf"), float("-inf")):
            raise ValueError(f"A16 config field {name!r} must be finite")
        return out
    if name in _INT_FIELDS:
        if not isinstance(value, (int, float)) or float(value) != int(value):
            raise ValueError(f"A16 config field {name!r} must be an integer")
        return int(value)
    if name in _STR_FIELDS:
        if not isinstance(value, str) or not value:
            raise ValueError(f"A16 config field {name!r} must be a non-empty string")
        return value
    if name in _TUPLE_FIELDS:
        if not isinstance(value, (list, tuple)) or not all(
            isinstance(item, str) and item for item in value
        ):
            raise ValueError(f"A16 config field {name!r} must be a string sequence")
        return tuple(value)
    raise ValueError(f"unknown A16 config field: {name!r}")


def _parse_candidates(raw: Any) -> tuple[CandidateSpec, ...]:
    if not isinstance(raw, (list, tuple)):
        raise ValueError("A16 candidates must be a list")
    out: list[CandidateSpec] = []
    seen_codes: set[str] = set()
    seen_keys: set[str] = set()
    for index, item in enumerate(raw):
        if not isinstance(item, Mapping):
            raise ValueError(f"A16 candidate[{index}] must be a mapping")
        try:
            code = str(item["code"])
            feedback_key = str(item["feedback_key"])
            priority = int(item["priority"])
            message = str(item["message"])
            refs = tuple(str(part) for part in item["algorithm_refs"])
        except KeyError as exc:
            raise ValueError(f"A16 candidate[{index}] missing field {exc}") from exc
        if not code or not feedback_key or not message:
            raise ValueError(f"A16 candidate[{index}] has an empty field")
        if code in seen_codes or feedback_key in seen_keys:
            raise ValueError(f"A16 candidate[{index}] duplicates code or feedback_key")
        seen_codes.add(code)
        seen_keys.add(feedback_key)
        out.append(CandidateSpec(code, feedback_key, priority, refs, message))
    if not out:
        raise ValueError("A16 candidates must not be empty")
    if len({item.priority for item in out}) != len(out):
        raise ValueError("A16 candidate priorities must be unique")
    return tuple(sorted(out, key=lambda item: item.priority))


def _validate(cfg: CoachingConfig) -> None:
    if cfg.reference_aggregate != "median":
        raise ValueError("A16 only implements the design-required median aggregate")
    if cfg.reference_take_first_n < 1:
        raise ValueError("reference_take_first_n must be >= 1")
    for name in ("reference_min_quality", "feedback_min_evidence_quality",
                 "review_min_metric_quality"):
        if not 0.0 <= getattr(cfg, name) <= 1.0:
            raise ValueError(f"{name} must be within [0, 1]")
    if cfg.feedback_cooldown_ms < 0.0 or cfg.feedback_cooldown_min_rep_gap < 0:
        raise ValueError("cooldown values must be >= 0")
    if cfg.review_aggregation not in {"mean", "median"}:
        raise ValueError("review_aggregation must be 'mean' or 'median'")
    for name in ("compensation_trunk_lean_deg", "compensation_arm_forward_deg",
                 "review_rom_shrink_tolerance_deg", "review_lean_increase_tolerance_deg"):
        if getattr(cfg, name) < 0.0:
            raise ValueError(f"{name} must be >= 0")
    if not 0.0 < cfg.fast_lowering_ratio_max < 10.0:
        raise ValueError("fast_lowering_ratio_max must be within (0, 10)")
    for name in ("standard", "tempo", "support"):
        keys = cfg.required_condition_keys(name)
        if not keys or len(set(keys)) != len(keys):
            raise ValueError(f"condition_profile_{name} must be non-empty and unique")


def config_from_mapping(data: Mapping[str, Any]) -> CoachingConfig:
    """Build a config from the JSON file mapping (or a flat values dict)."""

    if not isinstance(data, Mapping):
        raise ValueError("A16 config must be a mapping")
    values = data.get("values") if isinstance(data.get("values"), Mapping) else data
    profiles = data.get("condition_profiles") if isinstance(data.get("condition_profiles"), Mapping) else {}
    known = {field.name for field in fields(CoachingConfig)} - {"candidates"}
    kwargs: dict[str, Any] = {}
    for name in known:
        if name in values:
            kwargs[name] = _coerce_value(name, values[name])
    for profile, keys in profiles.items():
        field_name = f"condition_profile_{profile}"
        if field_name not in known:
            raise ValueError(f"unknown A16 condition profile: {profile!r}")
        kwargs[field_name] = _coerce_value(field_name, keys)
    unknown = set(values) - known
    if unknown:
        raise ValueError(f"unknown A16 config fields: {sorted(unknown)}")
    if "candidates" in data:
        kwargs["candidates"] = _parse_candidates(data["candidates"])
    cfg = CoachingConfig(**kwargs)
    _validate(cfg)
    return cfg


@lru_cache(maxsize=4)
def _load_cached(path_text: str, mtime_ns: int) -> CoachingConfig:
    data = json.loads(Path(path_text).read_text(encoding="utf-8"))
    return config_from_mapping(data)


def load_config(path: str | Path | None = None) -> CoachingConfig:
    """Load the versioned A16 config; a missing default file falls back to defaults."""

    target = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if path is None and not target.exists():
        return CoachingConfig()
    resolved = target.resolve()
    if not resolved.exists():
        raise ValueError(f"A16 config not found: {target}")
    return _load_cached(str(resolved), resolved.stat().st_mtime_ns)


def config_to_dict(cfg: CoachingConfig | None = None) -> dict[str, Any]:
    cfg = cfg or load_config()
    values = {
        field.name: (list(getattr(cfg, field.name)) if field.name in _TUPLE_FIELDS else getattr(cfg, field.name))
        for field in fields(CoachingConfig)
        if field.name != "candidates"
    }
    return {
        "module": "A16",
        "config_version": CONFIG_VERSION,
        "algorithm_version": ALGORITHM_VERSION,
        "contract_version": SCHEMA_VERSION,
        "values": values,
        "condition_profiles": {
            name: list(cfg.required_condition_keys(name))
            for name in ("standard", "tempo", "support")
        },
        "candidates": [item.to_dict() for item in cfg.candidates],
    }


__all__ = [
    "ALGORITHM_VERSION",
    "CONFIG_VERSION",
    "DEFAULT_CONFIG_PATH",
    "MODULE_VERSION",
    "SCHEMA_VERSION",
    "SNAPSHOT_VERSION",
    "STANDARD_CONDITION_KEYS",
    "SUPPORT_CONDITION_KEYS",
    "TEMPO_CONDITION_KEYS",
    "CandidateSpec",
    "CoachingConfig",
    "config_from_mapping",
    "config_to_dict",
    "load_config",
]
