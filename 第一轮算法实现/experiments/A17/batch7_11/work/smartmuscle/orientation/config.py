"""A06 versioned configuration (engineering defaults, **not** independently frozen).

Every number here is an example default with a documented source.  None of
the thresholds was tuned on an independent re-wear / real-device dataset.
Changing them means a new ``configs/A06/orientation.v1.json`` version, not a
code edit inside a prediction function.

Units
-----
* ``*_ms``      session-timeline milliseconds
* ``*_hz``      Hz
* ``*_deg``     degrees
* ``*_s``       seconds
* ``gravity_m_s2`` m/s^2
* magnetic norms microtesla (µT)
* ``axis_epsilon`` is a dimensionless quaternion-vector norm threshold
"""

from __future__ import annotations

import copy
import json
import math
from pathlib import Path
from typing import Any, Mapping

CONFIG_VERSION = "A06-CFG-B5-R1"
ALGORITHM_VERSION = "A06-B5-R1"
CONTRACT_VERSION = "1.0.0"

DEFAULT_CONFIG: dict[str, Any] = {
    "algorithm_version": ALGORITHM_VERSION,
    "config_version": CONFIG_VERSION,
    "contract_version": CONTRACT_VERSION,
    "status": "example_default_unfrozen",
    "source": (
        "任务书 v0.4 §3.3/第 4 节 + A06 工程默认值；陀螺/加速度/磁场单位为 "
        "SMB1 原生物理量 (rad/s, m/s^2, uT, 100 Hz)。未经真机或独立实测冻结。"
    ),
    "timing": {
        "sample_rate_hz": 100.0,
        "sample_period_ms": 10.0,
        "max_gap_ms": 50.0,
        "warmup_samples": 20,
        "warmup_ms": 200.0,
        "max_history_samples": 20000,
    },
    "geometry": {
        "gravity_m_s2": 9.80665,
        "body_upper_arm_axis": [0.0, 0.0, 1.0],
        "min_rotation_angle_deg": 5.0,
        "axis_epsilon": 0.001,
        "min_samples_per_rep": 4,
        "min_coverage": 0.5,
    },
    "gravity_reference": {
        "lowpass_tau_s": 0.5,
        "warmup_ms": 200.0,
        "magnitude_tolerance_frac": 0.2,
        "min_magnitude_m_s2": 0.5,
    },
    "magnetic": {
        "norm_min_uT": 10.0,
        "norm_max_uT": 100.0,
        "norm_rel_threshold": 0.15,
        "norm_tau_s": 3.0,
        "reacquire_samples": 5,
    },
    "review": {
        "min_quality": 0.5,
        "min_coverage": 0.5,
        "min_rotation_angle_deg": 5.0,
        "min_peak_tilt_deg": 5.0,
        "reviewable_classes": ["bench", "shoulder_press"],
    },
}

CONFIG_PATH_RELATIVE = "configs/A06/orientation.v1.json"


def _deep_merge(base: Mapping[str, Any], override: Mapping[str, Any]) -> dict[str, Any]:
    merged: dict[str, Any] = copy.deepcopy(dict(base))
    for key, value in override.items():
        if isinstance(value, Mapping) and isinstance(merged.get(key), Mapping):
            merged[key] = _deep_merge(merged[key], value)
        else:
            merged[key] = copy.deepcopy(value)
    return merged


def default_config() -> dict[str, Any]:
    """Deep copy of :data:`DEFAULT_CONFIG` (safe for the caller to mutate)."""

    return copy.deepcopy(DEFAULT_CONFIG)


def merge_config(base: Mapping[str, Any] | None = None, **overrides: Any) -> dict[str, Any]:
    """Apply ``section__key=value`` and/or ``mapping={...}`` overrides."""

    resolved: dict[str, Any] = default_config() if base is None else copy.deepcopy(dict(base))
    for dotted, value in overrides.items():
        if dotted == "mapping" and isinstance(value, Mapping):
            resolved = _deep_merge(resolved, value)
            continue
        path = dotted.split("__")
        target: dict[str, Any] = resolved
        for part in path[:-1]:
            nxt = target.get(part)
            if not isinstance(nxt, dict):
                nxt = {}
                target[part] = nxt
            target = nxt
        target[path[-1]] = copy.deepcopy(value)
    return resolved


def _require_number(cfg: Mapping[str, Any], section: str, key: str, *, positive: bool = True) -> float:
    from .errors import OrientationInputError

    value = cfg.get(section, {}).get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise OrientationInputError(f"config {section}.{key} must be a finite number", code="invalid_config")
    if positive and float(value) <= 0:
        raise OrientationInputError(f"config {section}.{key} must be > 0", code="invalid_config")
    return float(value)


