"""Normalise A05-style quality evidence into a phase-local gate.

``phase_features`` never decides that an EMG trace is clean on its own.  It
accepts a mapping or an A05 result object and reduces it to one of four
gates:

* ``clean``        – the phase may be analysed;
* ``contaminated`` – only the affected phase(s) are null with an artifact
  reason; other phases evaluated with another quality object stay available;
* ``unavailable``  – the quality evidence could not be established; values
  stay null with ``status="pending"``;
* ``not_assessed`` – no quality argument was supplied; values stay null with
  ``status="pending"`` and reason ``quality_not_assessed``.

The gate never modifies counts, deletes samples, or writes back to A05.
"""

from __future__ import annotations

import math
from typing import Any, Mapping

from .errors import EmgFeatureError
from .types import QualityGate

_CLEAN = {"clean", "cleared", "ok", "valid", "available", "normal", "pass", "good"}
_CONTAMINATED = {
    "contaminated",
    "suspected",
    "recovery_pending",
    "artifact",
    "suspected_contaminated",
    "invalid",
    "rejected",
}
_UNKNOWN = {
    "unavailable",
    "unknown",
    "not_assessed",
    "pending",
    "insufficient",
    "insufficient_evidence",
    "baseline_learning",
    "baseline_not_ready",
    "",
}


def _get(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _clip01(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(out):
        return None
    return min(1.0, max(0.0, out))


def _windows_of(quality: Any) -> list[tuple[float, float]]:
    raw = None
    for key in ("contaminated_windows", "affected_windows", "quality_windows"):
        item = _get(quality, key)
        if item is not None:
            raw = item
            break
    if raw is None:
        return []
    out: list[tuple[float, float]] = []
    for entry in raw:
        if isinstance(entry, Mapping):
            a, b = entry.get("start_ms"), entry.get("end_ms")
        elif isinstance(entry, (tuple, list)) and len(entry) >= 2:
            a, b = entry[0], entry[1]
        else:
            a, b = getattr(entry, "start_ms", None), getattr(entry, "end_ms", None)
        try:
            a_f, b_f = float(a), float(b)
        except (TypeError, ValueError) as exc:
            raise EmgFeatureError(
                "invalid_quality_window", f"quality window {entry!r} lacks numeric start/end"
            ) from exc
        if not (math.isfinite(a_f) and math.isfinite(b_f)) or b_f <= a_f:
            raise EmgFeatureError("invalid_quality_window", f"invalid quality window [{a_f},{b_f})")
        out.append((a_f, b_f))
    return out


def _quality_object_name(quality: Any) -> str:
    cls = type(quality).__name__
    module = type(quality).__module__
    return f"{module}.{cls}"


def parse_quality_gate(
    quality: Any,
    *,
    phase_start_ms: float,
    phase_end_ms: float,
) -> QualityGate:
    """Reduce a caller-supplied quality object to a phase-local gate."""

    if quality is None:
        return QualityGate(
            gate="not_assessed",
            status="not_assessed",
            quality=0.0,
            reason="quality_not_assessed",
            source=None,
        )

    if not isinstance(quality, Mapping) and isinstance(quality, (bool, int, float, str)):
        raise EmgFeatureError(
            "invalid_quality_argument",
            "quality must be None, an A05-style result object or a mapping; a bare number is not a quality verdict",
        )

    source = _quality_object_name(quality)
    explicit_gate = _get(quality, "gate")
    if explicit_gate in {"clean", "contaminated", "unavailable", "not_assessed"}:
        score = _clip01(_get(quality, "quality"))
        reason = _get(quality, "reason")
        if explicit_gate == "clean":
            return QualityGate("clean", "clean", 1.0 if score is None else score, reason, source)
        if explicit_gate == "contaminated":
            return QualityGate(
                "contaminated",
                "contaminated",
                0.0 if score is None else score,
                reason or "emg_artifact_suspected",
                source,
            )
        return QualityGate(
            explicit_gate,
            str(_get(quality, "status") or explicit_gate),
            0.0 if score is None else score,
            reason or ("quality_unavailable" if explicit_gate == "unavailable" else "quality_not_assessed"),
            source,
        )

    status_raw = _get(quality, "status")
    status = "" if status_raw is None else str(status_raw).strip().lower()
    reason_raw = _get(quality, "reason")
    reason = None if reason_raw in (None, "") else str(reason_raw)
    is_contaminated = _get(quality, "is_contaminated")
    probability = _get(quality, "probability")
    risk = _get(quality, "risk")

    score = _clip01(_get(quality, "quality"))
    if score is None:
        if probability is not None:
            p = _clip01(probability)
            score = None if p is None else 1.0 - p
        elif risk is not None:
            r = _clip01(risk)
            score = None if r is None else 1.0 - r

    windows = _windows_of(quality)
    matched = tuple(
        (a, b) for a, b in windows if a < float(phase_end_ms) and float(phase_start_ms) < b
    )
    overlap = bool(matched)

    if is_contaminated is True:
        gate = "contaminated"
    elif is_contaminated is False:
        gate = "contaminated" if overlap else "clean"
    elif status in _CONTAMINATED:
        gate = "contaminated" if (not windows or overlap) else "clean"
    elif status in _CLEAN:
        gate = "contaminated" if overlap else "clean"
    elif status in _UNKNOWN:
        if overlap:
            gate = "contaminated"
        elif status in {"unavailable", "insufficient", "insufficient_evidence", "baseline_learning", "baseline_not_ready"}:
            gate = "unavailable"
        else:
            gate = "not_assessed"
    else:
        gate = "unavailable"
        reason = reason or f"unknown_quality_status:{status}"

    if gate == "clean":
        return QualityGate("clean", "clean", 1.0 if score is None else score, reason, source)
    if gate == "contaminated":
        return QualityGate(
            "contaminated",
            "contaminated",
            0.0 if score is None else score,
            reason or "emg_artifact_suspected",
            source,
            matched or tuple(windows),
        )
    return QualityGate(
        gate,
        status or gate,
        0.0 if score is None else score,
        reason or ("quality_unavailable" if gate == "unavailable" else "quality_not_assessed"),
        source,
        matched,
    )


__all__ = ["parse_quality_gate"]
