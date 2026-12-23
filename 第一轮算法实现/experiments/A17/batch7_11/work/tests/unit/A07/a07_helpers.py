"""Shared synthetic builders for A07 tests (all obviously synthetic)."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from smartmuscle.emg_features import EmgSignal

ROOT = Path(__file__).resolve().parents[3]
FIXED = ROOT / "experiments" / "A07" / "fixed_vectors"


def sine(amp: float, freq: float, n: int, phase: float = 0.0, fs: float = 500.0) -> np.ndarray:
    t = np.arange(n, dtype=np.float64) / fs
    return amp * np.sin(2.0 * np.pi * freq * t + phase)


def make_signal(
    n: int = 1500,
    *,
    freq: float = 80.0,
    amp: float = 10.0,
    start_ms: float = 0.0,
    raw: np.ndarray | None = None,
    filtered: np.ndarray | None = None,
    valid_mask=None,
    gaps=(),
    source_ids: tuple[str, ...] = ("emg-1",),
    session_id: str = "sess-1",
    set_id: str = "set-1",
    rep_id: str = "rep-1",
    rest_baseline=None,
) -> EmgSignal:
    x = sine(amp, freq, n)
    raw_arr = x if raw is None else np.asarray(raw, dtype=np.float64)
    filt_arr = x if filtered is None else np.asarray(filtered, dtype=np.float64)
    return EmgSignal(
        raw_uv=tuple(float(v) for v in raw_arr),
        filtered_uv=tuple(float(v) for v in filt_arr),
        start_ms=float(start_ms),
        sampling_rate_hz=500.0,
        gaps=tuple(gaps),
        valid_mask=None if valid_mask is None else tuple(bool(v) for v in valid_mask),
        source_ids=tuple(source_ids),
        session_id=session_id,
        set_id=set_id,
        rep_id=rep_id,
        rest_baseline=rest_baseline,
    )


def clean_quality(**extra):
    payload = {"status": "clean", "quality": 1.0}
    payload.update(extra)
    return payload


def phase(start_ms: float, end_ms: float, phase_type: str = "concentric", **extra):
    payload = {
        "phase_type": phase_type,
        "start_ms": float(start_ms),
        "end_ms": float(end_ms),
        "status": "pending",
    }
    payload.update(extra)
    return payload
