"""A pure-causal T1 EMG contact-artifact screening state machine.

Only already-arrived raw samples, previously observed rest windows, the
trailing 100-sample window, its crest factor / low-frequency ratio and an
observed recovery are used.  There is no global peak, no future peek and no
claimed population AP: this is an explicitly unvalidated causal proposal.
"""
from __future__ import annotations

from collections import OrderedDict
from dataclasses import dataclass, field, replace
from typing import Any, Mapping, Sequence

import math

import numpy as np

from .constants import (
    CAUSAL_PARAMS,
)
from .restrictions import AffectedMetricsDirective, NO_EFFECT, pause_emg_comparisons
from .types import TimeWindow

_CONTEXTS = {"rest", "exercise", "unknown"}
_MAX_PROCESSED = 256
_TOL_MS = 1e-6


@dataclass(frozen=True)
class EmgChunk:
    """One T1 delivery on the native 500 Hz raw EMG grid.

    ``samples_uv`` are raw values (no preceding high-pass), starting at
    session time ``start_ms`` and nominally delivered as 100 ms / 50-sample
    chunks.  ``context`` is caller-provided protocol context; rest baseline is
    learned only from chunks marked ``rest``.  ``gap_before`` declares a
    discontinuity before this chunk.  No field is an outcome label.
    """

    session_id: str
    source_id: str
    site: str | None
    side: str | None
    sequence: int
    start_ms: float
    samples_uv: Sequence[float]
    message_id: str | None = None
    clock_segment: str = "clock-0"
    context: str = "unknown"
    gap_before: bool = False
    saturated: bool = False
    sample_rate_hz: float = 500.0

    def __post_init__(self) -> None:
        if not isinstance(self.sequence, int) or self.sequence < 0:
            raise ValueError("sequence must be a nonnegative integer")
        if not math.isfinite(float(self.start_ms)) or float(self.start_ms) < 0:
            raise ValueError("start_ms must be finite and nonnegative")
        if not math.isfinite(float(self.sample_rate_hz)) or float(self.sample_rate_hz) <= 0:
            raise ValueError("sample_rate_hz must be positive and finite")
        if self.context not in _CONTEXTS:
            raise ValueError(f"context must be one of {sorted(_CONTEXTS)}")
        if not isinstance(self.samples_uv, tuple):
            object.__setattr__(self, "samples_uv", tuple(self.samples_uv))
        object.__setattr__(self, "start_ms", float(self.start_ms))
        object.__setattr__(self, "sample_rate_hz", float(self.sample_rate_hz))

    @property
    def sample_period_ms(self) -> float:
        return 1000.0 / self.sample_rate_hz

    @property
    def end_ms(self) -> float:
        return self.start_ms + len(self.samples_uv) * self.sample_period_ms


@dataclass
class _Episode:
    risk: float
    scope: str
    site: str | None
    onset_window: TimeWindow
    windows: list[TimeWindow]
    reason: str
    recovery_clean_windows: int = 0


@dataclass(frozen=True)
class StreamScreenResult:
    """Immutable risk snapshot returned by ``screen_stream``.

    ``status`` is one of clean, suspected, recovery_pending, cleared or
    unavailable.  During suspected/recovery_pending the restricted metric
    families are returned and must pause only those EMG comparisons.  There
    is no operation that deletes or recounts a repetition.
    """

    schema_version: str
    disposition: str
    status: str
    risk: float | None
    risk_level: str
    reason: str
    session_id: str | None
    source_id: str | None
    site: str | None
    side: str | None
    window: TimeWindow | None
    contaminated_sites: tuple[str, ...]
    contaminated_windows: tuple[TimeWindow, ...]
    restricted_metric_keys: tuple[str, ...]
    affected_metrics: AffectedMetricsDirective
    evidence: tuple[tuple[str, float], ...]
    baseline_ready: bool
    baseline_window_count: int
    epoch: int

    @property
    def evidence_dict(self) -> dict[str, float]:
        return dict(self.evidence)

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": self.schema_version,
            "disposition": self.disposition,
            "status": self.status,
            "risk": self.risk,
            "risk_level": self.risk_level,
            "reason": self.reason,
            "session_id": self.session_id,
            "source_id": self.source_id,
            "site": self.site,
            "side": self.side,
            "window": None if self.window is None else self.window.to_dict(),
            "contaminated_sites": list(self.contaminated_sites),
            "contaminated_windows": [w.to_dict() for w in self.contaminated_windows],
            "restricted_metric_keys": list(self.restricted_metric_keys),
            "affected_metrics": self.affected_metrics.to_dict(),
            "evidence": {k: v for k, v in self.evidence},
            "baseline_ready": self.baseline_ready,
            "baseline_window_count": self.baseline_window_count,
            "epoch": self.epoch,
        }


