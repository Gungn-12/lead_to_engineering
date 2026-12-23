"""Build and load the versioned JSON Schema for SmartMuscle contract v1.

The JSON file under ``contracts/v1/schema`` is the wire contract.  This module
holds the declarative builder that generated it so that tests can detect
accidental drift between the Python enums and the published schema.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .enums import (
    AvailabilityStatus,
    BilateralStatus,
    CapabilityStatus,
    CapabilityTargetType,
    CalibrationStatus,
    CandidateStatus,
    DeviceKind,
    FeatureScope,
    FeedbackChannel,
    FeedbackStatus,
    GapReason,
    MdfProfile,
    MeasurementComparator,
    Modality,
    ModelKind,
    ModelRuntime,
    PhaseStatus,
    PredictionTargetType,
    QualityFlagStatus,
    QualitySeverity,
    RepetitionStatus,
    RestIntervalStatus,
    RevisionChangeKind,
    SessionStatus,
    SetStatus,
    Side,
    SignalBranch,
    Unit,
    WindowStatus,
    values,
)

CONTRACT_VERSION = "1.0.0"
SUPPORTED_SCHEMA_VERSIONS: tuple[str, ...] = (CONTRACT_VERSION,)
SCHEMA_ID = "urn:smartmuscle:contract:v1:record"
JSON_SCHEMA_DIALECT = "https://json-schema.org/draft/2020-12/schema"
MAX_SAFE_JSON_INTEGER = 9_007_199_254_740_991


def _description(text: str | None = None) -> dict[str, str]:
    return {"description": text} if text else {}


def _string(
    description: str | None = None,
    *,
    min_length: int = 1,
    pattern: str | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {"type": "string", "minLength": min_length}
    if pattern is not None:
        result["pattern"] = pattern
    result.update(_description(description))
    return result


def _nullable_string(description: str | None = None) -> dict[str, Any]:
    return {"type": ["string", "null"], "minLength": 1, **_description(description)}


def _enum(enum_values: list[str], description: str | None = None) -> dict[str, Any]:
    return {"type": "string", "enum": enum_values, **_description(description)}


def _number(
    description: str | None = None,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
    exclusive_minimum: float | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {"type": "number"}
    if minimum is not None:
        result["minimum"] = minimum
    if maximum is not None:
        result["maximum"] = maximum
    if exclusive_minimum is not None:
        result["exclusiveMinimum"] = exclusive_minimum
    result.update(_description(description))
    return result


def _nullable_number(description: str | None = None) -> dict[str, Any]:
    return {"type": ["number", "null"], **_description(description)}


def _integer(
    description: str | None = None,
    *,
    minimum: int | None = None,
    maximum: int | None = None,
) -> dict[str, Any]:
    result: dict[str, Any] = {"type": "integer"}
    if minimum is not None:
        result["minimum"] = minimum
    if maximum is not None:
        result["maximum"] = maximum
    result.update(_description(description))
    return result


def _array(
    items: dict[str, Any],
    description: str | None = None,
    *,
    min_items: int = 0,
    max_items: int | None = None,
    unique: bool = False,
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "type": "array",
        "items": items,
        "minItems": min_items,
    }
    if max_items is not None:
        result["maxItems"] = max_items
    if unique:
        result["uniqueItems"] = True
    result.update(_description(description))
    return result


def _ref(name: str, description: str | None = None) -> dict[str, Any]:
    result: dict[str, Any] = {"$ref": f"#/$defs/{name}"}
    result.update(_description(description))
    return result


ID = _string(
    "Stable record identifier; ASCII only so identifiers survive URL/log handling.",
    pattern=r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$",
)
MS = _number(
    "Session-timeline milliseconds; half-open intervals use [start_ms,end_ms). "
    "A JSON number with magnitude at most 2^53-1 for safe JavaScript parsing.",
    minimum=0,
    maximum=MAX_SAFE_JSON_INTEGER,
)
QUALITY = _number("Quality score in [0,1]; 0 is unusable, 1 is best.", minimum=0, maximum=1)
US_STRING = _string(
    "Device-clock microseconds encoded as a base-10 string, never as a JS Number. "
    "Convert with BigInt or Python int; values above 2^53-1 exceed the JS safe-integer range.",
    pattern=r"^(0|[1-9][0-9]*)$",
)
SEMVER = r"^[0-9]+\.[0-9]+\.[0-9]+(?:[-+][0-9A-Za-z.-]+)?$"
SHA256 = r"^[0-9a-f]{64}$"


def _record_base(record_type: str) -> dict[str, Any]:
    return {
        "schema_version": {
            "type": "string",
            "const": CONTRACT_VERSION,
            "description": "Exact schema version; see contracts/v1/VERSIONING.md.",
        },
        "record_type": {"type": "string", "const": record_type},
        "id": ID,
        "revision": _integer("Revision of this stable id, starting at 1 and increasing.", minimum=1),
    }


EVENT_PROPS: dict[str, Any] = {
    "source_ids": _array(
        _ref("RecordId"),
        "Stable ids of the records or raw-source tokens this record derives from. "
        "Never substitute a second forwarding link for the original source.",
        min_items=1,
        unique=True,
    ),
    "event_time_ms": {
        **MS,
        "description": (
            "When the event/evidence applies on the session timeline. For an interval "
            "record this is the occurrence anchor; it is not the receipt time."
        ),
    },
    "available_at_ms": {
        **MS,
        "description": (
            "First session-time at which a causal consumer could have used this record. "
            "It is the visibility boundary, not the event boundary and not receipt time."
        ),
    },
    "revision_time_ms": {
        **MS,
        "description": (
            "Session-time at which this revision was committed. It may be later than "
            "available_at_ms and never changes for earlier revisions."
        ),
    },
}
EVENT_REQUIRED = ["source_ids", "event_time_ms", "available_at_ms", "revision_time_ms"]


def _properties_with_event(extra: dict[str, Any]) -> dict[str, Any]:
    return {**EVENT_PROPS, **extra}


def _make_record(
    record_type: str,
    description: str,
    properties: dict[str, Any],
    required: list[str],
    *,
    event: bool = False,
) -> dict[str, Any]:
    props = _record_base(record_type)
    props.update(_properties_with_event(properties) if event else properties)
    # Keep required order deterministic and explicit: common base first, then
    # event fields, then record-specific fields.
    req = ["schema_version", "record_type", "id", "revision"]
    if event:
        req.extend(EVENT_REQUIRED)
    req.extend(required)
    return {
        "title": record_type,
        "description": description,
        "type": "object",
        "properties": props,
        "required": req,
        "additionalProperties": False,
    }


def _event_record(
    record_type: str,
    description: str,
    properties: dict[str, Any],
    required: list[str],
) -> dict[str, Any]:
    return _make_record(record_type, description, properties, required, event=True)


def build_record_definitions() -> dict[str, dict[str, Any]]:
    """Return the record definitions keyed by record_type (snake_case)."""

    defs: dict[str, dict[str, Any]] = {}

    defs["Interval"] = {
        "type": "object",
        "description": "Half-open session-time interval [start_ms,end_ms).",
        "properties": {"start_ms": MS, "end_ms": MS},
        "required": ["start_ms", "end_ms"],
        "additionalProperties": False,
    }
    defs["RecordId"] = {"type": "string", **ID}
    defs["Uncertainty"] = {
        "type": "object",
        "description": "Optional absolute value interval; never a confidence substituted for a missing value.",
        "properties": {
            "lower": {"type": "number"},
            "upper": {"type": "number"},
        },
        "required": ["lower", "upper"],
        "additionalProperties": False,
    }
    defs["MetricScope"] = {
        "type": "object",
        "description": (
            "At least one applicable scope. Multiple scopes are allowed only when they "
            "describe the same object (for example session_id + set_id + rep_id). "
            "An independent measurement may have measurement_id/support_window_id and no rep_id."
        ),
        "properties": {
            "session_id": ID,
            "set_id": ID,
            "rep_id": ID,
            "phase_id": ID,
            "window": _ref("Interval"),
            "measurement_id": ID,
            "support_window_id": ID,
        },
        "minProperties": 1,
        "additionalProperties": False,
        "anyOf": [
            {"required": ["session_id"]},
            {"required": ["set_id"]},
            {"required": ["rep_id"]},
            {"required": ["phase_id"]},
            {"required": ["window"]},
            {"required": ["measurement_id"]},
            {"required": ["support_window_id"]},
        ],
    }
    defs["FeatureSpec"] = {
        "type": "object",
        "description": (
            "Identity and spectral/MDF settings of a feature family. Profiles are "
            "non-interchangeable; a missing or mismatched field rejects that model path."
        ),
        "properties": {
            "feature_id": _string("Stable feature-family id."),
            "feature_version": _string("Semantic version of the feature definition.", pattern=SEMVER),
            "feature_scope": _enum(values(FeatureScope)),
            "mdf_profile": _enum(values(MdfProfile)),
            "branch": _enum(values(SignalBranch)),
            "sampling_rate_hz": _number("Native sampling rate in Hz.", exclusive_minimum=0),
            "window_type": _string("Canonical window label, e.g. hann or hann_periodic."),
            "window_samples": _integer("Window length in samples.", minimum=1),
            "overlap_samples": _integer("Overlap in samples.", minimum=0),
            "band_hz": _array(
                _number(exclusive_minimum=0),
                "Two-element [low_hz, high_hz] band.",
                min_items=2,
                max_items=2,
            ),
            "algorithm_version": _string("Version of the feature algorithm."),
        },
        "required": [
            "feature_id",
            "feature_version",
            "feature_scope",
            "mdf_profile",
            "branch",
            "sampling_rate_hz",
            "window_type",
            "window_samples",
            "overlap_samples",
            "band_hz",
            "algorithm_version",
        ],
        "additionalProperties": False,
    }
    defs["SnapshotEntry"] = {
        "type": "object",
        "properties": {
            "metric_key": _string(),
            "value": _nullable_number(),
            "unit": _enum(values(Unit)),
            "quality": QUALITY,
            "status": _enum(values(AvailabilityStatus)),
            "reason": _string(),
            "source_ids": _array(_ref("RecordId"), min_items=1, unique=True),
            "version": _string(),
        },
        "required": ["metric_key", "value", "unit", "quality", "status", "source_ids", "version"],
        "additionalProperties": False,
    }
    defs["Plan"] = {
        "type": "object",
        "description": "Planning data, separate from observed evidence and predictions.",
        "properties": {
            "label": _string(),
            "planned_repetitions": _integer(minimum=0),
            "planned_load_kg": _number(minimum=0),
            "target_rom_deg": _number(minimum=0),
            "planned_rest_ms": _number(minimum=0),
            "notes": _string(),
        },
        "additionalProperties": True,
    }

    defs["exercise"] = _make_record(
        "exercise",
        "A planned exercise family. This is a definition, not an observation.",
        {
            "action_class": _enum(
                ["bench", "curl", "fly", "lateral_raise", "shoulder_press", "other"],
                "Canonical action class or other.",
            ),
            "label": _string(),
            "description": _string(),
        },
        ["action_class", "label"],
    )
    defs["variant"] = _make_record(
        "variant",
        "A named variant of an exercise definition.",
        {"exercise_id": _ref("RecordId"), "label": _string(), "description": _string()},
        ["exercise_id", "label"],
    )
    defs["session"] = _make_record(
        "session",
        "A training session on the business track; all session times use the session timeline in ms.",
        {
            "subject_id": _string("Anonymised subject id; never a file path or label."),
            "label": _string(),
            "started_at_ms": MS,
            "ended_at_ms": _nullable_number("Exclusive end; null while active."),
            "status": _enum(values(SessionStatus)),
        },
        ["subject_id", "started_at_ms", "status"],
    )
    defs["set"] = _make_record(
        "set",
        "A set within one session. plan_* fields are never overwritten by observations.",
        {
            "session_id": _ref("RecordId"),
            "exercise_id": _ref("RecordId"),
            "variant_id": _nullable_string(),
            "started_at_ms": MS,
            "ended_at_ms": _nullable_number(),
            "status": _enum(values(SetStatus)),
            "plan_label": _nullable_string(),
            "plan": _ref("Plan"),
            "goal_ids": _array(_ref("RecordId"), unique=True),
        },
        ["session_id", "exercise_id", "started_at_ms", "status"],
    )
    defs["user_goal"] = _make_record(
        "user_goal",
        "A user-declared target, maintained separately from observations and predictions.",
        {
            "subject_id": _string(),
            "metric_key": _string(),
            "unit": _enum(values(Unit)),
            "comparator": _enum(values(MeasurementComparator)),
            "target_value": _nullable_number(),
            "target_low": _nullable_number(),
            "target_high": _nullable_number(),
            "started_at_ms": MS,
            "ended_at_ms": _nullable_number(),
            "status": _enum(["active", "achieved", "cancelled"]),
            "notes": _string(),
        },
        ["subject_id", "metric_key", "unit", "comparator", "started_at_ms", "status"],
    )
    defs["repetition"] = _event_record(
        "repetition",
        "A versioned business repetition. Superseded/retracted records must not be counted.",
        {
            "set_id": _ref("RecordId"),
            "ordinal": _integer("One-based order within the set at this revision.", minimum=1),
            "start_ms": MS,
            "end_ms": MS,
            "side": _enum(values(Side)),
            "status": _enum(values(RepetitionStatus)),
            "countable": {"type": "boolean"},
            "supersedes": _array(_ref("RecordId"), unique=True),
            "replaced_by": _array(_ref("RecordId"), unique=True),
            "reason": _string(),
        },
        ["set_id", "ordinal", "start_ms", "end_ms", "side", "status", "countable"],
    )
    defs["phase"] = _event_record(
        "phase",
        "A repetition phase with explicit boundary errors. pending is a valid unavailable state.",
        {
            "rep_id": _ref("RecordId"),
            "phase_type": _string("Canonical phase label; e.g. concentric/eccentric or a project-defined label."),
            "start_ms": MS,
            "end_ms": MS,
            "start_error_ms": _number("Half-width of the start-boundary uncertainty on the session timeline.", minimum=0),
            "end_error_ms": _number("Half-width of the end-boundary uncertainty on the session timeline.", minimum=0),
            "status": _enum(values(PhaseStatus)),
            "supersedes": _array(_ref("RecordId"), unique=True),
            "replaced_by": _array(_ref("RecordId"), unique=True),
            "reason": _string(),
        },
        [
            "rep_id",
            "phase_type",
            "start_ms",
            "end_ms",
            "start_error_ms",
            "end_error_ms",
            "status",
        ],
    )
    defs["rest_interval"] = _event_record(
        "rest_interval",
        "The interval after one motion ends and before the next one starts; it is not a phase.",
        {
            "after_rep_id": _ref("RecordId"),
            "before_rep_id": _nullable_string(),
            "start_ms": MS,
            "end_ms": _nullable_number(),
            "start_error_ms": _number(minimum=0),
            "end_error_ms": _number(minimum=0),
            "status": _enum(values(RestIntervalStatus)),
            "reason": _string(),
        },
        ["after_rep_id", "start_ms", "status"],
    )
    defs["prediction"] = _event_record(
        "prediction",
        "A model prediction kept separate from observations and user goals.",
        {
            "target_type": _enum(values(PredictionTargetType)),
            "target_id": _nullable_string(),
            "window": _ref("Interval"),
            "prediction_key": _string(),
            "value": _nullable_number(),
            "unit": _enum(values(Unit)),
            "confidence": QUALITY,
            "status": _enum(values(AvailabilityStatus)),
            "reason": _string(),
            "model_manifest_id": _ref("RecordId"),
            "model_version": _string(),
            "feature_version": _string(),
        },
        [
            "target_type",
            "prediction_key",
            "value",
            "unit",
            "confidence",
            "status",
            "model_manifest_id",
            "model_version",
            "feature_version",
        ],
    )
    defs["device"] = _make_record(
        "device",
        "A physical acquisition device; capability and binding are recorded separately.",
        {
            "kind": _enum(values(DeviceKind)),
            "label": _string(),
            "manufacturer": _string(),
            "model": _string(),
            "serial": _string(),
            "notes": _string(),
        },
        ["kind"],
    )
    defs["binding_segment"] = _make_record(
        "binding_segment",
        "A placement, person and orientation binding. Any change requires a new segment.",
        {
            "device_id": _ref("RecordId"),
            "session_id": _ref("RecordId"),
            "subject_id": _string(),
            "body_site": _string("Body/placement site; canonical examples document in INTERFACES.md."),
            "side": _enum(values(Side)),
            "placement_orientation": _string("Device orientation/placement label."),
            "started_at_ms": MS,
            "ended_at_ms": _nullable_number(),
            "calibration_id": _nullable_string(),
        },
        [
            "device_id",
            "session_id",
            "subject_id",
            "body_site",
            "side",
            "placement_orientation",
            "started_at_ms",
        ],
    )
    defs["clock_segment"] = _event_record(
        "clock_segment",
        "An affine device-to-session clock map valid on one session-time interval.",
        {
            "session_id": _ref("RecordId"),
            "device_id": _ref("RecordId"),
            "sequence": _integer("Monotone clock-segment sequence for this device and session.", minimum=0),
            "device_time_origin_us": US_STRING,
            "session_time_origin_ms": MS,
            "rate": _number("Device seconds per session second; dimensionless and > 0.", exclusive_minimum=0),
            "residual_bound_ms": _number("Fit residual bound in session ms.", minimum=0),
            "valid_from_ms": MS,
            "valid_to_ms": _nullable_number("Exclusive end of this clock segment; null while open."),
            "supersedes_clock_segment_id": _nullable_string(),
            "method": {"type": "string", "const": "affine"},
            "notes": _string(),
        },
        [
            "session_id",
            "device_id",
            "sequence",
            "device_time_origin_us",
            "session_time_origin_ms",
            "rate",
            "residual_bound_ms",
            "valid_from_ms",
            "method",
        ],
    )
    defs["signal_stream"] = _make_record(
        "signal_stream",
        "Metadata for one native channel. Samples themselves are referenced by SignalSlice, not embedded.",
        {
            "device_id": _ref("RecordId"),
            "binding_segment_id": _ref("RecordId"),
            "session_id": _ref("RecordId"),
            "clock_segment_id": _ref("RecordId"),
            "channel": _string("Native channel token, e.g. emg_raw, acc_x, gyro_z, flex_1, rgb."),
            "modality": _enum(values(Modality)),
            "unit": _enum(values(Unit)),
            "sample_rate_hz": _number("Native nominal sampling rate in Hz.", exclusive_minimum=0),
            "grid_origin_device_us": US_STRING,
        },
        [
            "device_id",
            "binding_segment_id",
            "session_id",
            "clock_segment_id",
            "channel",
            "modality",
            "unit",
            "sample_rate_hz",
            "grid_origin_device_us",
        ],
    )
    defs["signal_slice"] = _make_record(
        "signal_slice",
        "A half-open sample slice in one stream/clock/continuity. It never embeds large arrays.",
        {
            "stream_id": _ref("RecordId"),
            "clock_segment_id": _ref("RecordId"),
            "continuity_id": _string("Id of one uninterrupted sampling run."),
            "start_sample_index": _integer(minimum=0, maximum=MAX_SAFE_JSON_INTEGER),
            "end_sample_index": _integer(minimum=1, maximum=MAX_SAFE_JSON_INTEGER),
            "start_ms": MS,
            "end_ms": MS,
            "available_at_ms": MS,
            "revision_time_ms": MS,
        },
        [
            "stream_id",
            "clock_segment_id",
            "continuity_id",
            "start_sample_index",
            "end_sample_index",
            "start_ms",
            "end_ms",
            "available_at_ms",
            "revision_time_ms",
        ],
    )
    defs["gap"] = _event_record(
        "gap",
        "A confirmed/declared discontinuity. A discontinuity cuts windows; it is not sampled over.",
        {
            "stream_id": _ref("RecordId"),
            "clock_segment_id": _ref("RecordId"),
            "continuity_id": _string(),
            "start_ms": MS,
            "end_ms": MS,
            "start_sample_index": _integer(minimum=0, maximum=MAX_SAFE_JSON_INTEGER),
            "end_sample_index": _integer(minimum=1, maximum=MAX_SAFE_JSON_INTEGER),
            "reason": _enum(values(GapReason)),
            "confirmed": {"type": "boolean"},
        },
        [
            "stream_id",
            "clock_segment_id",
            "continuity_id",
            "start_ms",
            "end_ms",
            "start_sample_index",
            "end_sample_index",
            "reason",
            "confirmed",
        ],
    )
    defs["calibration"] = _event_record(
        "calibration",
        "A versioned calibration for a binding; parameters remain opaque to the contract layer.",
        {
            "device_id": _ref("RecordId"),
            "binding_segment_id": _ref("RecordId"),
            "session_id": _ref("RecordId"),
            "calibration_version": _string("Version label for this calibration definition."),
            "method": _string(),
            "parameters": {"type": "object", "description": "Method-specific JSON parameters."},
            "uncertainty": _ref("Uncertainty"),
            "valid_from_ms": MS,
            "valid_to_ms": _nullable_number(),
            "status": _enum(values(CalibrationStatus)),
        },
        [
            "device_id",
            "binding_segment_id",
            "session_id",
            "calibration_version",
            "method",
            "parameters",
            "valid_from_ms",
            "status",
        ],
    )
    defs["coverage_boundary"] = _make_record(
        "coverage_boundary",
        "Continuous sampling coverage right bound for one stream, clock segment and continuity.",
        {
            "source_ids": _array(_ref("RecordId"), min_items=1, unique=True),
            "stream_id": _ref("RecordId"),
            "clock_segment_id": _ref("RecordId"),
            "continuity_id": _string(),
            "first_sample_index": _integer(minimum=0, maximum=MAX_SAFE_JSON_INTEGER),
            "sample_count": _integer("Number of consecutive samples covered from first_sample_index.", minimum=0, maximum=MAX_SAFE_JSON_INTEGER),
            "coverage_right_ms": MS,
            "available_at_ms": MS,
            "revision_time_ms": MS,
        },
        [
            "source_ids",
            "stream_id",
            "clock_segment_id",
            "continuity_id",
            "first_sample_index",
            "sample_count",
            "coverage_right_ms",
            "available_at_ms",
            "revision_time_ms",
        ],
    )
    defs["watermark"] = _make_record(
        "watermark",
        "Path-level minimum of the required stream coverage right bounds; never a last-sample time.",
        {
            "source_ids": _array(_ref("RecordId"), min_items=1, unique=True),
            "session_id": _ref("RecordId"),
            "path_id": _string("Detection path id owned by the scheduler."),
            "required_stream_ids": _array(_ref("RecordId"), min_items=1, unique=True),
            "coverage_ids": _array(_ref("RecordId"), min_items=1, unique=True),
            "watermark_ms": MS,
            "available_at_ms": MS,
            "revision_time_ms": MS,
            "note": _string(),
        },
        [
            "source_ids",
            "session_id",
            "path_id",
            "required_stream_ids",
            "coverage_ids",
            "watermark_ms",
            "available_at_ms",
            "revision_time_ms",
        ],
    )
    defs["capability"] = _event_record(
        "capability",
        "A task-path capability declaration bound to one device, binding or measurement.",
        {
            "capability": _string("Capability/task-path id."),
            "task": _string("Optional task name this capability serves."),
            "target_type": _enum(values(CapabilityTargetType)),
            "target_id": _ref("RecordId"),
            "status": _enum(values(CapabilityStatus)),
            "reason": _string(),
            "evidence_ids": _array(_ref("RecordId"), unique=True),
            "modalities": _array(_enum(values(Modality)), unique=True),
            "body_sites": _array(_string("Canonical body-site token; free-form outside the documented examples."), unique=True),
            "sides": _array(_enum(values(Side)), unique=True),
            "valid_from_ms": MS,
            "valid_to_ms": _nullable_number(),
            "min_quality": QUALITY,
            "requirements": {"type": "object", "description": "Scheduler-owned requirement projection."},
        },
        ["capability", "target_type", "target_id", "status"],
    )
    defs["quality_flag"] = _event_record(
        "quality_flag",
        "An event recording a quality/contact concern and its affected records.",
        {
            "code": _string("Stable quality code, e.g. low_snr or contact_artifact."),
            "severity": _enum(values(QualitySeverity)),
            "status": _enum(values(QualityFlagStatus)),
            "quality": QUALITY,
            "reason": _string(),
            "affected_ids": _array(_ref("RecordId"), min_items=1, unique=True),
            "metric_keys": _array(_string(), unique=True),
        },
        ["code", "severity", "status", "reason", "affected_ids"],
    )
    defs["candidate"] = _event_record(
        "candidate",
        "A detection candidate or split child. Lineage replaces counting, never merges it.",
        {
            "kind": _string("Candidate kind, e.g. repetition, activity, visual_repetition."),
            "side": _enum(values(Side)),
            "source_path": _string("Detection/modality path that produced the candidate."),
            "start_ms": MS,
            "end_ms": MS,
            "score": QUALITY,
            "status": _enum(values(CandidateStatus)),
            "countable": {"type": "boolean"},
            "evidence_ids": _array(_ref("RecordId"), unique=True),
            "supersedes": _array(_ref("RecordId"), unique=True),
            "replaced_by": _array(_ref("RecordId"), unique=True),
            "reason": _string(),
        },
        [
            "kind",
            "side",
            "source_path",
            "start_ms",
            "end_ms",
            "score",
            "status",
            "countable",
        ],
    )
    defs["evidence"] = _event_record(
        "evidence",
        "Evidence for a candidate/metric/review. Optional evidence may be explicitly unavailable.",
        {
            "kind": _string("Evidence family, e.g. visual_candidate, pose_review, whole_session_emg_features."),
            "subject_ids": _array(_ref("RecordId"), unique=True),
            "interval": _ref("Interval"),
            "quality": QUALITY,
            "status": _enum(values(AvailabilityStatus)),
            "reason": _string(),
            "payload": {"type": "object", "description": "Evidence-specific JSON, versioned by feature_spec when relevant."},
            "feature_spec": _ref("FeatureSpec"),
        },
        ["kind", "status"],
    )
    defs["metric"] = _event_record(
        "metric",
        "A generic scoped measurement/derived metric. Missing values are null with a specific reason.",
        {
            "metric_key": _string(),
            "value": _nullable_number(),
            "unit": _enum(values(Unit)),
            "quality": QUALITY,
            "status": _enum(values(AvailabilityStatus)),
            "reason": _string(),
            "scope": _ref("MetricScope"),
            "coverage": QUALITY,
            "uncertainty": _ref("Uncertainty"),
            "version": _string("Metric definition/algorithm version."),
        },
        [
            "metric_key",
            "value",
            "unit",
            "quality",
            "status",
            "scope",
            "version",
        ],
    )
    defs["reference_snapshot"] = _event_record(
        "reference_snapshot",
        "An immutable personal-reference snapshot as visible at as_of_ms.",
        {
            "subject_id": _string(),
            "context_key": _string(),
            "as_of_ms": MS,
            "snapshot_version": _string(pattern=SEMVER),
            "entries": _array(_ref("SnapshotEntry"), min_items=1),
        },
        ["subject_id", "context_key", "as_of_ms", "snapshot_version", "entries"],
    )
    defs["feedback"] = _event_record(
        "feedback",
        "A user-visible prompt/unprompt event. Historical prompts are never rewritten in place.",
        {
            "feedback_key": _string(),
            "message": _string(),
            "channel": _enum(values(FeedbackChannel)),
            "status": _enum(values(FeedbackStatus)),
            "priority": _integer(minimum=0),
            "rep_id": _nullable_string(),
            "reference_snapshot_id": _nullable_string(),
            "basis_evidence_ids": _array(_ref("RecordId"), unique=True),
            "supersedes_feedback_id": _nullable_string(),
            "reason": _string(),
        },
        ["feedback_key", "message", "channel", "status", "priority"],
    )
    defs["revision_event"] = _event_record(
        "revision_event",
        "An audit event for a commit/revision/supersession of another record.",
        {
            "target_id": _ref("RecordId"),
            "target_record_type": _string("record_type of the target."),
            "from_revision": _integer(minimum=0),
            "to_revision": _integer(minimum=1),
            "change_kind": _enum(values(RevisionChangeKind)),
            "reason": _string(),
        },
        ["target_id", "target_record_type", "from_revision", "to_revision", "change_kind", "reason"],
    )
    defs["measurement"] = _event_record(
        "measurement",
        "A standalone measurement (for example body weight or a balance window). It may have no repetition.",
        {
            "measurement_type": _string(),
            "subject_id": _string(),
            "session_id": _nullable_string(),
            "device_id": _nullable_string(),
            "binding_segment_id": _nullable_string(),
            "support_window_id": _nullable_string(),
            "interval": _ref("Interval"),
            "value": _nullable_number(),
            "unit": _enum(values(Unit)),
            "quality": QUALITY,
            "status": _enum(values(AvailabilityStatus)),
            "reason": _string(),
            "version": _string(),
        },
        ["measurement_type", "quality", "status", "version"],
    )
    defs["support_window"] = _event_record(
        "support_window",
        "A read-only support/load window reference; no scale algorithm is implemented by A01.",
        {
            "session_id": _nullable_string(),
            "start_ms": MS,
            "end_ms": MS,
            "measurement_ids": _array(_ref("RecordId"), min_items=1, unique=True),
            "status": _enum(values(WindowStatus)),
            "quality": QUALITY,
            "coverage": QUALITY,
            "reason": _string(),
        },
        ["start_ms", "end_ms", "measurement_ids", "status"],
    )
    defs["bilateral_group"] = _event_record(
        "bilateral_group",
        (
            "One bilateral parent linking exactly two side members. Member records keep their own "
            "boundaries; the parent is one aggregate event, never two counts."
        ),
        {
            "group_event_id": _string("Stable group key shared by downstream projections."),
            "role": {"type": "string", "const": "bilateral_parent"},
            "member_ids": _array(_ref("RecordId"), min_items=2, max_items=2, unique=True),
            "member_roles": {
                "type": "object",
                "description": "Mapping member_id -> left|right; covers exactly member_ids.",
                "propertyNames": {"type": "string"},
                "additionalProperties": {"type": "string", "enum": ["left", "right"]},
                "minProperties": 2,
                "maxProperties": 2,
            },
            "start_ms": MS,
            "end_ms": MS,
            "status": _enum(values(BilateralStatus)),
            "counts_as_single_event": {"type": "boolean"},
            "reason": _string(),
        },
        [
            "group_event_id",
            "role",
            "member_ids",
            "member_roles",
            "start_ms",
            "end_ms",
            "status",
            "counts_as_single_event",
        ],
    )
    defs["model_manifest"] = _make_record(
        "model_manifest",
        "Versioned model/feature manifest. A17 must reject a mismatched profile, scope or version path.",
        {
            "model_id": _string(),
            "model_version": _string(pattern=SEMVER),
            "model_kind": _enum(values(ModelKind)),
            "runtime": _enum(values(ModelRuntime)),
            "feature_id": _string(),
            "feature_version": _string(pattern=SEMVER),
            "feature_scope": _enum(values(FeatureScope)),
            "mdf_profile": _enum(values(MdfProfile)),
            "branch": _enum(values(SignalBranch)),
            "sampling_rate_hz": _number(exclusive_minimum=0),
            "window_type": _string(),
            "window_samples": _integer(minimum=1),
            "overlap_samples": _integer(minimum=0),
            "band_hz": _array(_number(exclusive_minimum=0), min_items=2, max_items=2),
            "algorithm_version": _string(),
            "output_classes": _array(_string(), unique=True),
            "weights_sha256": _string(pattern=SHA256),
            "notes": _string(),
        },
        [
            "model_id",
            "model_version",
            "model_kind",
            "runtime",
            "feature_id",
            "feature_version",
            "feature_scope",
            "mdf_profile",
            "branch",
            "sampling_rate_hz",
            "window_type",
            "window_samples",
            "overlap_samples",
            "band_hz",
            "algorithm_version",
        ],
    )
    return defs


def _definition_name(record_type: str) -> str:
    return "".join(part.capitalize() for part in record_type.split("_")) + "Record"


def build_contract_schema() -> dict[str, Any]:
    """Build the full JSON Schema document."""

    record_defs = build_record_definitions()
    helper_names = {"Interval", "RecordId", "Uncertainty", "MetricScope", "FeatureSpec", "SnapshotEntry", "Plan"}
    helpers = {name: defs for name, defs in record_defs.items() if name in helper_names}
    records: dict[str, dict[str, Any]] = {}
    refs: list[dict[str, str]] = []
    for record_type, definition in record_defs.items():
        if record_type in helper_names:
            continue
        def_name = _definition_name(record_type)
        records[def_name] = definition
        refs.append({"$ref": f"#/$defs/{def_name}"})
    all_defs = {**helpers, **records}
    return {
        "$schema": JSON_SCHEMA_DIALECT,
        "$id": SCHEMA_ID,
        "title": f"SmartMuscle contract v{CONTRACT_VERSION} record",
        "description": (
            "Single-record schema. Validate a collection with validate_records for "
            "cross-record references, lineage and interval rules."
        ),
        "type": "object",
        "oneOf": refs,
        "$defs": all_defs,
    }


def record_definition_name(record_type: str) -> str:
    return _definition_name(record_type)


def schema_path() -> Path:
    return Path(__file__).resolve().parents[2] / "contracts" / "v1" / "schema" / "contract.schema.json"


def load_contract_schema() -> dict[str, Any]:
    """Load the committed schema file (the wire contract)."""

    with schema_path().open("r", encoding="utf-8") as handle:
        return json.load(handle)


def schema_for(record_type: str | None = None) -> dict[str, Any]:
    """Return a detached schema (full contract or one record definition).

    The returned dict is a copy; callers may not mutate the cached schema.
    """

    schema = load_contract_schema()
    if record_type is None:
        return copy.deepcopy(schema)
    name = record_definition_name(record_type)
    if name not in schema.get("$defs", {}):
        raise KeyError(f"unknown record_type: {record_type!r}")
    definition = copy.deepcopy(schema["$defs"][name])
    definition.setdefault("$defs", copy.deepcopy(schema["$defs"]))
    definition["$schema"] = JSON_SCHEMA_DIALECT
    definition["$id"] = f"{SCHEMA_ID}:{record_type}"
    return definition


def write_contract_schema(path: str | Path | None = None) -> Path:
    """Generate the checked-in schema document; used by the A01 generator script."""

    destination = Path(path) if path is not None else schema_path()
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(
        json.dumps(build_contract_schema(), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return destination


__all__ = [
    "CONTRACT_VERSION",
    "JSON_SCHEMA_DIALECT",
    "MAX_SAFE_JSON_INTEGER",
    "SCHEMA_ID",
    "SUPPORTED_SCHEMA_VERSIONS",
    "build_contract_schema",
    "build_record_definitions",
    "load_contract_schema",
    "record_definition_name",
    "schema_for",
    "schema_path",
    "write_contract_schema",
]
