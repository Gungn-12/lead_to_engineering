"""JSON-safe result types for A12 (onset timing + progress alignment)."""

from __future__ import annotations

import bisect
import hashlib
import json
import math
from dataclasses import asdict, dataclass, field
from typing import Any, Mapping

from .config import CONFIG_VERSION, CONTRACT_VERSION, MODULE_VERSION
from ._util import jsonable

PROGRESS_INTERPRETATION = (
    "relative progress in the personal kinematic template (0-100%); "
    "it is not a joint angle and implies no elbow-angle equivalence"
)
DIFFERENCE_INTERPRETATION = (
    "sensor-chain observation difference (session ms); "
    "not physiological electromechanical delay (EMD)"
)

DETECTION_FORMULA = (
    "threshold = max(abs_threshold, rest_median + k * 1.4826*MAD); "
    "onset = first sample (or trailing-RMS midpoint) of a sustained "
    "above-threshold run within the search window"
)


@dataclass(frozen=True)
class Detection:
    """Internal per-channel detector output before delay correction."""

    channel: str
    status: str
    reason: str | None
    observed_ms: float | None
    method: str | None
    threshold: float | None = None
    threshold_unit: str | None = None
    baseline_value: float | None = None
    baseline_sigma: float | None = None
    rest_sample_count: int = 0
    rest_window_ms: tuple[float, float] | None = None
    warmup_ms: float | None = None
    sustain_ms: float | None = None
    sustain_samples: int | None = None
    n_samples_considered: int = 0
    crossing_index: int | None = None
    n_consecutive_above: int | None = None
    sampling_rate_hz: float | None = None
    sampling_interval_ms: float | None = None
    localisation_error_ms: float | None = None
    notes: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class ChannelOnset:
    """One channel's raw + delay-corrected onset and its uncertainty parts."""

    channel: str
    status: str  # available | unavailable | pending
    reason: str | None
    observed_ms: float | None
    delay_ms: float | None
    delay_known: bool
    corrected_ms: float | None
    sampling_rate_hz: float | None
    sampling_interval_ms: float | None
    sync_uncertainty_ms: float | None
    localisation_error_ms: float | None
    uncertainty_ms: float | None
    threshold: float | None
    threshold_unit: str | None
    baseline_value: float | None
    baseline_sigma: float | None
    rest_sample_count: int
    rest_window_ms: tuple[float, float] | None
    warmup_ms: float | None
    sustain_ms: float | None
    sustain_samples: int | None
    n_samples_considered: int
    crossing_index: int | None
    n_consecutive_above: int | None
    method: str | None
    notes: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class TimeDifference:
    """``other - reference`` after known-delay correction and zero gating."""

    name: str
    reference_channel: str
    other_channel: str
    status: str  # available | partial | unavailable
    reason: str | None
    reference_observed_ms: float | None
    reference_delay_ms: float | None
    reference_corrected_ms: float | None
    other_observed_ms: float | None
    other_delay_ms: float | None
    other_corrected_ms: float | None
    difference_ms: float | None
    uncertainty_ms: float | None
    interval_lower_ms: float | None
    interval_upper_ms: float | None
    includes_zero: bool | None
    order: str  # "<other>_later" | "<other>_earlier" | uncertain | undetermined
    later_channel: str | None
    formula: str = (
        "corrected = observed - delay_ms; "
        "difference_ms = other_corrected_ms - reference_corrected_ms; "
        "interval = difference +/- uncertainty"
    )
    interpretation: str = DIFFERENCE_INTERPRETATION
    details: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class OnsetResult:
    """Result of ``estimate_onsets(native, quality, delays)``."""

    status: str  # available | partial | unavailable
    reason: str | None
    session_id: str | None
    set_id: str | None
    rep_id: str | None
    rep_start_ms: float | None
    rep_end_ms: float | None
    search_start_ms: float | None
    search_end_ms: float | None
    channels: Mapping[str, ChannelOnset]
    differences: Mapping[str, TimeDifference]
    quality: Mapping[str, Any]
    diagnostics: Mapping[str, Any]
    config_version: str = CONFIG_VERSION
    module_version: str = MODULE_VERSION
    contract_version: str = CONTRACT_VERSION
    parameters_frozen: bool = False
    unfrozen_parameters: tuple[str, ...] = ()
    interpretation: str = DIFFERENCE_INTERPRETATION

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class GarchRecursionResult:
    """Output of the fixed-parameter GARCH(1,1) variance recursion."""

    variance_uv2: tuple[float, ...]
    omega_uv2: float
    alpha: float
    beta: float
    initial_variance_uv2: float
    variance_floor_uv2: float
    floor_clip_count: int
    n_samples: int
    stability_margin: float
    likelihood_proxy: tuple[float, ...] | None = None
    paper_reproduction: bool = False
    likelihood_definition: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class GarchOnsetResult:
    """Experimental EMG onset on the explicitly-defined likelihood proxy."""

    status: str
    reason: str | None
    onset_ms: float | None
    crossing_index: int | None
    n_consecutive_above: int | None
    threshold: float | None
    sustain_samples: int | None
    warmup_samples: int
    warmup_end_ms: float | None
    sampling_rate_hz: float
    omega_uv2: float
    alpha: float
    beta: float
    initial_variance_uv2: float
    variance_floor_uv2: float
    floor_clip_count: int
    stability_margin: float
    statistic: str = "squared_standardised_residual x_t^2/sigma_t^2"
    likelihood_definition: str = (
        "Gaussian conditional negative log-likelihood proxy: "
        "0.5*(log(sigma_t^2) + x_t^2/sigma_t^2), up to a constant"
    )
    paper_reproduction: bool = False
    paper_consistency: str = "pending: the task book does not define LCH"
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


