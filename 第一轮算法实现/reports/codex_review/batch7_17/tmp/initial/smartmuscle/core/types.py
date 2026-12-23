"""Typing-only declarations for contract v1 records.

Runtime validation is performed by ``validate_record`` against the JSON
Schema; these TypedDicts are the IDE/static-type view for downstream Python
modules.  Optional keys are optional for static typing and validated by the
Schema when present.
"""

from __future__ import annotations

from typing import Any, Literal, Required, TypedDict

from .enums import (
    AvailabilityStatus,
    CandidateStatus,
    CapabilityStatus,
    CapabilityTargetType,
    DeviceKind,
    FeatureScope,
    FeedbackChannel,
    FeedbackStatus,
    GapReason,
    MeasurementComparator,
    MdfProfile,
    Modality,
    ModelKind,
    ModelRuntime,
    PhaseStatus,
    RepetitionStatus,
    RestIntervalStatus,
    RevisionChangeKind,
    SessionStatus,
    SetStatus,
    Side,
    SignalBranch,
    Unit,
    WindowStatus,
)


class Interval(TypedDict):
    start_ms: float
    end_ms: float


class Uncertainty(TypedDict):
    lower: float
    upper: float


class MetricScope(TypedDict, total=False):
    session_id: str
    set_id: str
    rep_id: str
    phase_id: str
    window: Interval
    measurement_id: str
    support_window_id: str


class FeatureSpec(TypedDict):
    feature_id: str
    feature_version: str
    feature_scope: FeatureScope
    mdf_profile: MdfProfile
    branch: SignalBranch
    sampling_rate_hz: float
    window_type: str
    window_samples: int
    overlap_samples: int
    band_hz: list[float]
    algorithm_version: str


class BaseRecord(TypedDict):
    schema_version: str
    record_type: str
    id: str
    revision: int


class EventRecord(BaseRecord):
    source_ids: list[str]
    event_time_ms: float
    available_at_ms: float
    revision_time_ms: float


class ExerciseRecord(BaseRecord, total=False):
    action_class: Required[Literal["bench", "curl", "fly", "lateral_raise", "shoulder_press", "other"]]
    label: Required[str]
    description: str


class VariantRecord(BaseRecord, total=False):
    exercise_id: Required[str]
    label: Required[str]
    description: str


class UserGoalRecord(BaseRecord, total=False):
    subject_id: Required[str]
    metric_key: Required[str]
    unit: Required[Unit]
    comparator: Required[MeasurementComparator]
    started_at_ms: Required[float]
    status: Required[Literal["active", "achieved", "cancelled"]]
    target_value: float | None
    target_low: float | None
    target_high: float | None
    ended_at_ms: float | None
    notes: str


class SessionRecord(BaseRecord, total=False):
    subject_id: Required[str]
    started_at_ms: Required[float]
    status: Required[SessionStatus]
    ended_at_ms: float | None
    label: str


class Plan(TypedDict, total=False):
    label: str
    planned_repetitions: int
    planned_load_kg: float
    target_rom_deg: float
    planned_rest_ms: float
    notes: str


class SetRecord(BaseRecord, total=False):
    session_id: Required[str]
    exercise_id: Required[str]
    started_at_ms: Required[float]
    status: Required[SetStatus]
    variant_id: str | None
    ended_at_ms: float | None
    plan_label: str | None
    plan: Plan
    goal_ids: list[str]


class RepetitionRecord(EventRecord, total=False):
    set_id: Required[str]
    ordinal: Required[int]
    start_ms: Required[float]
    end_ms: Required[float]
    side: Required[Side]
    status: Required[RepetitionStatus]
    countable: Required[bool]
    supersedes: list[str]
    replaced_by: list[str]
    reason: str


class PhaseRecord(EventRecord, total=False):
    rep_id: Required[str]
    phase_type: Required[str]
    start_ms: Required[float]
    end_ms: Required[float]
    start_error_ms: Required[float]
    end_error_ms: Required[float]
    status: Required[PhaseStatus]
    supersedes: list[str]
    replaced_by: list[str]
    reason: str


class RestIntervalRecord(EventRecord, total=False):
    after_rep_id: Required[str]
    start_ms: Required[float]
    status: Required[RestIntervalStatus]
    before_rep_id: str | None
    end_ms: float | None
    start_error_ms: float
    end_error_ms: float
    reason: str


