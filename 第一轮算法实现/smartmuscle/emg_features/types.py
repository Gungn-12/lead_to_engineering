"""JSON-safe value types returned by the A07 EMG feature reference module."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field, is_dataclass
from typing import Any, Mapping


def jsonable(value: Any) -> Any:
    """Recursively turn dataclasses / numpy scalars / tuples into JSON types."""

    if isinstance(value, Mapping):
        return {str(key): jsonable(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [jsonable(item) for item in value]
    if is_dataclass(value):
        return jsonable(asdict(value))
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            return value.item()
        except Exception:  # pragma: no cover - defensive, e.g. exotic scalar
            return value
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value


def finite_or_none(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


# Metric keys emitted for a phase result.  Each value is a contract-friendly
# ``Metric``-shaped mapping with the five minimum fields plus status/reason.
PHASE_METRIC_UNITS: dict[str, str] = {
    "rms_uv": "uV",
    "mav_uv": "uV",
    "peak_envelope_uv": "uV",
    "duration_ms": "ms",
    "active_duration_ms": "ms",
    "active_ratio": "1",
    "top10_energy_ratio": "1",
    "cog_ms": "ms",
    "cog_pct": "%",
    "decay50_ms": "ms",
    "mdf_hz": "Hz",
    "band_20_60_ratio": "1",
    "band_60_120_ratio": "1",
    "band_120_210_ratio": "1",
    "coverage_fraction": "1",
    "n_samples": "count",
    "n_windows": "count",
    "n_envelope_windows": "count",
    "top10_count": "count",
    "threshold_uv": "uV",
    "peak_time_ms": "ms",
}

WAVELET_METRIC_KEYS = tuple(f"wavelet_d{level}_ratio" for level in range(1, 5))


@dataclass(frozen=True)
class Metric:
    """One nullable, versioned metric value (session milliseconds for time)."""

    value: float | None
    unit: str
    quality: float
    status: str
    reason: str | None
    source_ids: tuple[str, ...]
    version: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "value": self.value,
            "unit": self.unit,
            "quality": float(self.quality),
            "status": self.status,
            "reason": self.reason,
            "source_ids": list(self.source_ids),
            "version": self.version,
        }

    @classmethod
    def missing(
        cls,
        *,
        unit: str,
        version: str,
        source_ids: tuple[str, ...],
        status: str = "unavailable",
        reason: str = "unavailable",
        quality: float = 0.0,
    ) -> "Metric":
        return cls(None, unit, quality, status, reason, tuple(source_ids), version)


@dataclass(frozen=True)
class EnvelopeSeries:
    """25-point RMS envelope on the native grid, with physical session times.

    ``start_ms``/``end_ms`` delimit the half-open 50 ms sample window,
    ``time_ms`` is its midpoint (used by the energy time centre of gravity).
    """

    value_uv: tuple[float, ...]
    time_ms: tuple[float, ...]
    window_start_ms: tuple[float, ...]
    window_end_ms: tuple[float, ...]
    valid: tuple[bool, ...]
    window_samples: int = 25
    hop_samples: int = 5
    window_ms: float = 50.0
    hop_ms: float = 10.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "value_uv": list(self.value_uv),
            "time_ms": list(self.time_ms),
            "window_start_ms": list(self.window_start_ms),
            "window_end_ms": list(self.window_end_ms),
            "valid": list(self.valid),
            "window_samples": int(self.window_samples),
            "hop_samples": int(self.hop_samples),
            "window_ms": float(self.window_ms),
            "hop_ms": float(self.hop_ms),
            "time_definition": "midpoint of the 50 ms half-open RMS window, session ms",
        }


@dataclass(frozen=True)
class SpectrumResult:
    """Welch / history_bin256 / app_legacy spectrum computation result."""

    profile: str
    status: str
    reason: str | None
    sampling_rate_hz: float
    window_type: str
    window_samples: int
    overlap_samples: int
    n_samples: int
    n_windows: int
    window_start_samples: tuple[int, ...]
    window_start_ms: tuple[float, ...] | None
    freq_hz: tuple[float, ...]
    psd_uv2_per_hz: tuple[float, ...]
    mdf_hz: float | None
    mnf_hz: float | None
    total_band_power_uv2: float | None
    band_powers_uv2: Mapping[str, float | None]
    band_ratios: Mapping[str, float | None]
    integration_grid_hz: tuple[float, ...] | None
    cumulative_band_power_uv2: tuple[float, ...] | None
    band_hz: tuple[float, float]
    interpolation_endpoints_hz: tuple[float, ...] | None
    frequency_resolution_hz: float | None
    algorithm_version: str
    scope: str | None = None
    branch: str | None = None
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class QualityGate:
    """Normalised view of the caller-supplied A05-style quality evidence."""

    gate: str  # clean | contaminated | unavailable | not_assessed
    status: str
    quality: float
    reason: str | None
    source: str | None
    matched_windows: tuple[tuple[float, float], ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "gate": self.gate,
            "status": self.status,
            "quality": float(self.quality),
            "reason": self.reason,
            "source": self.source,
            "matched_windows": [list(item) for item in self.matched_windows],
        }


@dataclass(frozen=True)
class PhaseFeatureResult:
    """Full result of :func:`smartmuscle.emg_features.phase_features`."""

    status: str
    reason: str | None
    session_id: str | None
    set_id: str | None
    rep_id: str | None
    phase_id: str | None
    phase_type: str
    phase_status: str | None
    phase_reason: str | None
    start_ms: float
    end_ms: float
    duration_ms: float
    branch: str
    mdf_profile: str
    feature_version: str
    module_version: str
    quality: float
    source_ids: tuple[str, ...]
    coverage_fraction: float | None
    metrics: Mapping[str, Metric]
    envelope: Mapping[str, Any] | None
    spectrum: Mapping[str, Any] | None
    wavelet: Mapping[str, Any] | None
    diagnostics: Mapping[str, Any]

    def metric(self, name: str) -> Metric:
        return self.metrics[name]

    def value(self, name: str) -> float | None:
        return self.metrics[name].value

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class SenSlope:
    """Theil-Sen robust slope/intercept for one scalar series."""

    key: str
    unit: str
    slope: float | None
    intercept: float | None
    n: int
    n_pairs: int
    status: str
    reason: str | None

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class PhaseTrend:
    """One same-group, same-phase trend (never mixed with velocity)."""

    session_id: str | None
    set_id: str | None
    phase_type: str
    condition: str | None
    n_total: int
    n_used: int
    n_excluded: int
    excluded: Mapping[str, int]
    status: str
    reason: str | None
    mdf: SenSlope
    low_band_ratio: SenSlope
    wavelet: Mapping[str, SenSlope] = field(default_factory=dict)
    used_rep_ids: tuple[str, ...] = ()
    x_definition: str = "rep_order"

    def to_dict(self) -> dict[str, Any]:
        return {
            "session_id": self.session_id,
            "set_id": self.set_id,
            "phase_type": self.phase_type,
            "condition": self.condition,
            "n_total": self.n_total,
            "n_used": self.n_used,
            "n_excluded": self.n_excluded,
            "excluded": dict(self.excluded),
            "status": self.status,
            "reason": self.reason,
            "mdf": self.mdf.to_dict(),
            "low_band_ratio": self.low_band_ratio.to_dict(),
            "wavelet": {key: value.to_dict() for key, value in self.wavelet.items()},
            "used_rep_ids": list(self.used_rep_ids),
            "x_definition": self.x_definition,
        }


__all__ = [
    "EnvelopeSeries",
    "Metric",
    "PHASE_METRIC_UNITS",
    "PhaseFeatureResult",
    "PhaseTrend",
    "QualityGate",
    "SenSlope",
    "SpectrumResult",
    "WAVELET_METRIC_KEYS",
    "finite_or_none",
    "jsonable",
]
