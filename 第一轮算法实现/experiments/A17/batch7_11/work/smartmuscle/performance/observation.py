"""Build an A16 observation candidate from an A14 velocity-loss result.

A14 never calls ``CoachingLedger.update_reference`` itself.  After the
current repetition has been confirmed and after its as-of calculation, the
caller may hand the mapping returned here to A16
``CoachingLedger.update_reference(rep)``.  The mapping copies the observed
concentric mean velocity; nothing is written back to the snapshot used for
this calculation.
"""

from __future__ import annotations

from typing import Any, Mapping

from .errors import PerformanceInputError
from .types import VELOCITY_METRIC_KEY, VELOCITY_UNIT
from .util import get_field, is_number, safe_token


def build_reference_observation(
    result: Any,
    *,
    available_at_ms: float,
    conditions: Mapping[str, Any] | None = None,
    day_id: str | None = None,
    subject_id: str | None = None,
    observation_id: str | None = None,
    revision: int | None = None,
    event_time_ms: float | None = None,
    event_version: str | None = None,
) -> dict[str, Any] | None:
    """Return one A16 observation mapping, or ``None`` if velocity is unavailable.

    ``available_at_ms`` is the session-ms time at which the current rep's
    evidence actually became visible (caller supplies it; default is not
    invented).  ``conditions`` should be the tempo-profile current conditions
    (the 10 keys) so A16's condition gate can match.
    """

    status = get_field(result, "status", None)
    value = get_field(result, "current_velocity_mps", None)
    rep_id = get_field(result, "rep_id", None)
    if status != "available" or not is_number(value) or not rep_id:
        return None
    if not is_number(available_at_ms):
        raise PerformanceInputError("invalid_available_at_ms", "available_at_ms must be a finite number")
    available = float(available_at_ms)

    raw_revision = revision if revision is not None else get_field(result, "revision", None)
    if raw_revision is None:
        raw_revision = 1
    if isinstance(raw_revision, bool) or not isinstance(raw_revision, int) or raw_revision < 1:
        raise PerformanceInputError("invalid_revision", "revision must be an integer >= 1")

    rep_text = str(rep_id)
    phase_end = get_field(result, "phase_end_ms", None)
    event_time = event_time_ms if event_time_ms is not None else phase_end
    if not is_number(event_time):
        event_time = available
    event_time_f = float(event_time)
    if available < event_time_f:
        raise PerformanceInputError(
            "available_before_event", "available_at_ms must not precede event_time_ms"
        )

    version_text = event_version or f"{rep_text}@{raw_revision}"
    default_id = (
        f"a14-{safe_token(rep_text)}-{VELOCITY_METRIC_KEY}-r{raw_revision}"
    )
    quality = get_field(result, "quality", None)
    observation: dict[str, Any] = {
        "observation_id": observation_id or default_id,
        "rep_id": rep_text,
        "revision": int(raw_revision),
        "event_version": version_text,
        "phase": "concentric",
        "metric_key": VELOCITY_METRIC_KEY,
        "domain": "tempo",
        "value": float(value),
        "unit": VELOCITY_UNIT,
        "quality": float(quality) if is_number(quality) else None,
        "status": "available",
        "valid": True,
        "event_time_ms": event_time_f,
        "available_at_ms": available,
        "measurement_definition": get_field(result, "measurement_definition", None),
        "set_id": get_field(result, "set_id", None),
        "session_id": get_field(result, "session_id", None),
    }
    if day_id is not None:
        observation["day_id"] = day_id
    if subject_id is not None:
        observation["subject_id"] = subject_id
    if conditions is not None:
        observation["conditions"] = dict(conditions)
    return observation


__all__ = ["build_reference_observation"]
