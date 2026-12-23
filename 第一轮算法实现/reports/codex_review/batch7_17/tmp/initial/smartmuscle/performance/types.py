"""Immutable JSON-safe result types for A14.

All times are session milliseconds.  ``MetricValue`` mirrors the minimal
metric fields required by the task book (value/unit/quality/status/reason/
source_ids/version) without claiming to be an A01 ``metric`` record.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping

from .util import jsonable

VELOCITY_METRIC_KEY = "concentric_mean_velocity_mps"
VELOCITY_UNIT = "m/s"
MOMENT_UNIT = "N*m"
DISCLAIMER = (
    "M_ext = m*g*d 仅为外部哑铃重力矩模长：d 为肘关节旋转轴到通过哑铃重心的"
    "重力作用线的垂直距离。未计入前臂自重与角加速度惯性项，不是净关节力矩、"
    "肌肉力量或增肌量指标。"
)


@dataclass(frozen=True)
class MetricValue:
    """Minimal nullable metric shape (not an A01 validated record)."""

    value: float | None
    unit: str
    quality: float
    status: str
    reason: str | None
    source_ids: tuple[str, ...]
    version: str

    @classmethod
    def missing(
        cls,
        *,
        unit: str,
        version: str,
        source_ids: tuple[str, ...] = (),
        status: str = "unavailable",
        reason: str = "unavailable",
        quality: float = 0.0,
    ) -> "MetricValue":
        return cls(None, unit, float(quality), status, reason, tuple(source_ids), version)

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


@dataclass(frozen=True)
class ReferenceTrace:
    """Read-only provenance of the one A16 as-of snapshot consumed by a call."""

    snapshot_id: str | None = None
    revision: int | None = None
    as_of_ms: float | None = None
    condition_profile: str | None = None
    comparable: bool | None = None
    comparability_status: str | None = None
    missing_keys: tuple[str, ...] = ()
    mismatched_keys: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()
    metric_key: str | None = None
    metric_status: str | None = None
    metric_reason: str | None = None
    metric_value: float | None = None
    metric_unit: str | None = None
    measurement_definition: str | None = None
    contributing_event_versions: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "snapshot_id": self.snapshot_id,
            "revision": self.revision,
            "as_of_ms": self.as_of_ms,
            "condition_profile": self.condition_profile,
            "comparable": self.comparable,
            "comparability_status": self.comparability_status,
            "missing_keys": list(self.missing_keys),
            "mismatched_keys": list(self.mismatched_keys),
            "warnings": list(self.warnings),
            "metric_key": self.metric_key,
            "metric_status": self.metric_status,
            "metric_reason": self.metric_reason,
            "metric_value": self.metric_value,
            "metric_unit": self.metric_unit,
            "measurement_definition": self.measurement_definition,
            "contributing_event_versions": list(self.contributing_event_versions),
        }


@dataclass(frozen=True)
class TempoPhaseDeviation:
    """Observed minus target duration for one phase of the four-tuple."""

    phase: str
    target_ms: float | None
    observed_ms: float | None
    deviation_ms: float | None
    deviation_pct: float | None
    deviation_pct_reason: str | None
    status: str
    reason: str | None
    phase_status: str | None = None
    phase_start_ms: float | None = None
    phase_end_ms: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return jsonable(
            {
                "phase": self.phase,
                "target_ms": self.target_ms,
                "observed_ms": self.observed_ms,
                "deviation_ms": self.deviation_ms,
                "deviation_pct": self.deviation_pct,
                "deviation_pct_reason": self.deviation_pct_reason,
                "status": self.status,
                "reason": self.reason,
                "phase_status": self.phase_status,
                "phase_start_ms": self.phase_start_ms,
                "phase_end_ms": self.phase_end_ms,
            }
        )


@dataclass(frozen=True)
class FatigueCandidate:
    """Multi-evidence fatigue-candidate state; never a fatigue percentage."""

    status: str
    reason: str | None
    reasons: tuple[str, ...] = ()
    velocity_loss_pct: float | None = None
    mdf_direction: str | None = None
    mdf_delta: float | None = None
    mdf_metric_key: str | None = None
    mdf_unit: str | None = None
    active_slowdown: bool = False
    comparable: bool | None = None
    emg_clean: bool | None = None
    confounders_controlled: bool | None = None
    confounders_missing: tuple[str, ...] = ()
    confounders_not_controlled: tuple[str, ...] = ()
    velocity_loss_threshold_pct: float | None = None

    def to_dict(self) -> dict[str, Any]:
        return jsonable(
            {
                "status": self.status,
                "reason": self.reason,
                "reasons": list(self.reasons),
                "velocity_loss_pct": self.velocity_loss_pct,
                "mdf_direction": self.mdf_direction,
                "mdf_delta": self.mdf_delta,
                "mdf_metric_key": self.mdf_metric_key,
                "mdf_unit": self.mdf_unit,
                "active_slowdown": self.active_slowdown,
                "comparable": self.comparable,
                "emg_clean": self.emg_clean,
                "confounders_controlled": self.confounders_controlled,
                "confounders_missing": list(self.confounders_missing),
                "confounders_not_controlled": list(self.confounders_not_controlled),
                "velocity_loss_threshold_pct": self.velocity_loss_threshold_pct,
            }
        )


@dataclass(frozen=True)
class TempoAssessment:
    """Return type of :func:`smartmuscle.performance.assess_tempo`."""

    status: str
    reason: str | None
    reasons: tuple[str, ...]
    rep_id: str | None
    session_id: str | None
    set_id: str | None
    revision: int | None
    target_tempo: str | None
    target_tempo_ms: Mapping[str, float] | None
    active_slowdown: bool
    phase_deviations: tuple[TempoPhaseDeviation, ...]
    total_target_ms: float | None
    total_observed_ms: float | None
    total_deviation_ms: float | None
    total_deviation_pct: float | None
    total_deviation_pct_reason: str | None
    comparable: bool | None
    comparability_status: str | None
    reference: ReferenceTrace
    velocity_loss_pct: float | None
    fatigue_candidate: FatigueCandidate
    rom_context: Mapping[str, Any] | None
    emg_clean: bool | None
    emg_joint: str
    warnings: tuple[str, ...]
    source_ids: tuple[str, ...]
    metrics: tuple[MetricValue, ...]
    version: str
    config_version: str

    def to_dict(self) -> dict[str, Any]:
        return jsonable(
            {
                "status": self.status,
                "reason": self.reason,
                "reasons": list(self.reasons),
                "rep_id": self.rep_id,
                "session_id": self.session_id,
                "set_id": self.set_id,
                "revision": self.revision,
                "target_tempo": self.target_tempo,
                "target_tempo_ms": dict(self.target_tempo_ms) if self.target_tempo_ms else None,
                "active_slowdown": self.active_slowdown,
                "phase_deviations": [item.to_dict() for item in self.phase_deviations],
                "total_target_ms": self.total_target_ms,
                "total_observed_ms": self.total_observed_ms,
                "total_deviation_ms": self.total_deviation_ms,
                "total_deviation_pct": self.total_deviation_pct,
                "total_deviation_pct_reason": self.total_deviation_pct_reason,
                "comparable": self.comparable,
                "comparability_status": self.comparability_status,
                "reference": self.reference.to_dict(),
                "reference_snapshot_id": self.reference.snapshot_id,
                "reference_revision": self.reference.revision,
                "as_of_ms": self.reference.as_of_ms,
                "velocity_loss_pct": self.velocity_loss_pct,
                "fatigue_candidate": self.fatigue_candidate.to_dict(),
                "rom_context": jsonable(self.rom_context),
                "emg_clean": self.emg_clean,
                "emg_joint": self.emg_joint,
                "warnings": list(self.warnings),
                "source_ids": list(self.source_ids),
                "metrics": [item.to_dict() for item in self.metrics],
                "version": self.version,
                "config_version": self.config_version,
            }
        )


@dataclass(frozen=True)
class VelocityLossResult:
    """Return type of :func:`smartmuscle.performance.estimate_velocity_loss`."""

    status: str
    reason: str | None
    reasons: tuple[str, ...]
    rep_id: str | None
    session_id: str | None
    set_id: str | None
    revision: int | None
    measurement_method: str | None
    measurement_definition: str | None
    phase_start_ms: float | None
    phase_end_ms: float | None
    covered_start_ms: float | None
    covered_end_ms: float | None
    elapsed_ms: float | None
    n_valid_samples: int
    coverage: float | None
    quality: float
    current_velocity_mps: float | None
    reference_velocity_mps: float | None
    velocity_loss_pct: float | None
    signed_delta_mps: float | None
    reference: ReferenceTrace
    warnings: tuple[str, ...]
    source_ids: tuple[str, ...]
    metrics: tuple[MetricValue, ...]
    version: str
    config_version: str

    def to_dict(self) -> dict[str, Any]:
        return jsonable(
            {
                "status": self.status,
                "reason": self.reason,
                "reasons": list(self.reasons),
                "rep_id": self.rep_id,
                "session_id": self.session_id,
                "set_id": self.set_id,
                "revision": self.revision,
                "measurement_method": self.measurement_method,
                "measurement_definition": self.measurement_definition,
                "phase_start_ms": self.phase_start_ms,
                "phase_end_ms": self.phase_end_ms,
                "covered_start_ms": self.covered_start_ms,
                "covered_end_ms": self.covered_end_ms,
                "elapsed_ms": self.elapsed_ms,
                "n_valid_samples": self.n_valid_samples,
                "coverage": self.coverage,
                "quality": self.quality,
                "current_velocity_mps": self.current_velocity_mps,
                "reference_velocity_mps": self.reference_velocity_mps,
                "velocity_loss_pct": self.velocity_loss_pct,
                "signed_delta_mps": self.signed_delta_mps,
                "reference": self.reference.to_dict(),
                "reference_snapshot_id": self.reference.snapshot_id,
                "reference_revision": self.reference.revision,
                "as_of_ms": self.reference.as_of_ms,
                "warnings": list(self.warnings),
                "source_ids": list(self.source_ids),
                "metrics": [item.to_dict() for item in self.metrics],
                "version": self.version,
                "config_version": self.config_version,
            }
        )


@dataclass(frozen=True)
class PeakRegion:
    """One labelled peak region on the shared concentric progress axis."""

    kind: str
    start_ms: float
    end_ms: float
    peak_time_ms: float
    peak_progress: float
    peak_progress_pct: float
    peak_angle_deg: float | None
    peak_value: float | None
    unit: str | None
    peak_relative_lever: float | None = None
    status: str = "available"
    reason: str | None = None
    details: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return jsonable(
            {
                "kind": self.kind,
                "start_ms": self.start_ms,
                "end_ms": self.end_ms,
                "peak_time_ms": self.peak_time_ms,
                "peak_progress": self.peak_progress,
                "peak_progress_pct": self.peak_progress_pct,
                "peak_angle_deg": self.peak_angle_deg,
                "peak_value": self.peak_value,
                "unit": self.unit,
                "peak_relative_lever": self.peak_relative_lever,
                "status": self.status,
                "reason": self.reason,
                "details": dict(self.details),
            }
        )


@dataclass(frozen=True)
class MomentReview:
    """Return type of :func:`smartmuscle.performance.review_moment`."""

    status: str
    reason: str | None
    reasons: tuple[str, ...]
    session_id: str | None
    set_id: str | None
    rep_id: str | None
    revision: int | None
    concentric_start_ms: float | None
    concentric_end_ms: float | None
    phase_status: str | None
    analysis_start_ms: float | None
    analysis_end_ms: float | None
    exclusion_start_fraction: float
    exclusion_end_fraction: float
    load_mass_kg: float | None
    gravity_m_s2: float
    absolute_moment_status: str
    absolute_moment_reason: str | None
    applicability: Mapping[str, Any]
    moment_high_status: str
    moment_high_reason: str | None
    moment_high_basis: str | None
    deceleration_status: str
    deceleration_reason: str | None
    emg_activity_status: str
    emg_activity_reason: str | None
    emg_clean: bool | None
    moment_high_intervals: tuple[PeakRegion, ...]
    deceleration_intervals: tuple[PeakRegion, ...]
    emg_peak_intervals: tuple[PeakRegion, ...]
    peak_separations: tuple[Mapping[str, Any], ...]
    max_moment_nm: float | None
    max_relative_lever: float | None
    source_ids: tuple[str, ...]
    quality: float
    warnings: tuple[str, ...]
    disclaimer: str
    metrics: tuple[MetricValue, ...]
    version: str
    config_version: str

    def to_dict(self) -> dict[str, Any]:
        return jsonable(
            {
                "status": self.status,
                "reason": self.reason,
                "reasons": list(self.reasons),
                "session_id": self.session_id,
                "set_id": self.set_id,
                "rep_id": self.rep_id,
                "revision": self.revision,
                "concentric_start_ms": self.concentric_start_ms,
                "concentric_end_ms": self.concentric_end_ms,
                "phase_status": self.phase_status,
                "analysis_start_ms": self.analysis_start_ms,
                "analysis_end_ms": self.analysis_end_ms,
                "exclusion_start_fraction": self.exclusion_start_fraction,
                "exclusion_end_fraction": self.exclusion_end_fraction,
                "load_mass_kg": self.load_mass_kg,
                "gravity_m_s2": self.gravity_m_s2,
                "absolute_moment_status": self.absolute_moment_status,
                "absolute_moment_reason": self.absolute_moment_reason,
                "applicability": dict(self.applicability),
                "moment_high_status": self.moment_high_status,
                "moment_high_reason": self.moment_high_reason,
                "moment_high_basis": self.moment_high_basis,
                "deceleration_status": self.deceleration_status,
                "deceleration_reason": self.deceleration_reason,
                "emg_activity_status": self.emg_activity_status,
                "emg_activity_reason": self.emg_activity_reason,
                "emg_clean": self.emg_clean,
                "moment_high_intervals": [item.to_dict() for item in self.moment_high_intervals],
                "deceleration_intervals": [item.to_dict() for item in self.deceleration_intervals],
                "emg_peak_intervals": [item.to_dict() for item in self.emg_peak_intervals],
                "peak_separations": [dict(item) for item in self.peak_separations],
                "max_moment_nm": self.max_moment_nm,
                "max_relative_lever": self.max_relative_lever,
                "source_ids": list(self.source_ids),
                "quality": self.quality,
                "warnings": list(self.warnings),
                "disclaimer": self.disclaimer,
                "metrics": [item.to_dict() for item in self.metrics],
                "version": self.version,
                "config_version": self.config_version,
            }
        )


@dataclass(frozen=True)
class LedgerResult:
    """Return type of the optional stateful :class:`PerformanceLedger`."""

    operation: str
    accepted: bool
    status: str
    reason: str | None
    session_id: str | None
    epoch: int
    changed: bool
    message_id: str | None
    watermark_ms: float | None
    result: Mapping[str, Any] | None
    diagnostics: Mapping[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return jsonable(
            {
                "operation": self.operation,
                "accepted": self.accepted,
                "status": self.status,
                "reason": self.reason,
                "session_id": self.session_id,
                "epoch": self.epoch,
                "changed": self.changed,
                "message_id": self.message_id,
                "watermark_ms": self.watermark_ms,
                "result": self.result,
                "diagnostics": dict(self.diagnostics),
            }
        )


__all__ = [
    "DISCLAIMER",
    "FatigueCandidate",
    "LedgerResult",
    "MOMENT_UNIT",
    "MetricValue",
    "MomentReview",
    "PeakRegion",
    "ReferenceTrace",
    "TempoAssessment",
    "TempoPhaseDeviation",
    "VELOCITY_METRIC_KEY",
    "VELOCITY_UNIT",
    "VelocityLossResult",
]
