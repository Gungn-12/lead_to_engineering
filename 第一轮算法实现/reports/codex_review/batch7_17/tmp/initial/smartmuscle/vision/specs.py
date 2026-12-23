"""Coordinate, view and action-metric conventions owned by A13.

The five A10 class names are consumed read-only as *input strings*; A13 never
produces a class prediction.  Only camera positions listed here are treated
as validated for amplitude judgement in batch 5.
"""

from __future__ import annotations

SIDE_VALUES = ("left", "right")

SAGITTAL_VIEWS = frozenset(
    {"side", "sagittal", "left_side", "right_side", "sagittal_plane", "side_view"}
)
FRONTAL_VIEWS = frozenset(
    {"front", "back", "frontal", "anterior", "posterior", "front_view", "back_view"}
)

PROJECTION_SAGITTAL = "sagittal"
PROJECTION_FRONTAL = "frontal"
PROJECTION_UNKNOWN = "unknown"

# metric key -> (value field, confidence field, unit)
METRIC_FIELDS: dict[str, tuple[str, str, str]] = {
    "elbow_angle_deg": ("elbow_angle_deg", "elbow_confidence", "deg"),
    "upper_arm_trunk_deg": ("upper_arm_trunk_deg", "upper_arm_trunk_confidence", "deg"),
    "wrist_above_shoulder": ("wrist_above_shoulder", "wrist_confidence", "1"),
}

# metric key -> turning-point polarity: elbow flexes down then extends up.
SIGNAL_CYCLE: dict[str, str] = {
    "elbow_angle_deg": "high_low_high",
    "upper_arm_trunk_deg": "low_high_low",
    "wrist_above_shoulder": "low_high_low",
}

SIGNAL_ABBREV = {
    "elbow_angle_deg": "elb",
    "upper_arm_trunk_deg": "uat",
    "wrist_above_shoulder": "was",
}

SIGNAL_QUALIFIED_PROJECTIONS: dict[str, frozenset[str]] = {
    "elbow_angle_deg": frozenset({PROJECTION_SAGITTAL}),
    "upper_arm_trunk_deg": frozenset({PROJECTION_FRONTAL}),
    "wrist_above_shoulder": frozenset({PROJECTION_FRONTAL, PROJECTION_SAGITTAL}),
}

A10_CLASSES = ("bench", "curl", "fly", "lateral_raise", "shoulder_press")

ACTION_METRIC: dict[str, str | None] = {
    "curl": "elbow_angle_deg",
    "lateral_raise": "upper_arm_trunk_deg",
    "shoulder_press": "wrist_above_shoulder",
    "bench": None,
    "fly": None,
}

ACTION_VIEWS: dict[str, frozenset[str]] = {
    "curl": frozenset({PROJECTION_SAGITTAL}),
    "lateral_raise": frozenset({PROJECTION_FRONTAL}),
    "shoulder_press": frozenset({PROJECTION_FRONTAL, PROJECTION_SAGITTAL}),
    "bench": frozenset(),
    "fly": frozenset(),
}

METRIC_LABELS = {
    "elbow_angle_deg": "interior shoulder-elbow-wrist angle",
    "upper_arm_trunk_deg": "angle between shoulder->elbow and shoulder->hip",
    "wrist_above_shoulder": "(shoulder_y - wrist_y) / body_scale, image y-down, positive = wrist above shoulder",
}


def normalize_view(view: object) -> tuple[str, str]:
    """Return ``(normalized_view_text, projection)`` without guessing a view."""

    text = str(view).strip().lower().replace(" ", "_").replace("-", "_")
    if not text:
        return "", PROJECTION_UNKNOWN
    if text in SAGITTAL_VIEWS:
        return text, PROJECTION_SAGITTAL
    if text in FRONTAL_VIEWS:
        return text, PROJECTION_FRONTAL
    if text.endswith("_side") and text[:-5] in {"left", "right", "sagittal"}:
        return text, PROJECTION_SAGITTAL
    return text, PROJECTION_UNKNOWN


def normalize_side(side: object) -> str:
    from .errors import VisionInputError

    text = str(side).strip().lower() if side is not None else ""
    if text not in SIDE_VALUES:
        raise VisionInputError("invalid_side", f"side must be one of {SIDE_VALUES}, got {side!r}")
    return text


__all__ = [
    "SIDE_VALUES",
    "SAGITTAL_VIEWS",
    "FRONTAL_VIEWS",
    "PROJECTION_SAGITTAL",
    "PROJECTION_FRONTAL",
    "PROJECTION_UNKNOWN",
    "METRIC_FIELDS",
    "SIGNAL_CYCLE",
    "SIGNAL_ABBREV",
    "SIGNAL_QUALIFIED_PROJECTIONS",
    "A10_CLASSES",
    "ACTION_METRIC",
    "ACTION_VIEWS",
    "METRIC_LABELS",
    "normalize_view",
    "normalize_side",
]