def _strictly_increasing(values: tuple[float, ...]) -> bool:
    return all(b > a for a, b in zip(values, values[1:]))


def _eval_piecewise(
    xs: tuple[float, ...], ys: tuple[float, ...], x: float, allow_extrapolation: bool
) -> float | None:
    """Linear interpolation; extrapolation only when explicitly allowed."""

    if not xs:
        return None
    if x < xs[0]:
        if not allow_extrapolation or len(xs) < 2:
            return None
        slope = (ys[1] - ys[0]) / (xs[1] - xs[0])
        return float(ys[0] + slope * (x - xs[0]))
    if x > xs[-1]:
        if not allow_extrapolation or len(xs) < 2:
            return None
        slope = (ys[-1] - ys[-2]) / (xs[-1] - xs[-2])
        return float(ys[-1] + slope * (x - xs[-1]))
    idx = bisect.bisect_right(xs, x) - 1
    if idx >= len(xs) - 1:
        return float(ys[-1])
    x0, x1 = xs[idx], xs[idx + 1]
    if x1 == x0:
        return float(ys[idx])
    w = (x - x0) / (x1 - x0)
    return float(ys[idx] + w * (ys[idx + 1] - ys[idx]))


@dataclass(frozen=True)
class ProgressTemplate:
    """Template anchor progress derived from the first three qualified reps."""

    template_id: str
    source_rep_ids: tuple[str, ...]
    phase_types: tuple[str, ...]
    anchor_names: tuple[str, ...]
    anchor_progress_pct: tuple[float, ...]
    anchor_dispersion_pct: tuple[float, ...]
    merged_anchor_names: tuple[str, ...] = ()
    removed_zero_duration_phases: tuple[str, ...] = ()
    interpretation: str = PROGRESS_INTERPRETATION

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class RepProgressMap:
    """Piecewise-linear strictly increasing time <-> template-progress map."""

    rep_id: str
    role: str  # "template" | "mapped"
    anchor_time_ms: tuple[float, ...]
    anchor_progress_pct: tuple[float, ...]
    domain_start_ms: float
    domain_end_ms: float
    phase_spans: tuple[Mapping[str, Any], ...] = ()
    strictly_increasing: bool = True
    extrapolation_policy: str = (
        "default: reject times outside [domain_start_ms, domain_end_ms]; "
        "optional linear extension only when allow_extrapolation=True"
    )
    interpretation: str = PROGRESS_INTERPRETATION

    def to_progress(self, t_ms: float, *, allow_extrapolation: bool = False) -> float | None:
        if not math.isfinite(float(t_ms)):
            return None
        return _eval_piecewise(
            self.anchor_time_ms,
            self.anchor_progress_pct,
            float(t_ms),
            allow_extrapolation,
        )

    def to_time(self, progress_pct: float, *, allow_extrapolation: bool = False) -> float | None:
        if not math.isfinite(float(progress_pct)):
            return None
        return _eval_piecewise(
            self.anchor_progress_pct,
            self.anchor_time_ms,
            float(progress_pct),
            allow_extrapolation,
        )

    def query_time(self, t_ms: float) -> dict[str, Any]:
        value = self.to_progress(t_ms)
        if value is not None:
            return {"status": "available", "progress_pct": value, "reason": None}
        if float(t_ms) < self.domain_start_ms:
            reason = "before_domain_start"
        elif float(t_ms) > self.domain_end_ms:
            reason = "after_domain_end"
        else:
            reason = "unmapped"
        return {"status": "out_of_range", "progress_pct": None, "reason": reason}

    def query_progress(self, progress_pct: float) -> dict[str, Any]:
        value = self.to_time(progress_pct)
        if value is not None:
            return {"status": "available", "time_ms": value, "reason": None}
        if float(progress_pct) < self.anchor_progress_pct[0]:
            reason = "progress_below_domain"
        elif float(progress_pct) > self.anchor_progress_pct[-1]:
            reason = "progress_above_domain"
        else:
            reason = "unmapped"
        return {"status": "out_of_range", "time_ms": None, "reason": reason}

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class ProgressMapping:
    """Result of ``fit_progress(valid_reps)``: template + per-rep maps."""

    status: str  # available | unavailable
    reason: str | None
    template: ProgressTemplate | None
    reps: Mapping[str, RepProgressMap]
    diagnostics: Mapping[str, Any]
    template_established: bool
    mapping_digest: str | None
    parameters_frozen: bool
    unfrozen_parameters: tuple[str, ...]
    config_version: str = CONFIG_VERSION
    module_version: str = MODULE_VERSION
    contract_version: str = CONTRACT_VERSION
    interpretation: str = PROGRESS_INTERPRETATION

    def rep_ids(self) -> tuple[str, ...]:
        return tuple(self.reps)

    def has_rep(self, rep_id: str) -> bool:
        return rep_id in self.reps

    def rep_map(self, rep_id: str) -> RepProgressMap | None:
        return self.reps.get(rep_id)

    def to_progress(
        self, rep_id: str, t_ms: float, *, allow_extrapolation: bool = False
    ) -> float | None:
        item = self.reps.get(rep_id)
        if item is None:
            return None
        return item.to_progress(t_ms, allow_extrapolation=allow_extrapolation)

    def to_time(
        self, rep_id: str, progress_pct: float, *, allow_extrapolation: bool = False
    ) -> float | None:
        item = self.reps.get(rep_id)
        if item is None:
            return None
        return item.to_time(progress_pct, allow_extrapolation=allow_extrapolation)

    def query_time(self, rep_id: str, t_ms: float) -> dict[str, Any]:
        item = self.reps.get(rep_id)
        if item is None:
            return {"status": "unavailable", "progress_pct": None, "reason": "unknown_rep_id"}
        result = item.query_time(t_ms)
        result["rep_id"] = rep_id
        return result

    def query_progress(self, rep_id: str, progress_pct: float) -> dict[str, Any]:
        item = self.reps.get(rep_id)
        if item is None:
            return {"status": "unavailable", "time_ms": None, "reason": "unknown_rep_id"}
        result = item.query_progress(progress_pct)
        result["rep_id"] = rep_id
        return result

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class EnvelopeProjection:
    """Envelope points with an attached template-progress coordinate."""

    status: str
    reason: str | None
    time_ms: tuple[float, ...] = ()
    progress_pct: tuple[float, ...] = ()
    value_uv: tuple[float | None, ...] = ()
    valid: tuple[bool, ...] = ()
    n_input: int = 0
    n_projected: int = 0
    n_dropped: int = 0
    dropped: tuple[Mapping[str, Any], ...] = ()
    peak_progress_pct: float | None = None
    peak_time_ms: float | None = None
    peak_value_uv: float | None = None
    interpretation: str = PROGRESS_INTERPRETATION

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class SpectralScalarProjection:
    """A pre-computed scalar whose native analysis window was projected."""

    name: str
    value: float | None
    unit: str | None
    status: str
    reason: str | None
    source_window_start_ms: float | None
    source_window_end_ms: float | None
    progress_start_pct: float | None
    progress_end_pct: float | None
    progress_mid_pct: float | None
    progress_width_pct: float | None
    phase_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class RepProjection:
    """All projected feature streams belonging to one rep."""

    rep_id: str
    status: str
    reason: str | None
    envelope: EnvelopeProjection | None
    spectral_scalars: tuple[SpectralScalarProjection, ...] = ()
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class ProjectionResult:
    """Result of ``project_features(mapping, features)``."""

    status: str
    reason: str | None
    projections: tuple[RepProjection, ...]
    diagnostics: Mapping[str, Any]
    mapping_digest: str | None
    config_version: str = CONFIG_VERSION
    module_version: str = MODULE_VERSION
    contract_version: str = CONTRACT_VERSION
    interpretation: str = (
        "projection only attaches template progress to already-computed native-time "
        "features; raw EMG is never re-windowed or stretched and progress is not joint angle"
    )

    def projection(self, rep_id: str) -> RepProjection | None:
        for item in self.projections:
            if item.rep_id == rep_id:
                return item
        return None

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


@dataclass(frozen=True)
class OnsetLedgerResult:
    operation: str
    accepted: bool
    status: str
    reason: str | None
    session_id: str | None
    set_id: str | None
    generation: int
    message_id: str | None
    seq: int | None
    changed: bool
    result: OnsetResult | None
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return jsonable(asdict(self))


def stable_digest(payload: Any) -> str:
    """SHA-256 of a canonical JSON rendering (used for mapping digest)."""

    text = json.dumps(jsonable(payload), sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


__all__ = [
    "ChannelOnset",
    "DETECTION_FORMULA",
    "DIFFERENCE_INTERPRETATION",
    "Detection",
    "EnvelopeProjection",
    "GarchOnsetResult",
    "GarchRecursionResult",
    "OnsetLedgerResult",
    "OnsetResult",
    "PROGRESS_INTERPRETATION",
    "ProgressMapping",
    "ProgressTemplate",
    "ProjectionResult",
    "RepProgressMap",
    "RepProjection",
    "SpectralScalarProjection",
    "TimeDifference",
    "stable_digest",
]
