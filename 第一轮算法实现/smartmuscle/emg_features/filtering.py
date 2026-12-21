"""Causal 500 Hz EMG filtering state, copied from the read-only App sources.

The SOS sections and evaluation order follow
``工程文档/1. 软件部分/SmartMuscle-source/assets/studio/filters.js`` and
``engine.js`` exactly:

* ``Filter.next`` is a transposed direct-form-II evaluation of each section
  with ``a0`` division, state initialised to zeros;
* ``Session.add('emg', ...)`` applies the notch (default 50 Hz) first and the
  4-section band SOS second: ``band.next(notch.next(value))``;
* a gap/time break calls ``restartFilter``: both SOS states reset to zeros;
* the published App marks ``warm = (warmup++ < fs*0.25)`` which is 124 samples
  (indices 0..123).  A07's explicit deployment rule below uses the stated
  25 % of fs = 125 samples, starting at index 0.  The difference is recorded
  rather than silently hidden.

``process_emg(chunk, state)`` is the stateful causal entry.  It keeps the raw
sample, the filtered sample and the envelope strictly separate, and exposes
``state.snapshot()`` as an :class:`EmgSignal` for :func:`phase_features`.

This is an offline Python reference.  It is not a T1 real-time claim; a T1
adopter must wire the same state object into an arrival scheduler.
"""

from __future__ import annotations

import hashlib
import math
from collections import OrderedDict
from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

import numpy as np

from .config import (
    DEFAULT_CONFIG,
    EmgFeatureConfig,
    UPSTREAM_FINGERPRINTS,
)
from .errors import EmgFeatureError

# Verbatim SOS rows from filters.js -> SignalFilters["500"].  Rows are
# [b0, b1, b2, a0, a1, a2].
BAND_SOS_500: tuple[tuple[float, ...], ...] = (
    (0.4720172289170652, 0.9440344578341304, 0.4720172289170652, 1.0, 1.4655258354275684, 0.5465514887052306),
    (1.0, -2.0, 1.0, 1.0, -1.5635321140670606, 0.6179790655634296),
    (1.0, 2.0, 1.0, 1.0, 1.7052642595953125, 0.7940167492289772),
    (1.0, -2.0, 1.0, 1.0, -1.7726685343260877, 0.8308129090838816),
)
NOTCH50_SOS_500: tuple[tuple[float, ...], ...] = (
    (0.9896361753628921, -1.6012649682336104, 0.989636175362892, 1.0, -1.6012649682336102, 0.9792723507257837),
)
NOTCH60_SOS_500: tuple[tuple[float, ...], ...] = (
    (0.9875889380903247, -1.4398427053125467, 0.9875889380903249, 1.0, -1.4398427053125464, 0.9751778761806491),
)

FILTER_SOURCE_PATH = "工程文档/1. 软件部分/SmartMuscle-source/assets/studio/filters.js"
ENGINE_SOURCE_PATH = "工程文档/1. 软件部分/SmartMuscle-source/assets/studio/engine.js"

# Representative frequencies for the recorded causal group delay.
GROUP_DELAY_FREQS_HZ = (20.0, 60.0, 80.0, 120.0, 180.0, 210.0)


def chain_for_notch(notch: str) -> np.ndarray:
    """Return the notch-then-band SOS chain used by engine.js."""

    if notch == "off":
        return np.asarray(BAND_SOS_500, dtype=np.float64)
    if notch == "50":
        return np.vstack([np.asarray(NOTCH50_SOS_500), np.asarray(BAND_SOS_500)])
    if notch == "60":
        return np.vstack([np.asarray(NOTCH60_SOS_500), np.asarray(BAND_SOS_500)])
    raise EmgFeatureError("invalid_filter_notch", f"unknown notch setting {notch!r}")


