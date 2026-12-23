"""Small state-free input/output types for the A05 quality entries."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Sequence

import math


@dataclass(frozen=True)
class TimeWindow:
    """Half-open session-time interval [start_ms, end_ms)."""

    start_ms: float
    end_ms: float

    def __post_init__(self) -> None:
        for name, value in (("start_ms", self.start_ms), ("end_ms", self.end_ms)):
            try:
                finite = math.isfinite(float(value))
            except (TypeError, ValueError):
                finite = False
            if not finite:
                raise ValueError(f"{name} must be a finite session-time number")
        if self.start_ms < 0 or self.end_ms <= self.start_ms:
            raise ValueError("TimeWindow requires 0 <= start_ms < end_ms")
        object.__setattr__(self, "start_ms", float(self.start_ms))
        object.__setattr__(self, "end_ms", float(self.end_ms))

    def overlaps(self, other: "TimeWindow") -> bool:
        return self.start_ms < other.end_ms and other.start_ms < self.end_ms

    def contains(self, other: "TimeWindow") -> bool:
        return self.start_ms <= other.start_ms and other.end_ms <= self.end_ms

    def to_dict(self) -> dict[str, float]:
        return {"start_ms": self.start_ms, "end_ms": self.end_ms}


@dataclass(frozen=True)
class RawRecording:
    """Native raw recording slices used by the given-segment assessment.

    Arrays are in their *native* grids and units:

    * ``emg_uv``: raw 500 Hz EMG in microvolts, sample period 2 ms;
    * ``accel_m_s2``: optional 100 Hz ``(N, 3)`` acceleration, m/s^2, period 10 ms;
    * ``flex_adc``: optional 50 Hz FLEX, ADC code, period 20 ms.

    ``*_start_ms`` is the session time of the first supplied sample.  Missing
    modalities are ``None``; they are never zero-filled.  ``gaps`` carry
    session-time half-open intervals in which data is not continuous; a
    feature whose dependence window crosses one is disabled.  The flags let
    an upstream acquisition/quality layer mark known saturation without
    guessing a hardware rail from arbitrary microvolt values.
    """

    emg_uv: Sequence[float]
    emg_start_ms: float = 0.0
    accel_m_s2: Sequence[Sequence[float]] | None = None
    accel_start_ms: float = 0.0
    flex_adc: Sequence[float] | None = None
    flex_start_ms: float = 0.0
    gaps: tuple[TimeWindow, ...] = ()
    emg_saturated: bool = False
    accel_saturated: bool = False
    flex_saturated: bool = False
    source_id: str = "emg-1"
    site: str | None = None
    side: str | None = None
    session_id: str | None = None


@dataclass(frozen=True)
class RepWindow:
    """Boundary passed to ``assess_rep``; the source is explicit.

    ``boundary_source="given"`` is the only path allowed to use an external
    human/reference boundary.  ``boundary_source="a09_auto"`` is reserved for
    A09-confirmed automatic repetition boundaries in a later batch.  A model
    fitted for one boundary source is refused for the other.
    """

    start_ms: float
    end_ms: float
    rep_id: str | None = None
    boundary_source: str = "given"
    revision: int = 1
    status: str = "confirmed"

    def __post_init__(self) -> None:
        if self.boundary_source not in {"given", "a09_auto"}:
            raise ValueError("boundary_source must be 'given' or 'a09_auto'")
        if self.status not in {"confirmed", "pending", "superseded"}:
            raise ValueError("status must be confirmed, pending or superseded")
        if not math.isfinite(float(self.start_ms)) or not math.isfinite(float(self.end_ms)):
            raise ValueError("RepWindow times must be finite")
        if self.start_ms < 0 or self.end_ms <= self.start_ms:
            raise ValueError("RepWindow requires 0 <= start_ms < end_ms")
        if not isinstance(self.revision, int) or self.revision < 1:
            raise ValueError("RepWindow revision must be a positive integer")

    def to_window(self) -> TimeWindow:
        return TimeWindow(self.start_ms, self.end_ms)


@dataclass(frozen=True)
class AutoSegment:
    """Minimal A09 automatic-segment adapter for the fourth-batch entry.

    A09 has not been delivered in batch 3.  This is the deliberately small
    boundary object accepted by the reserved auto-segment entry: it carries
    the confirmed segment identity/revision and does not carry given/reference
    labels or plan bounds.
    """

    segment_id: str
    start_ms: float
    end_ms: float
    revision: int = 1
    status: str = "confirmed"
    rep_id: str | None = None

    def to_rep_window(self) -> RepWindow:
        return RepWindow(
            start_ms=self.start_ms,
            end_ms=self.end_ms,
            rep_id=self.rep_id or self.segment_id,
            boundary_source="a09_auto",
            revision=self.revision,
            status=self.status,
        )


def json_number(value: float) -> float | None:
    """Return a finite plain float or None; never leak NaN/Inf to callers."""

    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def ensure_mapping(value: Any, *, name: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{name} must be a mapping, got {type(value).__name__}")
    return value
