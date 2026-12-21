"""A14 versioned, explicitly uncalibrated configuration.

Every numeric threshold is a project proposal with a unit and validation
status (``example_not_frozen``).  Nothing here is a frozen clinical or
deployment threshold.  ``PerformanceConfig()`` and
``configs/A14/performance.v1.json`` carry the same values; a unit test
enforces that they do not drift apart.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

MODULE_VERSION = "A14-B6-R1"
ALGORITHM_VERSION = "A14-B6-R1"
CONFIG_VERSION = "A14-CFG-B6-R1"
SCHEMA_VERSION = "1.0.0"
CONTRACT_VERSION = "1.0.0"

DEFAULT_CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "configs" / "A14" / "performance.v1.json"
)


@dataclass(frozen=True)
class PerformanceConfig:
    """Proposed A14 parameters (all ``example_not_frozen``)."""

    # Standard gravity (m/s^2), exact conventional value used by the task book.
    gravity_m_s2: float = 9.80665
    # |v_ref| below this is a degenerate denominator -> invalid_ref_velocity.
    velocity_epsilon_mps: float = 0.02
    # Minimum covered fraction of the concentric phase for a mean velocity.
    min_velocity_coverage: float = 0.8
    # Consecutive valid samples farther apart than this start a new segment.
    max_velocity_gap_ms: float = 250.0
    # Fractions of the concentric phase excluded at start and end for the
    # deceleration search ("mid-window", natural start/stop excluded).
    exclusion_start_fraction: float = 0.15
    exclusion_end_fraction: float = 0.15
    # A "high external gravity moment" interval is where M_ext >= this
    # fraction of the maximum M_ext in the concentric phase.
    high_moment_fraction: float = 0.8
    # Minimum duration of such a high interval.
    min_high_moment_duration_ms: float = 60.0
    # Sustained deceleration: speed falls by at least this fraction of its
    # local peak and the peak -> nadir duration is at least the next value.
    deceleration_speed_drop_fraction: float = 0.3
    deceleration_min_duration_ms: float = 80.0
    # Centered moving-average width (samples) applied to the speed signal.
    deceleration_smoothing_samples: int = 3
    # An EMG activity peak interval is where the envelope is at least this
    # fraction of its maximum inside the concentric phase.
    emg_activity_fraction: float = 0.5
    emg_min_duration_ms: float = 50.0
    # Fatigue-candidate gate: signed velocity loss must be at least this
    # value in percent (positive = slower than the reference).
    fatigue_candidate_min_velocity_loss_pct: float = 5.0
    # Denominator guard for percentage deviations from a zero target phase.
    zero_duration_epsilon_ms: float = 1e-9


_FIELD_TYPES: dict[str, type] = {
    field.name: type(getattr(PerformanceConfig(), field.name)) for field in fields(PerformanceConfig)
}


def _coerce(name: str, value: Any) -> Any:
    target = _FIELD_TYPES[name]
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"A14 config field {name!r} must be a finite number")
    if target is int:
        if float(value) != int(value):
            raise ValueError(f"A14 config field {name!r} must be an integer")
        return int(value)
    result = float(value)
    if result != result or result in (float("inf"), float("-inf")):
        raise ValueError(f"A14 config field {name!r} must be finite")
    return result


def _validate(cfg: PerformanceConfig) -> None:
    if cfg.gravity_m_s2 <= 0.0:
        raise ValueError("gravity_m_s2 must be > 0")
    if cfg.velocity_epsilon_mps <= 0.0:
        raise ValueError("velocity_epsilon_mps must be > 0")
    if not 0.0 < cfg.min_velocity_coverage <= 1.0:
        raise ValueError("min_velocity_coverage must be within (0,1]")
    if cfg.max_velocity_gap_ms <= 0.0:
        raise ValueError("max_velocity_gap_ms must be > 0")
    if not 0.0 <= cfg.exclusion_start_fraction < 0.5:
        raise ValueError("exclusion_start_fraction must be within [0,0.5)")
    if not 0.0 <= cfg.exclusion_end_fraction < 0.5:
        raise ValueError("exclusion_end_fraction must be within [0,0.5)")
    if cfg.exclusion_start_fraction + cfg.exclusion_end_fraction >= 1.0:
        raise ValueError("excluded fractions must leave a non-empty mid-window")
    if not 0.0 < cfg.high_moment_fraction <= 1.0:
        raise ValueError("high_moment_fraction must be within (0,1]")
    if cfg.min_high_moment_duration_ms < 0.0:
        raise ValueError("min_high_moment_duration_ms must be >= 0")
    if not 0.0 < cfg.deceleration_speed_drop_fraction <= 1.0:
        raise ValueError("deceleration_speed_drop_fraction must be within (0,1]")
    if cfg.deceleration_min_duration_ms < 0.0:
        raise ValueError("deceleration_min_duration_ms must be >= 0")
    if cfg.deceleration_smoothing_samples < 1:
        raise ValueError("deceleration_smoothing_samples must be >= 1")
    if not 0.0 < cfg.emg_activity_fraction <= 1.0:
        raise ValueError("emg_activity_fraction must be within (0,1]")
    if cfg.emg_min_duration_ms < 0.0:
        raise ValueError("emg_min_duration_ms must be >= 0")
    if cfg.fatigue_candidate_min_velocity_loss_pct < 0.0:
        raise ValueError("fatigue_candidate_min_velocity_loss_pct must be >= 0")
    if cfg.zero_duration_epsilon_ms <= 0.0:
        raise ValueError("zero_duration_epsilon_ms must be > 0")


def config_from_mapping(data: Mapping[str, Any]) -> PerformanceConfig:
    """Build a config from either the JSON file mapping or a flat values dict."""

    if not isinstance(data, Mapping):
        raise ValueError("A14 config must be a mapping")
    values = data.get("values") if isinstance(data.get("values"), Mapping) else data
    known = set(_FIELD_TYPES)
    unknown = set(values) - known
    if unknown:
        raise ValueError(f"unknown A14 config fields: {sorted(unknown)}")
    kwargs = {name: _coerce(name, values[name]) for name in values}
    cfg = PerformanceConfig(**kwargs)
    _validate(cfg)
    return cfg


@lru_cache(maxsize=1)
def _load_cached(path_text: str, mtime_ns: int) -> PerformanceConfig:
    data = json.loads(Path(path_text).read_text(encoding="utf-8"))
    return config_from_mapping(data)


def load_config(path: str | Path | None = None) -> PerformanceConfig:
    """Load the versioned A14 config; a missing default file falls back to defaults."""

    target = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    if path is None and not target.exists():
        return PerformanceConfig()
    resolved = target.resolve()
    if not resolved.exists():
        raise ValueError(f"A14 config not found: {target}")
    return _load_cached(str(resolved), resolved.stat().st_mtime_ns)


def config_to_dict(cfg: PerformanceConfig | None = None) -> dict[str, Any]:
    cfg = cfg or PerformanceConfig()
    return {
        "config_version": CONFIG_VERSION,
        "values": {f.name: getattr(cfg, f.name) for f in fields(cfg)},
    }


__all__ = [
    "ALGORITHM_VERSION",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG_PATH",
    "MODULE_VERSION",
    "PerformanceConfig",
    "SCHEMA_VERSION",
    "config_from_mapping",
    "config_to_dict",
    "load_config",
]