class CausalSOSChain:
    """Exact Python port of the App ``Filter`` class (transposed DF-II)."""

    __slots__ = ("sos", "z")

    def __init__(self, sos: Sequence[Sequence[float]]) -> None:
        self.sos = np.asarray(sos, dtype=np.float64).copy()
        if self.sos.ndim != 2 or self.sos.shape[1] != 6:
            raise EmgFeatureError("invalid_sos", "SOS rows must be [b0,b1,b2,a0,a1,a2]")
        self.z = np.zeros((self.sos.shape[0], 2), dtype=np.float64)

    def reset(self) -> None:
        self.z[:] = 0.0

    def next(self, value: float) -> float:
        x = float(value)
        for index in range(self.sos.shape[0]):
            b0, b1, b2, a0, a1, a2 = self.sos[index]
            z0, z1 = self.z[index]
            y = b0 / a0 * x + z0
            self.z[index, 0] = b1 / a0 * x - a1 / a0 * y + z1
            self.z[index, 1] = b2 / a0 * x - a2 / a0 * y
            x = y
        return float(x)

    def process(self, values: Sequence[float]) -> np.ndarray:
        out = np.empty(len(values), dtype=np.float64)
        for index, value in enumerate(values):
            out[index] = self.next(value)
        return out


def filter_response_diagnostics(
    config: EmgFeatureConfig | None = None,
    *,
    freqs_hz: Sequence[float] = GROUP_DELAY_FREQS_HZ,
    n_grid: int = 40001,
) -> dict[str, Any]:
    """Numerically record magnitude and group delay of the causal chain.

    ``group_delay_ms = -d(phase)/d(omega) / fs * 1000`` evaluated on a dense
    angular grid.  It is a linear-filter delay only, not a physiological delay.
    """

    cfg = config or DEFAULT_CONFIG
    sos = chain_for_notch(cfg.filter_notch)
    omega = np.linspace(0.0, math.pi, n_grid)
    z = np.exp(-1j * omega)
    response = np.ones_like(z)
    for row in sos:
        b0, b1, b2, a0, a1, a2 = (float(item) for item in row)
        response *= (b0 + b1 * z + b2 * z * z) / (a0 + a1 * z + a2 * z * z)
    phase = np.unwrap(np.angle(response))
    group_delay_ms = -np.gradient(phase, omega) / cfg.sampling_rate_hz * 1000.0
    magnitude_db = 20.0 * np.log10(np.maximum(np.abs(response), 1e-300))
    delay: dict[str, float] = {}
    mag: dict[str, float] = {}
    for freq in freqs_hz:
        index = int(round(float(freq) / (cfg.sampling_rate_hz / 2.0) * (n_grid - 1)))
        index = min(max(index, 0), n_grid - 1)
        delay[str(float(freq))] = float(group_delay_ms[index])
        mag[str(float(freq))] = float(magnitude_db[index])
    return {
        "chain_order": "notch_then_band_4_sos" if cfg.filter_notch != "off" else "band_4_sos",
        "notch": cfg.filter_notch,
        "initial_state": "zeros",
        "group_delay_ms_by_hz": delay,
        "magnitude_db_by_hz": mag,
    }


def filter_provenance(config: EmgFeatureConfig | None = None) -> dict[str, Any]:
    """Versioned provenance of the causal filter chain actually applied."""

    cfg = config or DEFAULT_CONFIG
    diagnostics = filter_response_diagnostics(cfg)
    return {
        "source_filters_js": FILTER_SOURCE_PATH,
        "source_filters_js_sha256": UPSTREAM_FINGERPRINTS[FILTER_SOURCE_PATH],
        "source_engine_js": ENGINE_SOURCE_PATH,
        "source_engine_js_sha256": UPSTREAM_FINGERPRINTS[ENGINE_SOURCE_PATH],
        "band_sos_500": [list(row) for row in BAND_SOS_500],
        "notch_sos_500": [] if cfg.filter_notch == "off" else [list(row) for row in chain_for_notch(cfg.filter_notch)[: (0 if cfg.filter_notch == "off" else 1)]],
        "notch": cfg.filter_notch,
        "chain_order": diagnostics["chain_order"],
        "initial_state": "zeros",
        "warmup_samples": int(cfg.warmup_samples),
        "warmup_ms": float(cfg.warmup_samples * cfg.sample_period_ms),
        "engine_js_observed_warm_samples": 124,
        "warmup_note": (
            "engine.js increments before comparing (warmup++ < fs*0.25), so it marks "
            "124 samples; A07's explicit deployment rule marks the first 125 samples "
            "(250 ms) after every filter reset as warm/invalid."
        ),
        "group_delay_ms_by_hz": diagnostics["group_delay_ms_by_hz"],
        "magnitude_db_by_hz": diagnostics["magnitude_db_by_hz"],
        "bilateral_or_zero_phase": False,
        "branch": "filtered = band(notch(raw)) via causal transposed-DF-II SOS",
    }


