"""Versioned, explicitly uncalibrated parameters for A11.

The historical baseline constants are the formula in the supplied replication
scripts.  The deployment-extension constants are project design choices and
are marked ``example_not_frozen`` in ``configs/A11/phase.v2.json``; they are
not claimed as clinically validated.  ``phase.v1.json`` is retained only as
the batch-4 snapshot.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping

from .errors import PhaseInputError

MODULE_VERSION = "A11-B7-R1"
CONFIG_VERSION = "A11-CFG-B5-R1"
CONTRACT_VERSION = "1.0.0"
TURN_STRATEGIES = ("historical", "extended")
CLASS_NAMES = ("bench", "curl", "fly", "lateral_raise", "shoulder_press")


def _finite(value: Any, name: str) -> float:
    if isinstance(value, bool):
        raise PhaseInputError("invalid_config_parameter", f"{name} must be numeric")
    try:
        out = float(value)
    except (TypeError, ValueError) as exc:
        raise PhaseInputError("invalid_config_parameter", f"{name} must be numeric") from exc
    if not (out > 0.0 and out < float("inf")):
        raise PhaseInputError("invalid_config_parameter", f"{name} must be finite and > 0")
    return out


@dataclass(frozen=True)
class PhaseConfig:
    """A11 parameters.  Durations are milliseconds, rates are rad/s."""

    # Historical formula (from the supplied replication scripts; do not tune).
    baseline_low_phase: float = 0.2
    baseline_high_phase: float = 0.8
    early_low_phase: float = 0.1
    early_high_phase: float = 0.3
    late_low_phase: float = 0.7
    late_high_phase: float = 0.9
    smoothing_window_samples: int = 7
    normalization_floor: float = 1e-9
    imu_step_ms: float = 10.0
    flex_step_ms: float = 20.0

    # Degeneracy gate.
    axis_degenerate_rad_s: float = 1e-6

    # Extended route (project design proposals, not frozen/validated).
    extended_default_low_phase: float = 0.05
    extended_default_high_phase: float = 0.95
    target_rhythm_margin_phase: float = 0.05
    direction_epsilon_ratio: float = 0.05
    direction_persistence_samples: int = 3
    top_hold_min_ms: float = 250.0
    flex_high_ratio: float = 0.8
    elbow_min_prominence_deg: float = 5.0
    elbow_hold_tolerance_deg: float = 5.0
    elbow_max_gap_ms: float = 250.0

    # Uncertainty budget passed to A01 phase records (not a statistical CI).
    boundary_error_ms: float = 35.0
    vision_boundary_error_ms: float = 20.0

    def __post_init__(self) -> None:
        if not (0.0 <= self.baseline_low_phase < self.baseline_high_phase <= 1.0):
            raise PhaseInputError("invalid_config_parameter", "invalid baseline phase window")
        if not (
            0.0 <= self.extended_default_low_phase
            < self.extended_default_high_phase
            <= 1.0
        ):
            raise PhaseInputError("invalid_config_parameter", "invalid extended phase window")
        if self.smoothing_window_samples != 7:
            raise PhaseInputError(
                "unsupported_smoothing_window",
                "the historical baseline is defined only for the 7-sample centered kernel",
            )
        if int(self.smoothing_window_samples) != self.smoothing_window_samples:
            raise PhaseInputError("invalid_config_parameter", "smoothing window must be an integer")
        _finite(self.normalization_floor, "normalization_floor")
        _finite(self.axis_degenerate_rad_s, "axis_degenerate_rad_s")
        _finite(self.imu_step_ms, "imu_step_ms")
        _finite(self.flex_step_ms, "flex_step_ms")
        _finite(self.top_hold_min_ms, "top_hold_min_ms")
        _finite(self.elbow_max_gap_ms, "elbow_max_gap_ms")
        _finite(self.boundary_error_ms, "boundary_error_ms")
        _finite(self.vision_boundary_error_ms, "vision_boundary_error_ms")
        if not (0.0 < self.direction_epsilon_ratio < 1.0):
            raise PhaseInputError("invalid_config_parameter", "direction_epsilon_ratio must be in (0,1)")
        if int(self.direction_persistence_samples) < 1:
            raise PhaseInputError("invalid_config_parameter", "direction_persistence_samples must be >= 1")
        if not (0.0 < self.flex_high_ratio <= 1.0):
            raise PhaseInputError("invalid_config_parameter", "flex_high_ratio must be in (0,1]")
        if not (0.0 < self.target_rhythm_margin_phase <= 1.0):
            raise PhaseInputError("invalid_config_parameter", "target_rhythm_margin_phase must be in (0,1]")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data["config_version"] = CONFIG_VERSION
        data["algorithm_version"] = MODULE_VERSION
        return data

    @property
    def config_version(self) -> str:
        return CONFIG_VERSION

    @property
    def algorithm_version(self) -> str:
        return MODULE_VERSION


DEFAULT_CONFIG = PhaseConfig()


def config_from_mapping(data: Mapping[str, Any] | None) -> PhaseConfig:
    """Build a config from a mapping (values, or the JSON's ``values`` block)."""

    if data is None:
        return DEFAULT_CONFIG
    if isinstance(data, PhaseConfig):
        return data
    if not isinstance(data, Mapping):
        raise PhaseInputError("invalid_config", "config must be a mapping or PhaseConfig")
    values = data.get("values", data)
    if not isinstance(values, Mapping):
        raise PhaseInputError("invalid_config", "config values must be a mapping")
    allowed = set(PhaseConfig.__dataclass_fields__)
    unknown = sorted(set(values) - allowed - {"config_version", "algorithm_version"})
    if unknown:
        raise PhaseInputError("invalid_config_parameter", f"unknown config keys: {unknown}")
    kwargs = {key: values[key] for key in allowed if key in values}
    return PhaseConfig(**kwargs)


def load_config(path: str | Path | None = None) -> PhaseConfig:
    """Read a locally versioned config; no implicit fallback to another version."""

    config_path = Path(path) if path is not None else Path(__file__).resolve().parents[2] / "configs/A11/phase.v2.json"
    try:
        payload = json.loads(config_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PhaseInputError("config_not_found", f"missing config: {config_path}") from exc
    except (OSError, json.JSONDecodeError) as exc:
        raise PhaseInputError("invalid_config_file", f"cannot read config: {config_path}") from exc
    if not isinstance(payload, Mapping):
        raise PhaseInputError("invalid_config_file", "config root must be an object")
    if payload.get("config_version") not in (None, CONFIG_VERSION):
        raise PhaseInputError("config_version_mismatch", "config_version does not match this module")
    return config_from_mapping(payload)


__all__ = [
    "ALGORITHM_VERSION",
    "CLASS_NAMES",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG",
    "MODULE_VERSION",
    "PhaseConfig",
    "TURN_STRATEGIES",
    "config_from_mapping",
    "load_config",
]

# The algorithm and module delivery versions are the same in this batch.
ALGORITHM_VERSION = MODULE_VERSION