class PredictionRecord(EventRecord, total=False):
    target_type: Required[str]
    prediction_key: Required[str]
    value: Required[float | None]
    unit: Required[Unit]
    confidence: Required[float]
    status: Required[AvailabilityStatus]
    model_manifest_id: Required[str]
    model_version: Required[str]
    feature_version: Required[str]
    target_id: str | None
    window: Interval
    reason: str


class DeviceRecord(BaseRecord, total=False):
    kind: Required[DeviceKind]
    label: str
    manufacturer: str
    model: str
    serial: str
    notes: str


class BindingSegmentRecord(BaseRecord, total=False):
    device_id: Required[str]
    session_id: Required[str]
    subject_id: Required[str]
    body_site: Required[str]
    side: Required[Side]
    placement_orientation: Required[str]
    started_at_ms: Required[float]
    ended_at_ms: float | None
    calibration_id: str | None


class ClockSegmentRecord(EventRecord, total=False):
    session_id: Required[str]
    device_id: Required[str]
    sequence: Required[int]
    device_time_origin_us: Required[str]
    session_time_origin_ms: Required[float]
    rate: Required[float]
    residual_bound_ms: Required[float]
    valid_from_ms: Required[float]
    method: Required[Literal["affine"]]
    valid_to_ms: float | None
    supersedes_clock_segment_id: str | None
    notes: str


class SignalStreamRecord(BaseRecord, total=False):
    device_id: Required[str]
    binding_segment_id: Required[str]
    session_id: Required[str]
    clock_segment_id: Required[str]
    channel: Required[str]
    modality: Required[Modality]
    unit: Required[Unit]
    sample_rate_hz: Required[float]
    grid_origin_device_us: Required[str]


class SignalSliceRecord(BaseRecord, total=False):
    stream_id: Required[str]
    clock_segment_id: Required[str]
    continuity_id: Required[str]
    start_sample_index: Required[int]
    end_sample_index: Required[int]
    start_ms: Required[float]
    end_ms: Required[float]
    available_at_ms: Required[float]
    revision_time_ms: Required[float]


class GapRecord(EventRecord, total=False):
    stream_id: Required[str]
    clock_segment_id: Required[str]
    continuity_id: Required[str]
    start_ms: Required[float]
    end_ms: Required[float]
    start_sample_index: Required[int]
    end_sample_index: Required[int]
    reason: Required[GapReason]
    confirmed: Required[bool]


class CalibrationRecord(EventRecord, total=False):
    device_id: Required[str]
    binding_segment_id: Required[str]
    session_id: Required[str]
    calibration_version: Required[str]
    method: Required[str]
    parameters: Required[dict[str, Any]]
    valid_from_ms: Required[float]
    status: Required[Literal["valid", "invalid", "pending"]]
    valid_to_ms: float | None
    uncertainty: Uncertainty


class CoverageBoundaryRecord(BaseRecord, total=False):
    source_ids: Required[list[str]]
    stream_id: Required[str]
    clock_segment_id: Required[str]
    continuity_id: Required[str]
    first_sample_index: Required[int]
    sample_count: Required[int]
    coverage_right_ms: Required[float]
    available_at_ms: Required[float]
    revision_time_ms: Required[float]


class WatermarkRecord(BaseRecord, total=False):
    source_ids: Required[list[str]]
    session_id: Required[str]
    path_id: Required[str]
    required_stream_ids: Required[list[str]]
    coverage_ids: Required[list[str]]
    watermark_ms: Required[float]
    available_at_ms: Required[float]
    revision_time_ms: Required[float]
    note: str


class CapabilityRecord(EventRecord, total=False):
    capability: Required[str]
    target_type: Required[CapabilityTargetType]
    target_id: Required[str]
    status: Required[CapabilityStatus]
    task: str
    reason: str
    evidence_ids: list[str]
    modalities: list[Modality]
    body_sites: list[str]
    sides: list[Side]
    valid_from_ms: float
    valid_to_ms: float | None
    min_quality: float
    requirements: dict[str, Any]


class QualityFlagRecord(EventRecord, total=False):
    code: Required[str]
    severity: Required[Literal["info", "warning", "error"]]
    status: Required[Literal["active", "cleared"]]
    reason: Required[str]
    affected_ids: Required[list[str]]
    quality: float
    metric_keys: list[str]


class CandidateRecord(EventRecord, total=False):
    kind: Required[str]
    side: Required[Side]
    source_path: Required[str]
    start_ms: Required[float]
    end_ms: Required[float]
    score: Required[float]
    status: Required[CandidateStatus]
    countable: Required[bool]
    evidence_ids: list[str]
    supersedes: list[str]
    replaced_by: list[str]
    reason: str