@dataclass
class StreamState:
    """Caller-owned state for one session/source/site/side/clock stream.

    The instance owns only the trailing raw buffer, previously observed rest
    baseline, an unresolved recovery episode and idempotency records.  A new
    ``StreamState`` or ``reset()`` is the explicit reset.  Changing session or
    stream identity, or supplying ``gap_before`` / a time or sequence gap,
    clears the continuity-dependent state automatically.
    """

    session_id: str | None = None
    source_id: str | None = None
    site: str | None = None
    side: str | None = None
    clock_segment: str | None = None
    last_sequence: int | None = None
    last_end_ms: float | None = None
    last_context: str | None = None
    buffer: list[float] = field(default_factory=list)
    baseline_metrics: list[tuple[float, float, float]] = field(default_factory=list)
    episode: _Episode | None = None
    processed: "OrderedDict[str, tuple[tuple[Any, ...], StreamScreenResult]]" = field(default_factory=OrderedDict)
    last_chunk_key: tuple[Any, ...] | None = None
    last_result: StreamScreenResult | None = None
    generation: int = 0

    def reset(self) -> None:
        """Explicitly clear all sessions/baseline/recovery/history state."""

        self.session_id = None
        self.source_id = None
        self.site = None
        self.side = None
        self.clock_segment = None
        self.last_sequence = None
        self.last_end_ms = None
        self.last_context = None
        self.buffer.clear()
        self.baseline_metrics.clear()
        self.episode = None
        self.processed.clear()
        self.last_chunk_key = None
        self.last_result = None
        self.generation += 1

    def _clear_continuity(self) -> None:
        self.last_context = None
        self.buffer.clear()
        self.baseline_metrics.clear()
        self.last_result = None
        self.last_chunk_key = None


def _finite_float(value: Any) -> float | None:
    try:
        out = float(value)
    except (TypeError, ValueError):
        return None
    return out if math.isfinite(out) else None


def _fingerprint(chunk: EmgChunk) -> tuple[Any, ...]:
    samples: list[tuple[str, Any]] = []
    for value in chunk.samples_uv:
        number = _finite_float(value)
        if number is None:
            samples.append(("nonfinite", repr(value)))
        else:
            samples.append(("num", number))
    return (
        chunk.session_id,
        chunk.source_id,
        chunk.site,
        chunk.side,
        chunk.clock_segment,
        int(chunk.sequence),
        float(chunk.start_ms),
        float(chunk.sample_rate_hz),
        chunk.context,
        bool(chunk.gap_before),
        bool(chunk.saturated),
        chunk.message_id,
        tuple(samples),
    )


def _empty_result(
    *,
    chunk: EmgChunk,
    state: StreamState | None,
    disposition: str,
    status: str,
    risk: float | None,
    risk_level: str,
    reason: str,
    window: TimeWindow | None = None,
    evidence: Mapping[str, float] | None = None,
    baseline_ready: bool = False,
    baseline_window_count: int = 0,
    epoch: int = 0,
) -> StreamScreenResult:
    return StreamScreenResult(
        schema_version="a05.stream_screen.v1",
        disposition=disposition,
        status=status,
        risk=risk,
        risk_level=risk_level,
        reason=reason,
        session_id=chunk.session_id,
        source_id=chunk.source_id,
        site=chunk.site,
        side=chunk.side,
        window=window,
        contaminated_sites=(),
        contaminated_windows=(),
        restricted_metric_keys=(),
        affected_metrics=NO_EFFECT,
        evidence=tuple((k, float(v)) for k, v in (evidence or {}).items() if math.isfinite(float(v))),
        baseline_ready=baseline_ready,
        baseline_window_count=baseline_window_count,
        epoch=epoch,
    )


