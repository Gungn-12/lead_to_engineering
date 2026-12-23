"""Versioned A07 parameters for phase EMG spectrum/envelope (batch 5).

Every value that is not fixed by the frozen v0.4 design or by
``contracts/v1/mdf_profiles.json`` is an explicit A07 proposal.  The matching
JSON snapshot lives at ``configs/A07/emg_features.v1.json``; tests check that
the snapshot and these code defaults stay aligned.

Nothing in this module or in the A07 predictors reads plan labels, exercise
names, file paths or future samples.
"""

from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, fields, replace
from pathlib import Path
from typing import Any, Mapping

MODULE_VERSION = "A07-B5-R1"
CONTRACT_VERSION = "1.0.0"
CONFIG_VERSION = "A07-CFG-B5-R1"
FEATURE_VERSION = "1.0.0+a07-phase-emg"
WHOLE_SESSION_FEATURE_VERSION = "a07.whole_rep_emg.v1.0.0"
ALGORITHM_VERSION = "welch_v04"

# Algorithms/profiles defined by contracts/v1/mdf_profiles.json.  These three
# ids are NOT interchangeable.
PROFILE_HISTORY = "history_bin256"
PROFILE_APP_LEGACY = "app_legacy"
PROFILE_WELCH = "welch_v04"
MDF_PROFILES = (PROFILE_HISTORY, PROFILE_APP_LEGACY, PROFILE_WELCH)

# Read-only upstream fingerprints consulted while writing this module.  Stored
# verbatim so a handoff can be traced to the exact upstream files.
UPSTREAM_FINGERPRINTS = {
    "contracts/v1/mdf_profiles.json": "9299ade24c20f0b9581e20611191fe190412fd565b679a02de8c1c27342f7d71",
    "contracts/v1/INTERFACES.md": "cb114e0f801e0cdbc5b241fb6568e0f03cae5d51fb9e75dedf412103f3134246",
    "工程文档/1. 软件部分/SmartMuscle-source/assets/studio/filters.js": "b68ac1ffcd597cca023dc4d8390e865dd6ff3cf89f57c97074045c4f59f8d3b4",
    "工程文档/1. 软件部分/SmartMuscle-source/assets/studio/engine.js": "0736fa3df1a181133c3a2b1504a0babf528967b6135d6520cd8d733bb669d002",
    "06_算法研究与复算/复算信号特征增益.py": "4b3303d393c5f317cd5b2fa24f0d59dd7962ce46e27a69f82f265c9467604027",
    "smartmuscle/classification/specs.py": "762d950e1e2de59ac326cf89d7227e52c3d7b01e3cf1eba2158a798f1544e1ee",
}

# Envelope hop proposal.  The frozen text only says "50 ms sliding RMS
# envelope"; the hop is an A07 assumption recorded as unvalidated.
FIRST_EXPOSURE_ENVELOPE_HOP_SAMPLES = 5
FIRST_EXPOSURE_WARMUP_SAMPLES = 125


