"""Public finite vocabularies for the SmartMuscle v1 record contract.

The string values in this module are the wire values used by JSON.  They are
also the source used to generate ``contracts/v1/schema/contract.schema.json``
and are intentionally small, stable vocabularies rather than algorithm tuning
parameters.
"""

from __future__ import annotations

from enum import StrEnum


class Side(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    MIDLINE = "midline"
    UNKNOWN = "unknown"
    NOT_APPLICABLE = "not_applicable"


class SessionStatus(StrEnum):
    PLANNED = "planned"
    ACTIVE = "active"
    COMPLETED = "completed"
    ABORTED = "aborted"


class SetStatus(StrEnum):
    PLANNED = "planned"
    ACTIVE = "active"
    COMPLETED = "completed"
    ABORTED = "aborted"


class RepetitionStatus(StrEnum):
    PROVISIONAL = "provisional"
    CONFIRMED = "confirmed"
    SUPERSEDED = "superseded"
    RETRACTED = "retracted"


class PhaseStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    SUPERSEDED = "superseded"


class RestIntervalStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"


class AvailabilityStatus(StrEnum):
    """The common availability state for measurements and derived records."""

    AVAILABLE = "available"
    UNAVAILABLE = "unavailable"
    PENDING = "pending"


class CandidateStatus(StrEnum):
    TENTATIVE = "tentative"
    PENDING = "pending"
    CONFIRMED = "confirmed"
    REJECTED = "rejected"
    SUPERSEDED = "superseded"


class CapabilityStatus(StrEnum):
    SUPPORTED = "supported"
    DEGRADED = "degraded"
    UNSUPPORTED = "unsupported"
    UNVERIFIED = "unverified"


class CapabilityTargetType(StrEnum):
    DEVICE = "device"
    BINDING_SEGMENT = "binding_segment"
    MEASUREMENT = "measurement"


class QualitySeverity(StrEnum):
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"


class QualityFlagStatus(StrEnum):
    ACTIVE = "active"
    CLEARED = "cleared"


class FeedbackStatus(StrEnum):
    ISSUED = "issued"
    SUPERSEDED = "superseded"
    WITHDRAWN = "withdrawn"


class FeedbackChannel(StrEnum):
    APP = "app"
    AUDIO = "audio"
    HAPTIC = "haptic"
    TEXT = "text"


class RevisionChangeKind(StrEnum):
    CREATED = "created"
    REVISED = "revised"
    SUPERSEDED = "superseded"
    RETRACTED = "retracted"
    RECOMPUTED = "recomputed"


class CalibrationStatus(StrEnum):
    VALID = "valid"
    INVALID = "invalid"
    PENDING = "pending"


class DeviceKind(StrEnum):
    EMG_NODE = "emg_node"
    IMU = "imu"
    FLEX = "flex"
    CAMERA = "camera"
    ENCODER = "encoder"
    SCALE = "scale"
    HEART_RATE = "heart_rate"
    OTHER = "other"


class Modality(StrEnum):
    EMG = "emg"
    IMU = "imu"
    FLEX = "flex"
    VIDEO = "video"
    ENCODER = "encoder"
    SCALE = "scale"
    HEART_RATE = "heart_rate"
    OTHER = "other"


class GapReason(StrEnum):
    MISSING_DEVICE = "missing_device"
    PACKET_LOSS = "packet_loss"
    CLOCK_RESET = "clock_reset"
    QUALITY_REJECT = "quality_reject"
    STREAM_END = "stream_end"
    OTHER = "other"


class BilateralStatus(StrEnum):
    PENDING = "pending"
    CONFIRMED = "confirmed"
    SUPERSEDED = "superseded"


class WindowStatus(StrEnum):
    AVAILABLE = "available"
    PENDING = "pending"
    UNAVAILABLE = "unavailable"


class PredictionTargetType(StrEnum):
    SESSION = "session"
    SET = "set"
    REP = "rep"
    PHASE = "phase"
    WINDOW = "window"
    MEASUREMENT = "measurement"


class MeasurementComparator(StrEnum):
    GTE = "gte"
    LTE = "lte"
    EQ = "eq"
    RANGE = "range"


class ModelKind(StrEnum):
    REPETITION_CLASSIFIER = "repetition_classifier"
    ACTIVITY_DETECTOR = "activity_detector"
    PHASE_SEGMENTER = "phase_segmenter"
    QUALITY_MODEL = "quality_model"
    OTHER = "other"


class ModelRuntime(StrEnum):
    PYTHON_REFERENCE = "python_reference"
    APP_JS = "app_js"
    SHARED = "shared"


class MdfProfile(StrEnum):
    HISTORY_BIN256 = "history_bin256"
    APP_LEGACY = "app_legacy"
    WELCH_V04 = "welch_v04"


class FeatureScope(StrEnum):
    WHOLE_SESSION = "whole_session"
    PHASE = "phase"
    REP = "rep"
    WINDOW = "window"
    MEASUREMENT = "measurement"


class SignalBranch(StrEnum):
    RAW = "raw"
    FILTERED = "filtered"


class Unit(StrEnum):
    """Canonical units accepted by v1.

    ``uV`` is the ASCII token for microvolts (10^-6 V).  It is deliberately
    distinct from ``mV``.  ``1`` denotes a dimensionless ratio; ``%`` is a
    percentage in [0, 100].  Use of a token outside this list is an error, not
    an invitation to silently reinterpret it.
    """

    ONE = "1"
    PERCENT = "%"
    MILLISECOND = "ms"
    SECOND = "s"
    HERTZ = "Hz"
    MICROVOLT = "uV"
    MILLIVOLT = "mV"
    ACCELERATION = "m/s^2"
    ANGULAR_VELOCITY = "rad/s"
    MAGNETIC_FIELD = "uT"
    ADC_CODE = "ADC"
    DEGREE = "deg"
    DEGREE_PER_SECOND = "deg/s"
    MILLIMETRE = "mm"
    CENTIMETRE = "cm"
    METRE = "m"
    METRE_PER_SECOND = "m/s"
    NEWTON = "N"
    NEWTON_METRE = "N*m"
    KILOGRAM = "kg"
    PIXEL = "px"
    FRAME = "frame"
    COUNT = "count"
    REPETITION = "rep"
    DECIBEL = "dB"
    BEATS_PER_MINUTE = "bpm"
    STEP = "step"


# Dimension groups are documentation/quality metadata.  They are intentionally
# not used to infer a physical formula from a string; algorithms must choose
# their own expected unit explicitly.
UNIT_DIMENSIONS: dict[str, str] = {
    Unit.ONE: "dimensionless",
    Unit.PERCENT: "dimensionless",
    Unit.MILLISECOND: "time",
    Unit.SECOND: "time",
    Unit.HERTZ: "frequency",
    Unit.MICROVOLT: "voltage",
    Unit.MILLIVOLT: "voltage",
    Unit.ACCELERATION: "acceleration",
    Unit.ANGULAR_VELOCITY: "angular_velocity",
    Unit.MAGNETIC_FIELD: "magnetic_field",
    Unit.ADC_CODE: "adc_code",
    Unit.DEGREE: "angle",
    Unit.DEGREE_PER_SECOND: "angular_velocity",
    Unit.MILLIMETRE: "length",
    Unit.CENTIMETRE: "length",
    Unit.METRE: "length",
    Unit.METRE_PER_SECOND: "speed",
    Unit.NEWTON: "force",
    Unit.NEWTON_METRE: "torque",
    Unit.KILOGRAM: "mass",
    Unit.PIXEL: "image_coordinate",
    Unit.FRAME: "video_frame_count",
    Unit.COUNT: "count",
    Unit.REPETITION: "count",
    Unit.DECIBEL: "log_ratio",
    Unit.BEATS_PER_MINUTE: "rate",
    Unit.STEP: "count",
}


def values(enum_type: type[StrEnum]) -> list[str]:
    """Return wire values for a StrEnum in declaration order."""

    return [member.value for member in enum_type]