@dataclass(frozen=True)
class EmgChunk:
    """One contiguous native-500 Hz EMG chunk (session ms, µV).

    ``seq`` is the sequence number of the first sample; the sequence space is
    a contiguous integer grid (next expected = seq + len(samples)).  When a
    caller has no sequence numbers, leave ``seq=None`` and continuity is
    checked on the 2 ms time grid only.  ``message_id`` enables exact
    duplicate/conflict detection.
    """

    samples_uv: Sequence[float]
    start_ms: float
    seq: int | None = None
    session_id: str | None = None
    source_id: str | None = None
    clock_segment: str | None = None
    message_id: str | None = None
    gap_before: bool = False
    sampling_rate_hz: float = 500.0


@dataclass(frozen=True)
class ProcessEmgResult:
    """Result of one :func:`process_emg` call.

    ``disposition`` is ``accepted``/``gap_reset``/``session_switched`` for
    consumed input, or ``duplicate``/``conflict``/``out_of_order``/``rejected``
    for input that left the state unchanged.  Arrays are Python tuples so the
    result is JSON-safe via ``to_dict``.
    """

    disposition: str
    reason: str | None
    session_id: str | None
    source_id: str | None
    clock_segment: str | None
    chunk_start_ms: float | None
    chunk_end_ms: float | None
    input_sample_count: int
    generation: int
    gap_detected: bool
    warmup_samples_total: int
    raw_uv: tuple[float, ...]
    filtered_uv: tuple[float, ...]
    warm: tuple[bool, ...]
    envelope_uv: tuple[float, ...]
    envelope_time_ms: tuple[float, ...]
    envelope_window_start_ms: tuple[float, ...]
    envelope_window_end_ms: tuple[float, ...]
    envelope_valid: tuple[bool, ...]

    def to_dict(self) -> dict[str, Any]:
        return {
            "disposition": self.disposition,
            "reason": self.reason,
            "session_id": self.session_id,
            "source_id": self.source_id,
            "clock_segment": self.clock_segment,
            "chunk_start_ms": self.chunk_start_ms,
            "chunk_end_ms": self.chunk_end_ms,
            "input_sample_count": self.input_sample_count,
            "generation": self.generation,
            "gap_detected": self.gap_detected,
            "warmup_samples_total": self.warmup_samples_total,
            "raw_uv": list(self.raw_uv),
            "filtered_uv": list(self.filtered_uv),
            "warm": list(self.warm),
            "envelope_uv": list(self.envelope_uv),
            "envelope_time_ms": list(self.envelope_time_ms),
            "envelope_window_start_ms": list(self.envelope_window_start_ms),
            "envelope_window_end_ms": list(self.envelope_window_end_ms),
            "envelope_valid": list(self.envelope_valid),
        }


def _result_rejected(
    state: "EmgProcessState",
    chunk_start: float | None,
    chunk_end: float | None,
    n: int,
    disposition: str,
    reason: str,
    gap_detected: bool = False,
) -> ProcessEmgResult:
    return ProcessEmgResult(
        disposition=disposition,
        reason=reason,
        session_id=state.session_id,
        source_id=state.source_id,
        clock_segment=state.clock_segment,
        chunk_start_ms=chunk_start,
        chunk_end_ms=chunk_end,
        input_sample_count=int(n),
        generation=state.generation,
        gap_detected=gap_detected,
        warmup_samples_total=state.config.warmup_samples,
        raw_uv=(),
        filtered_uv=(),
        warm=(),
        envelope_uv=(),
        envelope_time_ms=(),
        envelope_window_start_ms=(),
        envelope_window_end_ms=(),
        envelope_valid=(),
    )