@dataclass(frozen=True)
class EmgFeatureConfig:
    """Immutable A07 parameter set (all times in session milliseconds)."""

    config_version: str = CONFIG_VERSION
    sampling_rate_hz: float = 500.0
    sample_period_ms: float = 2.0
    # filters.js defaults: notch=50 first, then the 500 Hz band SOS.
    filter_notch: str = "50"
    filter_initial_state: str = "zeros"
    warmup_samples: int = FIRST_EXPOSURE_WARMUP_SAMPLES
    envelope_window_samples: int = 25
    envelope_hop_samples: int = FIRST_EXPOSURE_ENVELOPE_HOP_SAMPLES
    envelope_energy_floor_uv2: float = 1e-12
    envelope_rest_sigma_k: float = 3.0
    envelope_peak_fraction: float = 0.20
    top_fraction: float = 0.10
    decay_fraction: float = 0.50
    welch_window_samples: int = 256
    welch_step_samples: int = 128
    welch_overlap_samples: int = 128
    welch_band_hz: tuple[float, float] = (20.0, 210.0)
    welch_band_edges_hz: tuple[float, float, float, float] = (20.0, 60.0, 120.0, 210.0)
    welch_power_floor_uv2: float = 1e-12
    wavelet_name: str = "db4"
    wavelet_max_level: int = 4
    wavelet_boundary_extension: str = "periodic"
    wavelet_trim_coefficients: int = 7  # L - 1 for db4 (L == 8)
    trend_min_points: int = 3
    trend_low_band: str = "20_60"
    default_phase_branch: str = "filtered"
    whole_session_branch: str = "raw"

    def __post_init__(self) -> None:
        if self.sampling_rate_hz != 500.0:
            raise ValueError("A07 native EMG sampling_rate_hz is frozen at 500.0")
        if self.sample_period_ms != 2.0:
            raise ValueError("A07 native EMG sample_period_ms is frozen at 2.0")
        if self.filter_notch not in {"off", "50", "60"}:
            raise ValueError("filter_notch must be 'off', '50' or '60'")
        if self.filter_initial_state != "zeros":
            raise ValueError("only the documented zero initial SOS state is supported")
        if self.envelope_window_samples != 25:
            raise ValueError("the frozen envelope is a 25-point RMS envelope")
        if self.envelope_hop_samples < 1 or self.envelope_hop_samples > self.envelope_window_samples:
            raise ValueError("envelope_hop_samples must lie in 1..envelope_window_samples")
        if not (0.0 < self.top_fraction <= 1.0):
            raise ValueError("top_fraction must lie in (0, 1]")
        if self.welch_window_samples != 256 or self.welch_step_samples != 128:
            raise ValueError("welch_v04 fixes a 256-point window and 128-sample step")
        if self.welch_overlap_samples != self.welch_window_samples - self.welch_step_samples:
            raise ValueError("welch overlap must equal window - step")
        if tuple(self.welch_band_hz) != (20.0, 210.0):
            raise ValueError("welch_v04 band is frozen at 20-210 Hz")
        if tuple(self.welch_band_edges_hz) != (20.0, 60.0, 120.0, 210.0):
            raise ValueError("welch_v04 band edges are frozen at 20/60/120/210 Hz")
        if self.wavelet_name != "db4":
            raise ValueError("the only implemented optional wavelet is db4")
        if not (1 <= self.wavelet_max_level <= 6):
            raise ValueError("wavelet_max_level must lie in 1..6")
        if self.wavelet_boundary_extension != "periodic":
            raise ValueError("the only implemented boundary extension is periodic")
        if self.wavelet_trim_coefficients != 7:
            raise ValueError("db4 (L=8) boundary trim is L-1 = 7 coefficients")
        if self.trend_min_points < 2:
            raise ValueError("trend_min_points must be >= 2")
        if self.default_phase_branch not in {"raw", "filtered"}:
            raise ValueError("default_phase_branch must be raw or filtered")
        if self.whole_session_branch not in {"raw", "filtered"}:
            raise ValueError("whole_session_branch must be raw or filtered")

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        for key in ("welch_band_hz", "welch_band_edges_hz"):
            data[key] = list(data[key])
        return data

    def with_values(self, **changes: Any) -> "EmgFeatureConfig":
        return replace(self, **changes)


DEFAULT_CONFIG = EmgFeatureConfig()

# The names of the arguments accepted by ``load_config``; kept explicit so a
# typo in a JSON snapshot is rejected rather than silently ignored.
_PARAMETER_NAMES = {f.name for f in fields(EmgFeatureConfig)}


def config_from_mapping(data: Mapping[str, Any]) -> EmgFeatureConfig:
    """Build a validated config from a JSON-style mapping."""

    if not isinstance(data, Mapping):
        raise TypeError("config mapping must be a mapping")
    params = data.get("parameters", data)
    if not isinstance(params, Mapping):
        raise TypeError("config parameters must be a mapping")
    values: dict[str, Any] = {}
    for key, value in params.items():
        if key not in _PARAMETER_NAMES:
            raise ValueError(f"unknown A07 config parameter: {key!r}")
        if key in {"welch_band_hz", "welch_band_edges_hz"}:
            value = tuple(float(item) for item in value)
        if key in {"sampling_rate_hz", "sample_period_ms", "envelope_energy_floor_uv2",
                   "envelope_rest_sigma_k", "envelope_peak_fraction", "top_fraction",
                   "decay_fraction", "welch_power_floor_uv2"}:
            value = float(value)
        if key in {"warmup_samples", "envelope_window_samples", "envelope_hop_samples",
                   "welch_window_samples", "welch_step_samples", "welch_overlap_samples",
                   "wavelet_max_level", "wavelet_trim_coefficients", "trend_min_points"}:
            value = int(value)
        values[key] = value
    return EmgFeatureConfig(**values)


def load_config(path: str | Path | None = None) -> EmgFeatureConfig:
    """Read the versioned snapshot (default ``configs/A07/emg_features.v1.json``)."""

    if path is None:
        path = Path(__file__).resolve().parents[2] / "configs" / "A07" / "emg_features.v1.json"
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    cfg = config_from_mapping(data)
    if cfg.config_version != CONFIG_VERSION:
        raise ValueError(f"config snapshot version {cfg.config_version!r} != {CONFIG_VERSION!r}")
    return cfg


def _finite(value: Any) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError):
        return False


__all__ = [
    "ALGORITHM_VERSION",
    "CONFIG_VERSION",
    "CONTRACT_VERSION",
    "DEFAULT_CONFIG",
    "EmgFeatureConfig",
    "FEATURE_VERSION",
    "MDF_PROFILES",
    "MODULE_VERSION",
    "PROFILE_APP_LEGACY",
    "PROFILE_HISTORY",
    "PROFILE_WELCH",
    "UPSTREAM_FINGERPRINTS",
    "WHOLE_SESSION_FEATURE_VERSION",
    "config_from_mapping",
    "load_config",
]