def _blocked_fields(
    episode: _Episode,
) -> tuple[tuple[str, ...], tuple[TimeWindow, ...], tuple[str, ...], AffectedMetricsDirective]:
    sites = (episode.site,) if episode.site else ()
    windows = tuple(episode.windows)
    directive = pause_emg_comparisons(
        scope=episode.scope,
        site=episode.site,
        windows=windows,
        reason=episode.reason,
    )
    return sites, windows, directive.restricted_metric_keys, directive


def _blocked_result(
    *,
    chunk: EmgChunk,
    state: StreamState,
    disposition: str,
    status: str,
    reason: str,
    risk: float,
    window: TimeWindow | None,
    evidence: Mapping[str, float] | None,
) -> StreamScreenResult:
    episode = state.episode
    assert episode is not None
    sites, windows, keys, directive = _blocked_fields(episode)
    return StreamScreenResult(
        schema_version="a05.stream_screen.v1",
        disposition=disposition,
        status=status,
        risk=float(risk),
        risk_level="elevated",
        reason=reason,
        session_id=chunk.session_id,
        source_id=chunk.source_id,
        site=chunk.site,
        side=chunk.side,
        window=window,
        contaminated_sites=sites,
        contaminated_windows=windows,
        restricted_metric_keys=keys,
        affected_metrics=directive,
        evidence=tuple((k, float(v)) for k, v in (evidence or {}).items() if math.isfinite(float(v))),
        baseline_ready=len(state.baseline_metrics) >= int(CAUSAL_PARAMS["min_rest_windows"]),
        baseline_window_count=len(state.baseline_metrics),
        epoch=state.generation,
    )


def _window_metrics(window: np.ndarray) -> tuple[tuple[float, float, float] | None, str | None]:
    with np.errstate(over="ignore", invalid="ignore", divide="ignore"):
        x = np.asarray(window, dtype=float)
        if not np.isfinite(x).all():
            return None, "non_finite_emg"
        x = x - float(np.mean(x))
        rms = float(np.sqrt(np.mean(x * x)))
        if not math.isfinite(rms) or rms <= 0.0:
            return None, "zero_variance"
        peak = float(np.max(np.abs(x)))
        crest = peak / rms
        taper = np.hanning(len(x))
        power = (np.abs(np.fft.rfft(x * taper)) ** 2).astype(float)
        numerator = float(power[1:4].sum())
        denominator_raw = float(power[1:43].sum())
    if not (math.isfinite(crest) and math.isfinite(numerator) and math.isfinite(denominator_raw)):
        return None, "non_finite_window_feature"
    if denominator_raw <= float(CAUSAL_PARAMS["low_power_floor"]):
        return None, "low_power_window"
    low = numerator / (denominator_raw + float(CAUSAL_PARAMS["epsilon"]))
    if not math.isfinite(low):
        return None, "non_finite_low_ratio"
    return (rms, crest, low), None


def _baseline(state: StreamState) -> tuple[tuple[float, float, float], tuple[float, float, float]] | None:
    """Return (medians, robust scales) over only prior rest windows."""

    need = int(CAUSAL_PARAMS["min_rest_windows"])
    if len(state.baseline_metrics) < need:
        return None
    arr = np.asarray(state.baseline_metrics, dtype=float)
    med = np.median(arr, axis=0)
    mad = np.median(np.abs(arr - med), axis=0)
    scales = (1.4826 * mad).astype(float)
    floors = np.asarray([
        float(CAUSAL_PARAMS.get("rms_scale_floor", 1.0)),
        float(CAUSAL_PARAMS["crest_scale_floor"]),
        float(CAUSAL_PARAMS["low_scale_floor"]),
    ])
    scales = np.maximum(scales, floors)
    return (tuple(float(v) for v in med), tuple(float(v) for v in scales))


