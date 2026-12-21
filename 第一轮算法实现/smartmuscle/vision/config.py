"""A13 versioned, explicitly uncalibrated configuration.

Every numeric threshold is a project proposal with a unit and validation
status (``example_not_frozen`` unless stated otherwise).  Nothing here is a
frozen clinical or deployment threshold.  ``VisionConfig()`` and
``configs/A13/vision.v1.json`` carry the same values; a test enforces that
they do not drift apart.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

MODULE_VERSION = "A13-B5-R1"
CONFIG_VERSION = "A13-CFG-B5-R1"
ALGORITHM_VERSION = "A13-B5-R1"
SCHEMA_VERSION = "1.0.0"

DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "configs" / "A13" / "vision.v1.json"
)


@dataclass(frozen=True)
class VisionConfig:
    """Proposed A13 parameters (all ``example_not_frozen``)."""

    # A landmark is usable only when its confidence is at least this value.
    # 0.65 mirrors the threshold used by the read-only original camera.js.
    min_confidence: float = 0.65
    # A bone whose pixel length is at or below this value is degenerate.
    min_bone_px: float = 1e-6
    # Consecutive visible frames farther apart than this start a new segment.
    max_gap_ms: float = 250.0
    # A rep window must be covered by frames within this distance of each edge.
    edge_tolerance_ms: float = 250.0
    # Minimum angle reversal (degree) that confirms a turning point.
    hysteresis_deg: float = 10.0
    # Same reversal threshold for the dimensionless wrist-height metric.
    hysteresis_wrist_ratio: float = 0.10
    # A visible series needs this many samples before an extremum is reported.
    min_visible_frames: int = 3
    # Fraction of usable frames required inside a confirmed rep window.
    # 1.0 = any occluded/unusable frame makes amplitude unknown (conservative).
    min_rom_coverage: float = 1.0
    # Below this observable excursion the trajectory is not a judged movement.
    min_visible_excursion_deg: float = 5.0
    # Same guard for the dimensionless wrist-height metric.
    min_visible_excursion_ratio: float = 0.05
    # Centered moving-average window; 1 disables smoothing.
    smoothing_samples: int = 1


_FIELD_TYPES: dict[str, type] = {field.name: type(getattr(VisionConfig(), field.name))
                                  for field in fields(VisionConfig)}


def _coerce(name: str, value: Any) -> Any:
    target = _FIELD_TYPES[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"A13 config field {name!r} must be a finite number")
    if target is int:
        if float(value) != int(value):
            raise ValueError(f"A13 config field {name!r} must be an integer")
        return int(value)
    result = float(value)
    if result != result or result in (float("inf"), float("-inf")):
        raise ValueError(f"A13 config field {name!r} must be finite")
    return result


def config_from_mapping(data: Mapping[str, Any]) -> VisionConfig:
    """Build a config from either the JSON file mapping or a flat values dict."""

    if not isinstance(data, Mapping):
        raise ValueError("A13 config must be a mapping")
    values = data.get("values") if isinstance(data.get("values"), Mapping) else data
    known = set(_FIELD_TYPES)
    unknown = set(values) - known
    if unknown:
        raise ValueError(f"unknown A13 config fields: {sorted(unknown)}")
    kwargs = {name: _coerce(name, values[name]) for name in values}
    cfg = VisionConfig(**kwargs)
    _validate(cfg)
    return cfg


def _validate(cfg: VisionConfig) -> None:
    if not 0.0 <= cfg.min_confidence <= 1.0:
        raise ValueError("min_confidence must be within [0,1]")
    if cfg.min_bone_px < 0.0:
        raise ValueError("min_bone_px must be >= 0")
    if cfg.max_gap_ms <= 0.0 or cfg.edge_tolerance_ms < 0.0:
        raise ValueError("max_gap_ms must be > 0 and edge_tolerance_ms >= 0")
    if cfg.hysteresis_deg <= 0.0 or cfg.hysteresis_wrist_ratio <= 0.0:
        raise ValueError("hysteresis thresholds must be > 0")
    if cfg.min_visible_frames < 3:
        raise ValueError("min_visible_frames must be >= 3")
    if not 0.0 < cfg.min_rom_coverage <= 1.0:
        raise ValueError("min_rom_coverage must be within (0,1]")
    if cfg.min_visible_excursion_deg <= 0.0 or cfg.min_visible_excursion_ratio <= 0.0:
        raise ValueError("min_visible_excursion thresholds must be > 0")
    if cfg.smoothing_samples < 1:
        raise ValueError("smoothing_samples must be >= 1")


@lru_cache(maxsize=1)
def _load_cached(path_text: str, mtime_ns: int) -> VisionConfig:
    data = json.loads(Path(path_text).read_text(encoding="utf-8"))
    return config_from_mapping(data)


def load_config(path: str | Path | None = None) -> VisionConfig:
    """Load the versioned A13 config; a missing default file falls back to defaults."""

    target = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if path is None and not target.exists():
        return VisionConfig()
    resolved = target.resolve()
    if not resolved.exists():
        raise ValueError(f"A13 config not found: {target}")
    return _load_cached(str(resolved), resolved.stat().st_mtime_ns)


def config_to_dict(cfg: VisionConfig | None = None) -> dict[str, Any]:
    cfg = cfg or VisionConfig()
    return {"config_version": CONFIG_VERSION, "values": {f.name: getattr(cfg, f.name) for f in fields(cfg)}}


__all__ = [
    "MODULE_VERSION",
    "CONFIG_VERSION",
    "ALGORITHM_VERSION",
    "SCHEMA_VERSION",
    "DEFAULT_CONFIG_PATH",
    "VisionConfig",
    "config_from_mapping",
    "load_config",
    "config_to_dict",
]