class EvidenceRecord(EventRecord, total=False):
    kind: Required[str]
    status: Required[AvailabilityStatus]
    subject_ids: list[str]
    interval: Interval
    quality: float
    reason: str
    payload: dict[str, Any]
    feature_spec: FeatureSpec


class MetricRecord(EventRecord, total=False):
    metric_key: Required[str]
    value: Required[float | None]
    unit: Required[Unit]
    quality: Required[float]
    status: Required[AvailabilityStatus]
    scope: Required[MetricScope]
    version: Required[str]
    reason: str
    coverage: float
    uncertainty: Uncertainty


class SnapshotEntry(TypedDict, total=False):
    metric_key: Required[str]
    value: Required[float | None]
    unit: Required[Unit]
    quality: Required[float]
    status: Required[AvailabilityStatus]
    source_ids: Required[list[str]]
    version: Required[str]
    reason: str


class ReferenceSnapshotRecord(EventRecord, total=False):
    subject_id: Required[str]
    context_key: Required[str]
    as_of_ms: Required[float]
    snapshot_version: Required[str]
    entries: Required[list[SnapshotEntry]]


class FeedbackRecord(EventRecord, total=False):
    feedback_key: Required[str]
    message: Required[str]
    channel: Required[FeedbackChannel]
    status: Required[FeedbackStatus]
    priority: Required[int]
    rep_id: str | None
    reference_snapshot_id: str | None
    basis_evidence_ids: list[str]
    supersedes_feedback_id: str | None
    reason: str


class RevisionEventRecord(EventRecord, total=False):
    target_id: Required[str]
    target_record_type: Required[str]
    from_revision: Required[int]
    to_revision: Required[int]
    change_kind: Required[RevisionChangeKind]
    reason: Required[str]


class MeasurementRecord(EventRecord, total=False):
    measurement_type: Required[str]
    quality: Required[float]
    status: Required[AvailabilityStatus]
    version: Required[str]
    subject_id: str
    session_id: str | None
    device_id: str | None
    binding_segment_id: str | None
    support_window_id: str | None
    interval: Interval
    value: float | None
    unit: Unit
    reason: str


class SupportWindowRecord(EventRecord, total=False):
    start_ms: Required[float]
    end_ms: Required[float]
    measurement_ids: Required[list[str]]
    status: Required[WindowStatus]
    session_id: str | None
    quality: float
    coverage: float
    reason: str


class BilateralGroupRecord(EventRecord, total=False):
    group_event_id: Required[str]
    role: Required[Literal["bilateral_parent"]]
    member_ids: Required[list[str]]
    member_roles: Required[dict[str, Literal["left", "right"]]]
    start_ms: Required[float]
    end_ms: Required[float]
    status: Required[Literal["pending", "confirmed", "superseded"]]
    counts_as_single_event: Required[bool]
    reason: str


class ModelManifestRecord(BaseRecord, total=False):
    model_id: Required[str]
    model_version: Required[str]
    model_kind: Required[ModelKind]
    runtime: Required[ModelRuntime]
    feature_id: Required[str]
    feature_version: Required[str]
    feature_scope: Required[FeatureScope]
    mdf_profile: Required[MdfProfile]
    branch: Required[SignalBranch]
    sampling_rate_hz: Required[float]
    window_type: Required[str]
    window_samples: Required[int]
    overlap_samples: Required[int]
    band_hz: Required[list[float]]
    algorithm_version: Required[str]
    output_classes: list[str]
    weights_sha256: str
    notes: str


__all__ = [
    "BaseRecord",
    "EventRecord",
    "ExerciseRecord",
    "VariantRecord",
    "UserGoalRecord",
    "SessionRecord",
    "SetRecord",
    "RepetitionRecord",
    "PhaseRecord",
    "RestIntervalRecord",
    "PredictionRecord",
    "DeviceRecord",
    "BindingSegmentRecord",
    "ClockSegmentRecord",
    "SignalStreamRecord",
    "SignalSliceRecord",
    "GapRecord",
    "CalibrationRecord",
    "CoverageBoundaryRecord",
    "WatermarkRecord",
    "CapabilityRecord",
    "QualityFlagRecord",
    "CandidateRecord",
    "EvidenceRecord",
    "MetricRecord",
    "ReferenceSnapshotRecord",
    "FeedbackRecord",
    "RevisionEventRecord",
    "MeasurementRecord",
    "SupportWindowRecord",
    "BilateralGroupRecord",
    "ModelManifestRecord",
]