def _z_values(metrics: tuple[float, float, float], baseline: tuple[tuple[float, float, float], tuple[float, float, float]]) -> dict[str, float]:
    med, scale = baseline
    rms, crest, low = metrics
    return {
        "rms_ratio": rms / med[0] if med[0] > 0 else float("inf"),
        "crest_z": (crest - med[1]) / scale[1],
        "low_ratio_z": (low - med[2]) / scale[2],
        "rms_uv": rms,
        "crest_factor": crest,
        "low_ratio": low,
    }


def _logistic(delta: float) -> float:
    if delta >= 0:
        e = math.exp(-delta)
        return 1.0 / (1.0 + e)
    e = math.exp(delta)
    return e / (1.0 + e)


def _risk_score(z: Mapping[str, float]) -> tuple[float, float]:
    zmax = max(float(z["crest_z"]), float(z["low_ratio_z"]))
    return _logistic(zmax - float(CAUSAL_PARAMS["suspect_z"])), zmax


def _safe_evidence(z: Mapping[str, float]) -> dict[str, float]:
    return {k: float(v) for k, v in z.items() if math.isfinite(float(v))}


def _reset_identity(state: StreamState, chunk: EmgChunk) -> None:
    state.reset()
    state.session_id = chunk.session_id
    state.source_id = chunk.source_id
    state.site = chunk.site
    state.side = chunk.side
    state.clock_segment = chunk.clock_segment


def _replay_last(state: StreamState, chunk: EmgChunk, disposition: str) -> StreamScreenResult:
    if state.last_result is None:
        return _empty_result(
            chunk=chunk, state=state, disposition=disposition, status="unavailable",
            risk=None, risk_level="unknown", reason="out_of_order_before_any_result",
            baseline_ready=False, baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
        )
    return replace(state.last_result, disposition=disposition)


def _validated_rate(chunk: EmgChunk) -> bool:
    return abs(float(chunk.sample_rate_hz) - float(CAUSAL_PARAMS["sampling_rate_hz"])) <= 1e-9