@dataclass
class EmgProcessState:
    """Caller-owned streaming state for one session/source/clock stream.

    Ownership: this object owns the causal SOS states, the cumulative session
    history needed by :meth:`snapshot`, envelope emission counters, gap list
    and a bounded (64-entry) idempotency ledger.  It is the only mutable
    state; functions never use module globals.

    Reset rules:

    * ``state.reset()`` clears everything and increments ``generation``;
    * a different ``session_id``/``source_id``/``clock_segment`` auto-resets;
    * ``gap_before=True``, a time jump or a sequence jump resets the filters
      and warm-up while keeping the session history and the idempotency ledger;
    * duplicate/conflict/out-of-order chunks never change state.
    """

    config: EmgFeatureConfig = field(default_factory=lambda: DEFAULT_CONFIG)
    session_id: str | None = None
    source_id: str | None = None
    clock_segment: str | None = None
    generation: int = 0
    last_reset_reason: str | None = None
    last_end_ms: float | None = None
    next_expected_seq: int | None = None
    segment_index: int = 0
    samples_in_segment: int = 0
    history_start_ms: float | None = None
    raw_history: list[float] = field(default_factory=list)
    filtered_history: list[float] = field(default_factory=list)
    valid_history: list[bool] = field(default_factory=list)
    gaps: list[tuple[float, float]] = field(default_factory=list)
    gap_events: list[dict[str, Any]] = field(default_factory=list)
    envelope_values: list[float] = field(default_factory=list)
    envelope_time_ms: list[float] = field(default_factory=list)
    envelope_start_ms: list[float] = field(default_factory=list)
    envelope_end_ms: list[float] = field(default_factory=list)
    envelope_valid: list[bool] = field(default_factory=list)
    processed: "OrderedDict[str, str]" = field(default_factory=OrderedDict)
    _chain: CausalSOSChain | None = field(default=None, init=False, repr=False)

    def __post_init__(self) -> None:
        if self._chain is None:
            self._chain = CausalSOSChain(chain_for_notch(self.config.filter_notch))

    # ------------------------------------------------------------------ reset
    def _clear_history(self) -> None:
        self.raw_history.clear()
        self.filtered_history.clear()
        self.valid_history.clear()
        self.envelope_values.clear()
        self.envelope_time_ms.clear()
        self.envelope_start_ms.clear()
        self.envelope_end_ms.clear()
        self.envelope_valid.clear()
        self.gaps.clear()
        self.gap_events.clear()
        self.processed.clear()
        self.history_start_ms = None

    def reset(self, reason: str = "explicit_reset") -> None:
        """Explicit full reset: drop history, ledger and filter state."""

        self.generation += 1
        self.last_reset_reason = reason
        self.session_id = None
        self.source_id = None
        self.clock_segment = None
        self.last_end_ms = None
        self.next_expected_seq = None
        self.segment_index = 0
        self.samples_in_segment = 0
        self._clear_history()
        assert self._chain is not None
        self._chain.reset()

    def _reset_continuity(self, reason: str) -> None:
        """Reset filters/warm-up for a data break but keep session history."""

        self.generation += 1
        self.last_reset_reason = reason
        self.segment_index += 1
        self.samples_in_segment = 0
        self._chain.reset()
        self.last_end_ms = None
        self.next_expected_seq = None

    # ---------------------------------------------------------------- helpers
    @property
    def sample_period_ms(self) -> float:
        return float(self.config.sample_period_ms)

    def _status(self) -> dict[str, Any]:
        return {
            "generation": self.generation,
            "segment_index": self.segment_index,
            "samples_in_segment": self.samples_in_segment,
            "total_samples": len(self.raw_history),
            "last_reset_reason": self.last_reset_reason,
            "session_id": self.session_id,
            "source_id": self.source_id,
            "clock_segment": self.clock_segment,
        }

    def snapshot(self):
        """Return an :class:`EmgSignal` over all history accepted so far."""

        from .signal import EmgSignal
        from .types import EnvelopeSeries

        start_ms = self.history_start_ms if self.history_start_ms is not None else 0.0
        envelope = None
        if self.envelope_values:
            envelope = EnvelopeSeries(
                value_uv=tuple(float(x) for x in self.envelope_values),
                time_ms=tuple(float(x) for x in self.envelope_time_ms),
                window_start_ms=tuple(float(x) for x in self.envelope_start_ms),
                window_end_ms=tuple(float(x) for x in self.envelope_end_ms),
                valid=tuple(bool(x) for x in self.envelope_valid),
                window_samples=int(self.config.envelope_window_samples),
                hop_samples=int(self.config.envelope_hop_samples),
                window_ms=float(self.config.envelope_window_samples * self.config.sample_period_ms),
                hop_ms=float(self.config.envelope_hop_samples * self.config.sample_period_ms),
            )
        return EmgSignal(
            raw_uv=tuple(float(x) for x in self.raw_history),
            filtered_uv=tuple(float(x) for x in self.filtered_history),
            start_ms=float(start_ms),
            sampling_rate_hz=float(self.config.sampling_rate_hz),
            gaps=tuple((float(a), float(b)) for a, b in self.gaps),
            valid_mask=tuple(bool(x) for x in self.valid_history),
            envelope=envelope,
            session_id=self.session_id,
            source_ids=(self.source_id,) if self.source_id else (),
            filter_provenance=filter_provenance(self.config),
        )


