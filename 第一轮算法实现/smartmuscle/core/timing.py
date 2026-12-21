"""Pure timing helpers for the shared coverage/clock contract.

The helpers in this module are contract arithmetic only.  They do not detect
activity, choose a watermark, fill gaps, filter signals or estimate a clock
fit.  A02 owns clock fitting/mapping; A08 owns path-level watermark selection.
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any, Mapping


def device_us_to_int(value: str | int) -> int:
    """Parse the JSON-safe device-time representation into an exact Python int.

    Contract fields ending in ``_us`` are decimal strings because a Unix-like
    microsecond timestamp can exceed 2^53-1 and would lose precision in a JS
    ``Number``.  Accepting an ``int`` here is convenient for Python callers but
    does not change the wire representation.
    """

    if isinstance(value, bool):
        raise ValueError("device microseconds must not be a bool")
    if isinstance(value, str):
        if not value or not value.isdigit() or (len(value) > 1 and value[0] == "0"):
            raise ValueError(f"invalid device microsecond string: {value!r}")
        return int(value)
    if isinstance(value, int) and value >= 0:
        return int(value)
    raise ValueError(f"invalid device microsecond value: {value!r}")


def _frac(value: Any) -> Fraction:
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        raise ValueError(f"not a finite numeric value: {value!r}")
    return Fraction(str(value))


def _session_value(clock_segment: Mapping[str, Any], device_us: Fraction) -> Fraction:
    origin_us = Fraction(device_us_to_int(clock_segment["device_time_origin_us"]))
    origin_ms = _frac(clock_segment["session_time_origin_ms"])
    rate = _frac(clock_segment["rate"])
    if rate <= 0:
        raise ValueError("clock_segment.rate must be > 0")
    return origin_ms + (device_us - origin_us) * rate / 1000


def _check_validity(
    clock_segment: Mapping[str, Any],
    session_ms: Fraction,
    *,
    allow_end_boundary: bool,
) -> None:
    start = _frac(clock_segment["valid_from_ms"])
    end = clock_segment.get("valid_to_ms")
    if session_ms < start:
        raise ValueError(
            f"mapped session time {float(session_ms)} ms is before clock_segment valid_from_ms {float(start)} ms"
        )
    if end is not None:
        end_f = _frac(end)
        if allow_end_boundary:
            if session_ms > end_f:
                raise ValueError(
                    f"mapped session time {float(session_ms)} ms is after clock_segment valid_to_ms {float(end_f)} ms"
                )
        elif session_ms >= end_f:
            raise ValueError(
                f"mapped session time {float(session_ms)} ms is outside clock_segment valid_to_ms {float(end_f)} ms"
            )


def map_device_time_us(
    clock_segment: Mapping[str, Any],
    t_device_us: str | int,
    *,
    enforce_valid: bool = True,
) -> float:
    """Map one device-clock microsecond timestamp to session milliseconds.

    Formula (affine, ``rate`` dimensionless)::

        session_ms = session_time_origin_ms
                   + (t_device_us - device_time_origin_us) * rate / 1000

    ``clock_segment`` must be a validated/serialized ClockSegment mapping.
    With ``enforce_valid`` the result must lie in the half-open validity
    interval ``[valid_from_ms, valid_to_ms)``.  Raises ``ValueError`` for an
    invalid argument or out-of-validity timestamp.  Returns a JSON number
    (Python float); no receipt time or rounding is applied.
    """

    session = _session_value(clock_segment, Fraction(device_us_to_int(t_device_us)))
    if enforce_valid:
        _check_validity(clock_segment, session, allow_end_boundary=False)
    return float(session)


def _coverage_fraction(
    stream: Mapping[str, Any],
    clock_segment: Mapping[str, Any],
    first_sample_index: int,
    sample_count: int,
) -> Fraction:
    if isinstance(first_sample_index, bool) or not isinstance(first_sample_index, int) or first_sample_index < 0:
        raise ValueError("first_sample_index must be a non-negative int")
    if isinstance(sample_count, bool) or not isinstance(sample_count, int) or sample_count < 0:
        raise ValueError("sample_count must be a non-negative int")
    fs = _frac(stream["sample_rate_hz"])
    if fs <= 0:
        raise ValueError("stream.sample_rate_hz must be > 0")
    grid_origin = Fraction(device_us_to_int(stream["grid_origin_device_us"]))
    # Compute the sample grid boundary in device time *before* mapping.  The
    # "last sample" would be (N-1) periods; the covering right edge is N.
    device_boundary = grid_origin + Fraction(first_sample_index + sample_count) * 1_000_000 / fs
    return _session_value(clock_segment, device_boundary)


def coverage_right_ms(
    stream: Mapping[str, Any],
    clock_segment: Mapping[str, Any],
    *,
    first_sample_index: int = 0,
    sample_count: int,
) -> float:
    """Return the coverage right bound for N consecutive samples, in session ms.

    The value is computed as
    ``map_time(grid_origin_us + (first_sample_index + sample_count) * 1e6 / fs)``
    in device time first, then mapped to session time.  It is **not** the last
    sample timestamp and **not** the receipt/available time.  The clock's valid
    interval is checked allowing the right edge to equal its exclusive end.
    """

    session = _coverage_fraction(stream, clock_segment, first_sample_index, sample_count)
    if "valid_from_ms" in clock_segment:
        _check_validity(clock_segment, session, allow_end_boundary=True)
    return float(session)


def is_visible(record: Mapping[str, Any], as_of_ms: float | int) -> bool:
    """Whether the record is causally visible at ``as_of_ms``.

    The one authoritative visibility field is ``available_at_ms``.  A record
    with no such field is a definition/entity and is not time-gated by this
    helper.  No record may be used before this predicate is true.
    """

    if "available_at_ms" not in record:
        return True
    return float(as_of_ms) >= float(record["available_at_ms"])


def box_closed(
    watermark: Mapping[str, Any],
    box_end_ms: float | int,
    *,
    as_of_ms: float | int | None = None,
    components_complete: bool = True,
) -> bool:
    """Pure closure predicate for a 100 ms-style half-open box [s,e).

    Caller must still supply the candidate-window completeness evidence
    (``components_complete``), because a watermark establishes coverage, not
    whether the required samples for a particular box are all present.
    If ``as_of_ms`` is supplied, the watermark must also be visible then.
    This is not a detector and does not confirm a repetition split.
    """

    if not components_complete:
        return False
    if as_of_ms is not None and not is_visible(watermark, as_of_ms):
        return False
    return float(watermark["watermark_ms"]) >= float(box_end_ms)


__all__ = [
    "box_closed",
    "coverage_right_ms",
    "device_us_to_int",
    "is_visible",
    "map_device_time_us",
]
