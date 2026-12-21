"""Versioned A15 configuration and explicit pairing limits.

The shipped values are proposals, not empirically frozen thresholds.  Every
threshold is read from ``configs/A15/coordination.v1.json`` (or explicitly
overridden through ``limits``); prediction code contains no hidden tuning
constants.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Mapping

from .errors import CoordinationInputError

CONFIG_PATH = (
    Path(__file__).resolve().parents[2] / "configs" / "A15" / "coordination.v1.json"
)
_PARAMETER_NAMES = (
    "max_time_diff_ms",
    "min_overlap_iou",
    "time_cost_weight",
    "overlap_cost_weight",
    "max_match_cost",
    "skip_left_cost",
    "skip_right_cost",
    "ambiguity_margin",
    "t3_wait_ms",
    "alternating_max_overlap_ms",
)
_CONTEXT_NAMES = ("session_id", "set_id", "clock_group_id")


@dataclass(frozen=True)
class PairingLimits:
    """Resolved numeric limits for one pairing call.

    Times are session-timeline milliseconds.  Costs are dimensionless.  The
    three optional context fields are additional caller assertions: when set,
    every input must carry the same value or the result is blocked (never
    silently paired across sessions/sets/clock domains).
    """

    algorithm_version: str
    config_version: str
    max_time_diff_ms: float
    min_overlap_iou: float
    time_cost_weight: float
    overlap_cost_weight: float
    max_match_cost: float
    skip_left_cost: float
    skip_right_cost: float
    ambiguity_margin: float
    t3_wait_ms: float
    alternating_max_overlap_ms: float
    session_id: str | None = None
    set_id: str | None = None
    clock_group_id: str | None = None

    def numeric_dict(self) -> dict[str, float]:
        return {name: float(getattr(self, name)) for name in _PARAMETER_NAMES}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def read_config(path: Path | str | None = None) -> dict[str, Any]:
    """Read the versioned JSON config from this workspace (local file only)."""

    target = Path(path) if path is not None else CONFIG_PATH
    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise CoordinationInputError(
            f"cannot read A15 config {target}: {exc}", code="config_unavailable"
        ) from exc
    if (
        not isinstance(data, Mapping)
        or data.get("schema") != "smartmuscle.a15.config.v1"
    ):
        raise CoordinationInputError(
            "unsupported A15 config schema", code="config_schema"
        )
    return dict(data)


def _number(value: Any, name: str) -> float:
    candidate = (
        value.get("value") if isinstance(value, Mapping) and "value" in value else value
    )
    if isinstance(candidate, bool) or not isinstance(candidate, (int, float)):
        raise CoordinationInputError(
            f"{name} must be a finite number", code="invalid_limit"
        )
    result = float(candidate)
    if not math.isfinite(result):
        raise CoordinationInputError(f"{name} must be finite", code="invalid_limit")
    return result


def resolve_limits(
    limits: Mapping[str, Any] | PairingLimits | None = None,
    *,
    config_path: Path | str | None = None,
) -> PairingLimits:
    """Load config defaults and apply an explicit, validated limits override.

    ``limits=None`` reads the versioned proposal.  Mapping keys must be known;
    silently ignoring an unknown threshold would risk an unintended looser
    pairing rule.
    """

    if isinstance(limits, PairingLimits):
        return limits
    config = read_config(config_path)
    params = config.get("pairing")
    if not isinstance(params, Mapping):
        raise CoordinationInputError(
            "A15 config has no pairing block", code="config_schema"
        )
    values = {name: _number(params.get(name), name) for name in _PARAMETER_NAMES}
    context: dict[str, str | None] = {name: None for name in _CONTEXT_NAMES}
    if limits is not None:
        if not isinstance(limits, Mapping):
            raise CoordinationInputError(
                "limits must be a mapping or PairingLimits", code="invalid_limit"
            )
        for key, value in limits.items():
            if key in values:
                values[key] = _number(value, key)
            elif key in context:
                if value is not None and (not isinstance(value, str) or not value):
                    raise CoordinationInputError(
                        f"{key} must be a non-empty string", code="invalid_limit"
                    )
                context[key] = value
            else:
                raise CoordinationInputError(
                    f"unknown A15 limit: {key}", code="unknown_limit"
                )
    # Hard structural validity.  Zero is allowed only where mathematically
    # meaningful (zero ambiguity margin and zero overlap tolerance).
    positive = (
        "max_time_diff_ms",
        "time_cost_weight",
        "overlap_cost_weight",
        "max_match_cost",
        "skip_left_cost",
        "skip_right_cost",
        "t3_wait_ms",
    )
    for name in positive:
        if values[name] <= 0.0:
            raise CoordinationInputError(f"{name} must be > 0", code="invalid_limit")
    for name in ("min_overlap_iou", "ambiguity_margin", "alternating_max_overlap_ms"):
        if values[name] < 0.0:
            raise CoordinationInputError(f"{name} must be >= 0", code="invalid_limit")
    if values["min_overlap_iou"] > 1.0:
        raise CoordinationInputError(
            "min_overlap_iou must be in [0, 1]", code="invalid_limit"
        )
    if values["max_match_cost"] > 1.0:
        # Match cost is [0, 1] for normalized weights.  Reject nonsensical
        # overrides instead of letting them silently loosen all bounds.
        raise CoordinationInputError(
            "max_match_cost must be in (0, 1]", code="invalid_limit"
        )
    return PairingLimits(
        algorithm_version=str(config["algorithm_version"]),
        config_version=str(config["config_version"]),
        **values,
        **context,
    )


def parameter_provenance() -> dict[str, dict[str, Any]]:
    """Public evidence helper: return config value/source/validation status."""

    config = read_config()
    return {name: dict(config["pairing"][name]) for name in _PARAMETER_NAMES}