def _chunk_get(chunk: Any, name: str, default: Any = None) -> Any:
    if isinstance(chunk, Mapping):
        return chunk.get(name, default)
    return getattr(chunk, name, default)


def _coerce_chunk(chunk: Any) -> EmgChunk:
    if isinstance(chunk, EmgChunk):
        return chunk
    if not isinstance(chunk, Mapping):
        raise TypeError("chunk must be an EmgChunk or mapping")
    if "samples_uv" not in chunk:
        raise EmgFeatureError("missing_samples", "chunk needs samples_uv")
    return EmgChunk(
        samples_uv=chunk["samples_uv"],
        start_ms=chunk.get("start_ms"),
        seq=chunk.get("seq"),
        session_id=chunk.get("session_id"),
        source_id=chunk.get("source_id"),
        clock_segment=chunk.get("clock_segment"),
        message_id=chunk.get("message_id"),
        gap_before=bool(chunk.get("gap_before", False)),
        sampling_rate_hz=chunk.get("sampling_rate_hz", 500.0),
    )


def _chunk_signature(chunk: EmgChunk, samples: np.ndarray) -> str:
    digest = hashlib.sha256(samples.astype("<f8").tobytes()).hexdigest()
    payload = "|".join(
        [
            "" if chunk.session_id is None else str(chunk.session_id),
            "" if chunk.source_id is None else str(chunk.source_id),
            "" if chunk.clock_segment is None else str(chunk.clock_segment),
            repr(float(chunk.start_ms)),
            "" if chunk.seq is None else str(int(chunk.seq)),
            str(int(len(samples))),
            "1" if chunk.gap_before else "0",
            digest,
        ]
    )
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def _validate_chunk(chunk: EmgChunk) -> np.ndarray:
    try:
        samples = np.asarray(chunk.samples_uv, dtype=np.float64)
    except (TypeError, ValueError) as exc:
        raise EmgFeatureError("emg_not_numeric", "samples_uv must be numeric") from exc
    if samples.ndim != 1:
        raise EmgFeatureError("emg_not_1d", "samples_uv must be a 1-D float array")
    if samples.size == 0:
        raise EmgFeatureError("empty_emg_chunk", "samples_uv must contain at least one sample")
    if not np.isfinite(samples).all():
        raise EmgFeatureError("non_finite_emg", "samples_uv contains NaN or infinity")
    try:
        start = float(chunk.start_ms)
    except (TypeError, ValueError) as exc:
        raise EmgFeatureError("invalid_chunk_start_ms", "start_ms must be numeric") from exc
    if not math.isfinite(start) or start < 0.0:
        raise EmgFeatureError("invalid_chunk_start_ms", "need finite start_ms >= 0")
    if float(chunk.sampling_rate_hz) != 500.0:
        raise EmgFeatureError(
            "unsupported_sampling_rate",
            f"A07 native EMG requires 500 Hz, got {chunk.sampling_rate_hz!r}",
        )
    if chunk.seq is not None:
        if isinstance(chunk.seq, bool) or not isinstance(chunk.seq, (int, np.integer)):
            raise EmgFeatureError("invalid_emg_sequence", "seq must be an integer or None")
        if int(chunk.seq) < 0:
            raise EmgFeatureError("invalid_emg_sequence", "seq must be >= 0")
    return samples


