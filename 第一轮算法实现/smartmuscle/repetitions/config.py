"""A09 configuration (versioned, explicit units and validation status).

Every tunable used by :mod:`smartmuscle.repetitions` lives here.  Only
``min_subsegment_ms`` has a historical source (the offline split script
``R/复算长段拆分.py``).  The remaining deployment values are examples: they are
NOT frozen by an independent experiment and must not be quoted as validated
performance parameters.

The loadable JSON twin lives at ``configs/A09/repetition_config.v1.json``.
"""

from __future__ import annotations

import json
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any, Mapping

CONFIG_VERSION = "A09-CFG-B4-R1"
MODULE_VERSION = "A09-B6-R1"
BRANCHES = ("deployment", "historical")
"""``deployment`` is the release-protected default.

``historical`` reproduces the offline rule from ``R/复算长段拆分.py`` and must
never be used as an online counting policy (it does not read calibration,
release depth or round-trip evidence).
"""

DEFAULT_CONFIG_PATH = Path("configs/A09/repetition_config.v1.json")


@dataclass(frozen=True)
class RepetitionConfig:
    """Immutable A09 parameters.

    Units: all times are session-timeline milliseconds (``ms``), half-open
    intervals.  ``branch`` is the only non-numeric parameter.
    """

    config_version: str = CONFIG_VERSION
    branch: str = "deployment"
    # Historical rule source: R/复算长段拆分.py  a+500 <= t < u <= b-500
    min_subsegment_ms: float = 500.0
    # Example only (design text says T3 is "秒级/跨次", no frozen value).
    pending_window_ms: float = 3000.0
    # Example only: allow A04 FlexEvidence.interval to differ slightly from the
    # exact FLEX gap built from adjacent FLEX activity candidates.
    evidence_interval_tolerance_ms: float = 50.0

    def __post_init__(self) -> None:
        if self.branch not in BRANCHES:
            raise ValueError(f"branch must be one of {BRANCHES}, got {self.branch!r}")
        for name in ("min_subsegment_ms", "pending_window_ms", "evidence_interval_tolerance_ms"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{name} must be a finite number in ms")
            if value < 0:
                raise ValueError(f"{name} must be >= 0 ms")
        if self.min_subsegment_ms <= 0:
            raise ValueError("min_subsegment_ms must be > 0")

    def with_branch(self, branch: str) -> "RepetitionConfig":
        return replace(self, branch=branch)

    def to_dict(self) -> dict[str, Any]:
        return {field.name: getattr(self, field.name) for field in fields(self)}


def _parameter_value(entry: Any) -> Any:
    if isinstance(entry, Mapping) and "value" in entry:
        return entry["value"]
    return entry


def config_from_mapping(payload: Mapping[str, Any]) -> RepetitionConfig:
    """Build a config from either a flat mapping or the documented JSON twin."""

    if not isinstance(payload, Mapping):
        raise ValueError("config payload must be a mapping")
    if "parameters" in payload and isinstance(payload["parameters"], Mapping):
        values = {name: _parameter_value(entry) for name, entry in payload["parameters"].items()}
        config_version = payload.get("config_version", CONFIG_VERSION)
    else:
        values = dict(payload)
        config_version = values.get("config_version", CONFIG_VERSION)
    allowed = {field.name for field in fields(RepetitionConfig)}
    unknown = set(values) - allowed
    if unknown:
        raise ValueError(f"unknown A09 config parameter(s): {sorted(unknown)}")
    values.setdefault("config_version", config_version)
    return RepetitionConfig(**values)


def load_config(path: str | Path | None = None) -> RepetitionConfig:
    """Load the versioned JSON config (default: ``configs/A09/...v1.json``)."""

    config_path = Path(path) if path is not None else DEFAULT_CONFIG_PATH
    payload = json.loads(config_path.read_text(encoding="utf-8"))
    config = config_from_mapping(payload)
    if config.config_version != payload.get("config_version", CONFIG_VERSION):
        raise ValueError("config_version mismatch between file header and parameters")
    return config
