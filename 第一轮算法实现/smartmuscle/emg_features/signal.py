"""The plain signal view consumed by the offline A07 feature entries.

An :class:`EmgSignal` is deliberately separate from :class:`EmgProcessState`:
the state owns mutable streaming buffers; the signal is an immutable snapshot
of the native-grid arrays plus physical session-time bookkeeping.  All times
are session milliseconds; the sampling grid is 500 Hz (2 ms), and intervals
are half-open.
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, is_dataclass
from typing import Any, Mapping

import numpy as np

from .errors import EmgFeatureError
from .types import EnvelopeSeries, jsonable


@dataclass(frozen=True)
class EmgSignal:
    """Native 500 Hz signal snapshot (raw, causal-filtered and/or envelope).

    ``raw_uv`` and ``filtered_uv`` share ``start_ms`` and the 2 ms grid.  A
    missing branch is ``None`` (never zero-filled).  ``valid_mask`` marks
    samples that may enter amplitude/window statistics; warm-up samples from
    :func:`process_emg` are ``False``.  ``gaps`` are half-open session-time
    no-data intervals ``[start_ms,end_ms)``; no window may cross them.
    """

    raw_uv: Any = None
    filtered_uv: Any = None
    start_ms: float = 0.0
    sampling_rate_hz: float = 500.0
    gaps: tuple[tuple[float, float], ...] = ()
    valid_mask: Any = None
    envelope: Any = None
    source_ids: tuple[str, ...] = ()
    session_id: str | None = None
    set_id: str | None = None
    rep_id: str | None = None
    filter_provenance: Mapping[str, Any] | None = None
    rest_baseline: Mapping[str, Any] | None = None

    # ------------------------------------------------------------- geometry
    @property
    def n_samples(self) -> int:
        for value in (self.raw_uv, self.filtered_uv):
            if value is not None:
                return int(len(value))
        if isinstance(self.envelope, EnvelopeSeries) and self.envelope.value_uv:
            return 0
        return 0

    @property
    def sample_period_ms(self) -> float:
        return 1000.0 / float(self.sampling_rate_hz)

    @property
    def end_ms(self) -> float:
        return float(self.start_ms) + self.n_samples * self.sample_period_ms

    def to_dict(self) -> dict[str, Any]:
        if isinstance(self.envelope, EnvelopeSeries):
            envelope = self.envelope.to_dict()
        elif self.envelope is None:
            envelope = None
        else:
            envelope = jsonable(self.envelope)
        return {
            "raw_uv": None if self.raw_uv is None else [float(x) for x in self.raw_uv],
            "filtered_uv": None if self.filtered_uv is None else [float(x) for x in self.filtered_uv],
            "start_ms": float(self.start_ms),
            "sampling_rate_hz": float(self.sampling_rate_hz),
            "gaps": [[float(a), float(b)] for a, b in self.gaps],
            "valid_mask": None if self.valid_mask is None else [bool(x) for x in self.valid_mask],
            "envelope": envelope,
            "source_ids": list(self.source_ids),
            "session_id": self.session_id,
            "set_id": self.set_id,
            "rep_id": self.rep_id,
            "filter_provenance": jsonable(self.filter_provenance) if self.filter_provenance else None,
            "rest_baseline": jsonable(self.rest_baseline) if self.rest_baseline else None,
        }


def _obj(obj: Any, key: str, default: Any = None) -> Any:
    if isinstance(obj, Mapping):
        return obj.get(key, default)
    return getattr(obj, key, default)


def _envelope_from_mapping(data: Any) -> EnvelopeSeries | None:
    if data is None:
        return None
    if isinstance(data, EnvelopeSeries):
        return data
    if isinstance(data, Mapping):
        required = ("value_uv", "time_ms", "window_start_ms", "window_end_ms", "valid")
        missing = [key for key in required if key not in data]
        if missing:
            raise EmgFeatureError("invalid_envelope", f"envelope mapping lacks {missing}")
        return EnvelopeSeries(
            value_uv=tuple(float(x) for x in data["value_uv"]),
            time_ms=tuple(float(x) for x in data["time_ms"]),
            window_start_ms=tuple(float(x) for x in data["window_start_ms"]),
            window_end_ms=tuple(float(x) for x in data["window_end_ms"]),
            valid=tuple(bool(x) for x in data["valid"]),
            window_samples=int(data.get("window_samples", 25)),
            hop_samples=int(data.get("hop_samples", 5)),
            window_ms=float(data.get("window_ms", 50.0)),
            hop_ms=float(data.get("hop_ms", 10.0)),
        )
    if is_dataclass(data):
        return _envelope_from_mapping(asdict(data))
    raise EmgFeatureError("invalid_envelope", "envelope must be an EnvelopeSeries or mapping")


def as_signal(signal: Any) -> EmgSignal:
    """Coerce a mapping/object to :class:`EmgSignal` (no copy of numbers)."""

    if isinstance(signal, EmgSignal):
        return signal
    if not isinstance(signal, Mapping):
        raise TypeError("signal must be an EmgSignal or mapping")
    raw = signal.get("raw_uv", signal.get("raw"))
    filtered = signal.get("filtered_uv", signal.get("filtered"))
    if raw is None and filtered is None:
        raise EmgFeatureError("missing_signal_branch", "signal needs raw_uv and/or filtered_uv")
    if "start_ms" not in signal:
        raise EmgFeatureError("missing_signal_start_ms", "signal needs start_ms (session ms)")
    gaps_raw = signal.get("gaps", ())
    gaps: list[tuple[float, float]] = []
    for item in gaps_raw:
        if isinstance(item, Mapping):
            a, b = item.get("start_ms"), item.get("end_ms")
        else:
            a, b = item[0], item[1]
        a, b = float(a), float(b)
        if not (math.isfinite(a) and math.isfinite(b)) or a < 0.0 or b <= a:
            raise EmgFeatureError("invalid_signal_gap", f"invalid gap [{a},{b})")
        gaps.append((a, b))
    envelope = _envelope_from_mapping(signal.get("envelope"))
    return EmgSignal(
        raw_uv=raw,
        filtered_uv=filtered,
        start_ms=float(signal["start_ms"]),
        sampling_rate_hz=float(signal.get("sampling_rate_hz", 500.0)),
        gaps=tuple(gaps),
        valid_mask=signal.get("valid_mask"),
        envelope=envelope,
        source_ids=tuple(str(x) for x in (signal.get("source_ids") or ())),
        session_id=signal.get("session_id"),
        set_id=signal.get("set_id"),
        rep_id=signal.get("rep_id"),
        filter_provenance=signal.get("filter_provenance"),
        rest_baseline=signal.get("rest_baseline"),
    )


def signal_arrays(signal: EmgSignal) -> tuple[np.ndarray | None, np.ndarray | None, np.ndarray]:
    """Validate and return ``(raw, filtered, valid_mask)`` as float/bool arrays."""

    raw = None if signal.raw_uv is None else np.asarray(signal.raw_uv, dtype=np.float64)
    filt = (
        None if signal.filtered_uv is None else np.asarray(signal.filtered_uv, dtype=np.float64)
    )
    if raw is not None and raw.ndim != 1:
        raise EmgFeatureError("signal_not_1d", "raw_uv must be 1-D")
    if filt is not None and filt.ndim != 1:
        raise EmgFeatureError("signal_not_1d", "filtered_uv must be 1-D")
    lengths = [len(x) for x in (raw, filt) if x is not None]
    if len(lengths) == 2 and lengths[0] != lengths[1]:
        raise EmgFeatureError(
            "signal_length_mismatch", f"raw {lengths[0]} != filtered {lengths[1]} samples"
        )
    n = lengths[0]
    if signal.valid_mask is None:
        valid = np.ones(n, dtype=bool)
    else:
        valid = np.asarray(signal.valid_mask, dtype=bool)
        if valid.ndim != 1 or len(valid) != n:
            raise EmgFeatureError(
                "valid_mask_length_mismatch", f"valid_mask must have {n} entries"
            )
    if not math.isfinite(float(signal.start_ms)) or signal.start_ms < 0.0:
        raise EmgFeatureError("invalid_signal_start_ms", "start_ms must be finite and >= 0")
    return raw, filt, valid


__all__ = ["EmgSignal", "as_signal", "signal_arrays"]