def screen_stream(chunk: EmgChunk, state: StreamState) -> StreamScreenResult:
    """Screen one already-arrived T1 chunk; return an immutable risk snapshot.

    Parameters
    ----------
    chunk:
        Native raw 500 Hz EMG, in microvolts, with session time, sequence,
        identity and optional caller-provided protocol context.  Only samples
        in this chunk are appended; no look-ahead or global peak is possible.
    state:
        A05-owned mutable state for one stream.  It is updated only for a new,
        in-order message.  Exact duplicates and out-of-order arrivals are
        no-ops; new session/stream identity or a gap resets continuity.
        A rest baseline needs at least six complete observed rest windows.

    Returns
    -------
    StreamScreenResult
        ``risk`` is a heuristic [0,1] score, not a calibrated probability.
        It is None when there is not yet a sufficient valid baseline/window.
        A hit returns the affected site(s), evidence window(s) and only
        ``emg.local.*`` / ``emg.cross_modal.*`` restricted families.  Recovery
        is not cleared until two consecutive windows are observed below the
        clear threshold; gaps do not erase an unresolved recovery.
    """

    if not isinstance(chunk, EmgChunk):
        raise TypeError("chunk must be a smartmuscle.emg_quality.EmgChunk")
    if not isinstance(state, StreamState):
        raise TypeError("state must be a smartmuscle.emg_quality.StreamState")

    fp = _fingerprint(chunk)
    # Exact message-id replay is idempotent and returns the prior snapshot.
    if chunk.message_id is not None and chunk.message_id in state.processed:
        old_fp, old_result = state.processed[chunk.message_id]
        if old_fp == fp:
            return replace(old_result, disposition="duplicate")
        return _empty_result(
            chunk=chunk, state=state, disposition="message_conflict", status="unavailable",
            risk=None, risk_level="unknown", reason="message_id_conflict",
            baseline_ready=len(state.baseline_metrics) >= int(CAUSAL_PARAMS["min_rest_windows"]),
            baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
        )

    # Detect a new session / logical stream before sequence checks.  That is
    # an explicit new state scope, never data from the previous session.
    old_identity_exists = state.session_id is not None or state.source_id is not None
    if old_identity_exists and chunk.session_id != state.session_id:
        _reset_identity(state, chunk)
        identity_disposition = "session_reset"
    elif old_identity_exists and (chunk.source_id, chunk.site, chunk.side, chunk.clock_segment) != (
        state.source_id, state.site, state.side, state.clock_segment
    ):
        _reset_identity(state, chunk)
        identity_disposition = "identity_reset"
    else:
        identity_disposition = "assessed"
        if not old_identity_exists:
            state.session_id = chunk.session_id
            state.source_id = chunk.source_id
            state.site = chunk.site
            state.side = chunk.side
            state.clock_segment = chunk.clock_segment

    if not _validated_rate(chunk):
        return _empty_result(
            chunk=chunk, state=state, disposition=identity_disposition, status="unavailable",
            risk=None, risk_level="unknown", reason="invalid_sample_rate",
            baseline_ready=False, baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
        )

    # Sequence ordering / duplicate without an explicit message id.
    if state.last_sequence is not None:
        if chunk.sequence < state.last_sequence:
            return _replay_last(state, chunk, "out_of_order")
        if chunk.sequence == state.last_sequence:
            if state.last_chunk_key == fp:
                return replace(state.last_result, disposition="duplicate") if state.last_result else _replay_last(state, chunk, "duplicate")
            return _replay_last(state, chunk, "out_of_order")
    if state.last_end_ms is not None and chunk.start_ms < state.last_end_ms - _TOL_MS:
        return _replay_last(state, chunk, "out_of_order")

    samples = np.asarray(chunk.samples_uv, dtype=float)
    if samples.ndim != 1:
        return _empty_result(
            chunk=chunk, state=state, disposition=identity_disposition, status="unavailable",
            risk=None, risk_level="unknown", reason="emg_not_one_dimensional",
            baseline_ready=False, baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
        )
    n = int(samples.size)

    # An empty gap marker is a discontinuity event, not a waveform window.
    if n == 0:
        if chunk.gap_before:
            state._clear_continuity()
            if state.episode is not None:
                result = _blocked_result(
                    chunk=chunk, state=state, disposition="gap_reset", status="recovery_pending",
                    reason="stream_gap_reset_recovery_unobserved", risk=state.episode.risk,
                    window=None, evidence=None,
                )
                _remember(state, chunk, fp, result)
                return result
        result = _empty_result(
            chunk=chunk, state=state, disposition=(identity_disposition if not chunk.gap_before else "gap_reset"),
            status="unavailable", risk=None, risk_level="unknown",
            reason="stream_gap_reset_empty_chunk" if chunk.gap_before else "empty_chunk",
            baseline_ready=False, baseline_window_count=0, epoch=state.generation,
        )
        _remember(state, chunk, fp, result)
        return result

    gap_reason: str | None = None
    if chunk.gap_before:
        gap_reason = "gap_before"
    elif state.last_end_ms is not None:
        delta = chunk.start_ms - state.last_end_ms
        if abs(delta) > _TOL_MS:
            gap_reason = "time_gap" if delta > 0 else "time_overlap"
        elif state.last_sequence is not None and chunk.sequence > state.last_sequence + 1:
            gap_reason = "sequence_gap"

    if gap_reason == "time_overlap":
        return _replay_last(state, chunk, "out_of_order")
    if gap_reason is not None:
        # A discontinuity invalidates the causal baseline/window but never
        # silently clears an unresolved artifact-recovery restriction.
        state.generation += 1
        state._clear_continuity()
        identity_disposition = "gap_reset"

    # Accept the continuity metadata for this new in-order message.
    state.last_sequence = chunk.sequence
    state.last_end_ms = float(chunk.end_ms)
    state.last_chunk_key = fp

    if chunk.saturated:
        state.buffer.clear()
        state.last_context = chunk.context
        if state.episode is not None:
            result = _blocked_result(
                chunk=chunk, state=state, disposition=identity_disposition, status="recovery_pending",
                reason="sensor_saturated_recovery_unobserved", risk=state.episode.risk,
                window=None, evidence=None,
            )
        else:
            result = _empty_result(
                chunk=chunk, state=state, disposition=identity_disposition,
                status="unavailable", risk=None, risk_level="unknown", reason="sensor_saturated",
                baseline_ready=len(state.baseline_metrics) >= int(CAUSAL_PARAMS["min_rest_windows"]),
                baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
            )
        _remember(state, chunk, fp, result)
        return result

    if n > 0 and not np.isfinite(samples).all():
        state.buffer.clear()
        state.last_context = chunk.context
        if state.episode is not None:
            result = _blocked_result(
                chunk=chunk, state=state, disposition=identity_disposition, status="recovery_pending",
                reason="non_finite_emg_recovery_unobserved", risk=state.episode.risk,
                window=None, evidence=None,
            )
        else:
            result = _empty_result(
                chunk=chunk, state=state, disposition=identity_disposition,
                status="unavailable", risk=None, risk_level="unknown", reason="non_finite_emg",
                baseline_ready=len(state.baseline_metrics) >= int(CAUSAL_PARAMS["min_rest_windows"]),
                baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
            )
        _remember(state, chunk, fp, result)
        return result

    # Context change is a window boundary: never combine rest and exercise
    # samples in one trailing window.  The previously learned rest baseline is
    # retained unless a logical discontinuity cleared it above.
    if state.last_context is not None and state.last_context != chunk.context:
        state.buffer.clear()
    state.last_context = chunk.context
    state.buffer.extend(float(v) for v in samples.tolist())
    window_samples = int(CAUSAL_PARAMS["trailing_window_samples"])
    if len(state.buffer) > window_samples:
        del state.buffer[: len(state.buffer) - window_samples]

    if len(state.buffer) < window_samples:
        if state.episode is not None:
            result = _blocked_result(
                chunk=chunk, state=state, disposition=identity_disposition, status="recovery_pending",
                reason="recovery_unobserved_trailing_window_incomplete", risk=state.episode.risk,
                window=None, evidence=None,
            )
        else:
            result = _empty_result(
                chunk=chunk, state=state, disposition=identity_disposition,
                status="unavailable", risk=None, risk_level="unknown",
                reason="trailing_window_incomplete",
                baseline_ready=len(state.baseline_metrics) >= int(CAUSAL_PARAMS["min_rest_windows"]),
                baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
            )
        _remember(state, chunk, fp, result)
        return result

    window = TimeWindow(float(chunk.end_ms) - 200.0, float(chunk.end_ms))
    metrics, metric_reason = _window_metrics(np.asarray(state.buffer[-window_samples:], dtype=float))

    if metrics is None:
        # Never let an invalid/zero/power-insufficient window become clean.
        state.buffer.clear()
        if state.episode is not None:
            result = _blocked_result(
                chunk=chunk, state=state, disposition=identity_disposition, status="recovery_pending",
                reason=f"{metric_reason}_recovery_unobserved", risk=state.episode.risk,
                window=window, evidence=None,
            )
        else:
            result = _empty_result(
                chunk=chunk, state=state, disposition=identity_disposition,
                status="unavailable", risk=None, risk_level="unknown", reason=str(metric_reason),
                window=window,
                baseline_ready=len(state.baseline_metrics) >= int(CAUSAL_PARAMS["min_rest_windows"]),
                baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
            )
        _remember(state, chunk, fp, result)
        return result

    baseline = _baseline(state)

    # Learn only from prior/just-observed rest windows.  During the first
    # baseline-building window readiness is reported, but no clean verdict is
    # issued until a subsequent window can be compared with the existing one.
    if baseline is None:
        if chunk.context == "rest":
            state.baseline_metrics.append(metrics)
            if len(state.baseline_metrics) > int(CAUSAL_PARAMS["rest_history_max"]):
                del state.baseline_metrics[: len(state.baseline_metrics) - int(CAUSAL_PARAMS["rest_history_max"])]
        if state.episode is not None:
            result = _blocked_result(
                chunk=chunk, state=state, disposition=identity_disposition, status="recovery_pending",
                reason="recovery_unobserved_insufficient_rest_baseline", risk=state.episode.risk,
                window=window, evidence=None,
            )
        else:
            result = _empty_result(
                chunk=chunk, state=state, disposition=identity_disposition,
                status="unavailable", risk=None, risk_level="unknown",
                reason="baseline_learning" if chunk.context == "rest" else "insufficient_rest_baseline",
                window=window,
                baseline_ready=len(state.baseline_metrics) >= int(CAUSAL_PARAMS["min_rest_windows"]),
                baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
            )
        _remember(state, chunk, fp, result)
        return result

    z = _z_values(metrics, baseline)
    risk, zmax = _risk_score(z)
    evidence = _safe_evidence(z)

    if state.episode is not None:
        ep = state.episode
        clean = (
            float(z["low_ratio_z"]) <= float(CAUSAL_PARAMS["clear_z"])
            and float(z["crest_z"]) <= float(CAUSAL_PARAMS["clear_z"])
            and float(z["rms_ratio"]) >= 0.0
        )
        if clean:
            ep.recovery_clean_windows += 1
            if ep.recovery_clean_windows >= int(CAUSAL_PARAMS["recovery_windows"]):
                state.episode = None
                result = _empty_result(
                    chunk=chunk, state=state, disposition=identity_disposition,
                    status="cleared", risk=float(risk), risk_level="none",
                    reason="recovery_observed", window=window, evidence=evidence,
                    baseline_ready=True, baseline_window_count=len(state.baseline_metrics),
                    epoch=state.generation,
                )
                _remember(state, chunk, fp, result)
                return result
            result = _blocked_result(
                chunk=chunk, state=state, disposition=identity_disposition,
                status="recovery_pending", reason="recovery_window_clean_but_need_more",
                risk=ep.risk, window=window, evidence=evidence,
            )
            _remember(state, chunk, fp, result)
            return result
        ep.recovery_clean_windows = 0
        ep.risk = max(ep.risk, risk)
        if risk >= 0.5 and window not in ep.windows and len(ep.windows) < 32:
            ep.windows.append(window)
        result = _blocked_result(
            chunk=chunk, state=state, disposition=identity_disposition,
            status="recovery_pending", reason="artifact_like_window_during_recovery",
            risk=ep.risk, window=window, evidence=evidence,
        )
        _remember(state, chunk, fp, result)
        return result

    suspect = zmax >= float(CAUSAL_PARAMS["suspect_z"])
    if suspect:
        scope = "window" if chunk.site else "session"
        episode = _Episode(
            risk=float(risk),
            scope=scope,
            site=chunk.site,
            onset_window=window,
            windows=[window],
            reason="contact_artifact_suspect_causal_thresholds",
        )
        state.episode = episode
        result = _blocked_result(
            chunk=chunk, state=state, disposition=identity_disposition,
            status="suspected", reason=episode.reason, risk=episode.risk,
            window=window, evidence=evidence,
        )
        _remember(state, chunk, fp, result)
        return result

    # A normal rest window is allowed to refine the robust prior baseline only
    # after it passed the already-fitted baseline; a suspect window never is.
    if chunk.context == "rest":
        state.baseline_metrics.append(metrics)
        if len(state.baseline_metrics) > int(CAUSAL_PARAMS["rest_history_max"]):
            del state.baseline_metrics[: len(state.baseline_metrics) - int(CAUSAL_PARAMS["rest_history_max"])]
    result = _empty_result(
        chunk=chunk, state=state, disposition=identity_disposition,
        status="clean", risk=float(risk), risk_level="none",
        reason="trailing_window_below_suspect_thresholds", window=window,
        evidence=evidence, baseline_ready=True,
        baseline_window_count=len(state.baseline_metrics), epoch=state.generation,
    )
    _remember(state, chunk, fp, result)
    return result


def _remember(state: StreamState, chunk: EmgChunk, fp: tuple[Any, ...], result: StreamScreenResult) -> None:
    state.last_result = result
    if chunk.message_id is not None:
        state.processed[chunk.message_id] = (fp, result)
        state.processed.move_to_end(chunk.message_id)
        while len(state.processed) > _MAX_PROCESSED:
            state.processed.popitem(last=False)


__all__ = ["EmgChunk", "StreamState", "StreamScreenResult", "screen_stream"]