def process_emg(chunk: Any, state: EmgProcessState) -> ProcessEmgResult:
    """Causal chunk entry: raw -> causal notch/bandpass -> 25-point RMS envelope.

    Parameters
    ----------
    chunk:
        :class:`EmgChunk` or mapping with ``samples_uv`` (µV), ``start_ms``
        (session ms of the first sample), optional ``seq``, ``session_id``,
        ``source_id``, ``clock_segment``, ``message_id``, ``gap_before`` and
        ``sampling_rate_hz`` (must be 500).
    state:
        :class:`EmgProcessState`, the single mutable owner.  It is caller
        owned; there is no module-global state.

    Returns
    -------
    ProcessEmgResult
        ``raw_uv`` is the validated input in µV, ``filtered_uv`` the causal
        filter output in µV, ``warm`` the 125-sample warm/invalid mask and
        ``envelope_*`` the 25-point RMS points (µV, midpoint session ms) that
        became complete in this chunk.  Rejected/duplicate inputs return no
        arrays and leave state bit-identical.
    """

    if not isinstance(state, EmgProcessState):
        raise TypeError("state must be an EmgProcessState")
    chunk = _coerce_chunk(chunk)
    samples = _validate_chunk(chunk)
    n = int(samples.size)
    cfg = state.config
    dt = cfg.sample_period_ms
    end_ms = float(chunk.start_ms) + n * dt

    # ---- identity switch: fully reset, never mix two sessions -------------
    # None means "not specified" and never changes an already-known identity.
    # If a known field changes to a different supplied value, the whole state
    # is reset (history, ledger, filter) before this chunk is consumed.
    incoming_identity = (chunk.session_id, chunk.source_id, chunk.clock_segment)
    current_identity = (state.session_id, state.source_id, state.clock_segment)
    identity_changed = any(
        a is not None and b is not None and str(a) != str(b)
        for a, b in zip(incoming_identity, current_identity)
    )
    if identity_changed:
        state.reset(reason="session_switched")
        state.session_id, state.source_id, state.clock_segment = incoming_identity
    else:
        if state.session_id is None and chunk.session_id is not None:
            state.session_id = chunk.session_id
        if state.source_id is None and chunk.source_id is not None:
            state.source_id = chunk.source_id
        if state.clock_segment is None and chunk.clock_segment is not None:
            state.clock_segment = chunk.clock_segment

    # ---- idempotency (state unchanged on duplicate/conflict) --------------
    signature = _chunk_signature(chunk, samples) if chunk.message_id is not None else None
    if chunk.message_id is not None:
        previous = state.processed.get(str(chunk.message_id))
        if previous is not None:
            if previous == signature:
                return _result_rejected(
                    state, float(chunk.start_ms), end_ms, n, "duplicate", "duplicate_message_id"
                )
            return _result_rejected(
                state, float(chunk.start_ms), end_ms, n, "conflict", "message_id_content_conflict"
            )

    # ---- ordering and gap classification ---------------------------------
    gap_detected = False
    reason: str | None = None
    if state.last_end_ms is not None:
        if float(chunk.start_ms) + 1e-6 < state.last_end_ms:
            return _result_rejected(
                state, float(chunk.start_ms), end_ms, n, "out_of_order", "overlapping_or_backward_time"
            )
        if float(chunk.start_ms) > state.last_end_ms + 1e-6:
            gap_detected = True
            reason = "time_gap"
    if chunk.seq is not None and state.next_expected_seq is not None:
        seq_now = int(chunk.seq)
        if seq_now < state.next_expected_seq:
            return _result_rejected(
                state, float(chunk.start_ms), end_ms, n, "out_of_order", "sequence_below_expected"
            )
        if seq_now > state.next_expected_seq:
            if not gap_detected:
                reason = "sequence_gap"
            gap_detected = True
    if chunk.gap_before:
        gap_detected = True
        reason = reason or "gap_before_flag"

    disposition = "session_switched" if identity_changed else "accepted"
    if gap_detected:
        gap_start = state.last_end_ms
        if gap_start is not None and float(chunk.start_ms) > gap_start:
            state.gaps.append((float(gap_start), float(chunk.start_ms)))
        state.gap_events.append(
            {
                "after_end_ms": state.last_end_ms,
                "before_start_ms": float(chunk.start_ms),
                "reason": reason or "gap",
                "generation": state.generation + 1,
            }
        )
        state._reset_continuity(reason or "gap")
        disposition = "gap_reset"

    # ---- accept: apply the causal filter sample by sample ----------------
    assert state._chain is not None
    raw_out: list[float] = []
    filt_out: list[float] = []
    warm_out: list[bool] = []
    env_values: list[float] = []
    env_time: list[float] = []
    env_start: list[float] = []
    env_end: list[float] = []

    window = int(cfg.envelope_window_samples)
    hop = int(cfg.envelope_hop_samples)
    first_emit_index = int(cfg.warmup_samples) + window - 1
    if state.history_start_ms is None:
        state.history_start_ms = float(chunk.start_ms)

    for offset in range(n):
        value = float(samples[offset])
        t_ms = float(chunk.start_ms) + offset * dt
        y = state._chain.next(value)
        index_in_segment = state.samples_in_segment
        warm = index_in_segment < int(cfg.warmup_samples)
        state.raw_history.append(value)
        state.filtered_history.append(y)
        state.valid_history.append(not warm)
        state.samples_in_segment += 1
        raw_out.append(value)
        filt_out.append(float(y))
        warm_out.append(bool(warm))

        # Emit exactly on the global grid: first window fully after warm-up,
        # then every hop samples.  This is split-invariant across chunks.
        if (
            index_in_segment >= first_emit_index
            and (index_in_segment - first_emit_index) % hop == 0
        ):
            window_values = state.filtered_history[-window:]
            rms = math.sqrt(sum(item * item for item in window_values) / window)
            wstart = t_ms - (window - 1) * dt
            wend = wstart + window * dt
            wmid = (wstart + wend) / 2.0
            state.envelope_values.append(rms)
            state.envelope_time_ms.append(wmid)
            state.envelope_start_ms.append(wstart)
            state.envelope_end_ms.append(wend)
            state.envelope_valid.append(True)
            env_values.append(float(rms))
            env_time.append(float(wmid))
            env_start.append(float(wstart))
            env_end.append(float(wend))

    if chunk.message_id is not None:
        state.processed[str(chunk.message_id)] = signature or ""
        while len(state.processed) > 64:
            state.processed.popitem(last=False)
    state.last_end_ms = end_ms
    if chunk.seq is not None:
        state.next_expected_seq = int(chunk.seq) + n

    return ProcessEmgResult(
        disposition=disposition,
        reason=(reason if gap_detected else None),
        session_id=state.session_id,
        source_id=state.source_id,
        clock_segment=state.clock_segment,
        chunk_start_ms=float(chunk.start_ms),
        chunk_end_ms=end_ms,
        input_sample_count=n,
        generation=state.generation,
        gap_detected=gap_detected,
        warmup_samples_total=int(cfg.warmup_samples),
        raw_uv=tuple(raw_out),
        filtered_uv=tuple(filt_out),
        warm=tuple(warm_out),
        envelope_uv=tuple(env_values),
        envelope_time_ms=tuple(env_time),
        envelope_window_start_ms=tuple(env_start),
        envelope_window_end_ms=tuple(env_end),
        envelope_valid=tuple([True] * len(env_values)),
    )


__all__ = [
    "BAND_SOS_500",
    "CausalSOSChain",
    "EmgChunk",
    "EmgProcessState",
    "FILTER_SOURCE_PATH",
    "NOTCH50_SOS_500",
    "NOTCH60_SOS_500",
    "ProcessEmgResult",
    "chain_for_notch",
    "filter_provenance",
    "filter_response_diagnostics",
    "process_emg",
]