def resolve_config(config: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """Return a fully populated, validated config copy.

    ``None`` means :data:`DEFAULT_CONFIG`.  Mappings are deep-merged over the
    defaults.  Raises :class:`OrientationInputError` with code
    ``invalid_config`` on malformed numeric values.
    """

    from .errors import OrientationInputError

    if config is None:
        resolved = default_config()
    elif isinstance(config, Mapping):
        resolved = _deep_merge(DEFAULT_CONFIG, config)
    else:
        raise OrientationInputError("config must be a mapping or None", code="invalid_config")

    _require_number(resolved, "timing", "sample_rate_hz")
    _require_number(resolved, "timing", "sample_period_ms")
    _require_number(resolved, "timing", "max_gap_ms")
    _require_number(resolved, "timing", "warmup_ms")
    _require_number(resolved, "timing", "max_history_samples")
    ws = resolved["timing"].get("warmup_samples")
    if isinstance(ws, bool) or not isinstance(ws, int) or ws < 1:
        raise OrientationInputError("config timing.warmup_samples must be int >= 1", code="invalid_config")
    _require_number(resolved, "geometry", "gravity_m_s2")
    _require_number(resolved, "geometry", "min_rotation_angle_deg")
    _require_number(resolved, "geometry", "axis_epsilon")
    _require_number(resolved, "geometry", "min_coverage")
    msp = resolved["geometry"].get("min_samples_per_rep")
    if isinstance(msp, bool) or not isinstance(msp, int) or msp < 2:
        raise OrientationInputError("config geometry.min_samples_per_rep must be int >= 2", code="invalid_config")
    axis = resolved["geometry"].get("body_upper_arm_axis")
    if (
        not isinstance(axis, (list, tuple))
        or len(axis) != 3
        or any(isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(float(x)) for x in axis)
        or sum(float(x) * float(x) for x in axis) <= 1e-12
    ):
        raise OrientationInputError(
            "config geometry.body_upper_arm_axis must be a non-zero 3-number body-frame vector", code="invalid_config"
        )
    _require_number(resolved, "gravity_reference", "lowpass_tau_s")
    _require_number(resolved, "gravity_reference", "warmup_ms")
    _require_number(resolved, "gravity_reference", "magnitude_tolerance_frac")
    _require_number(resolved, "gravity_reference", "min_magnitude_m_s2")
    _require_number(resolved, "magnetic", "norm_min_uT")
    _require_number(resolved, "magnetic", "norm_max_uT")
    _require_number(resolved, "magnetic", "norm_rel_threshold")
    _require_number(resolved, "magnetic", "norm_tau_s")
    rs = resolved["magnetic"].get("reacquire_samples")
    if isinstance(rs, bool) or not isinstance(rs, int) or rs < 1:
        raise OrientationInputError("config magnetic.reacquire_samples must be int >= 1", code="invalid_config")
    _require_number(resolved, "review", "min_quality")
    _require_number(resolved, "review", "min_coverage")
    _require_number(resolved, "review", "min_rotation_angle_deg")
    _require_number(resolved, "review", "min_peak_tilt_deg")
    classes = resolved["review"].get("reviewable_classes")
    if not isinstance(classes, (list, tuple)) or len(classes) == 0:
        raise OrientationInputError("config review.reviewable_classes must be a non-empty list", code="invalid_config")
    return resolved


def load_config(path: str | Path | None = None) -> dict[str, Any]:
    """Load ``configs/A06/orientation.v1.json`` (or ``path``) and resolve it.

    The JSON file contains a ``config`` object plus a human-readable
    ``parameter_registry``.  Missing ``path`` → the repository-relative
    default.  Raises ``OrientationInputError('config_not_found')`` if absent.
    """

    from .errors import OrientationInputError

    if path is None:
        path = Path(__file__).resolve().parents[2] / CONFIG_PATH_RELATIVE
    p = Path(path)
    if not p.is_file():
        raise OrientationInputError(f"config file not found: {p}", code="config_not_found")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise OrientationInputError(f"cannot read config: {exc}", code="invalid_config") from exc
    if isinstance(data, Mapping) and isinstance(data.get("config"), Mapping):
        return resolve_config(data["config"])
    return resolve_config(data)


__all__ = [
    "ALGORITHM_VERSION",
    "CONFIG_PATH_RELATIVE",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG",
    "default_config",
    "load_config",
    "merge_config",
    "resolve_config",
]
