"""Build the A10 whole-session and A12 physical-time feature samples.

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A07/build_feature_samples.py

Writes only under experiments/A07/samples/.
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.emg_features import (  # noqa: E402
    CONTRACT_VERSION,
    EmgChunk,
    EmgProcessState,
    MODULE_VERSION,
    phase_features,
    process_emg,
    whole_session_features,
)

OUT = E / "experiments" / "A07" / "samples"
OUT.mkdir(parents=True, exist_ok=True)


def _sha(values):
    arr = np.asarray(values, dtype="<f8")
    return hashlib.sha256(arr.tobytes()).hexdigest()


def build_a10_sample() -> dict:
    n = 5000
    t = np.arange(n, dtype=np.float64) / 500.0
    emg = 20.0 * np.sin(2.0 * np.pi * 80.0 * t)
    k = n // 10
    flex = 5.0 + 2.0 * np.sin(np.arange(k) / 20.0) + 0.01 * np.arange(k)
    rep = {"start_ms": 1000.0, "end_ms": 2000.0, "rep_id": "a07-demo-rep-1",
           "set_id": "a07-demo-set-1", "session_id": "a07-demo-session-1"}
    signals = {"emg": emg, "flex": flex}
    provider = whole_session_features(rep, signals)
    return {
        "schema_version": "a07.a10_whole_session_feature_sample.v1",
        "producer": MODULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "synthetic": True,
        "purpose": ("Minimal A10-callable whole-repetition RMS/MDF sample. A10 uses this "
                    "mapping as a07_feature_provider(rep, signals) -> FeatureVector mapping."),
        "input": {
            "rep": rep,
            "emg_len": n, "flex_len": int(k),
            "emg_sha256_f64le": _sha(emg), "flex_sha256_f64le": _sha(flex),
            "emg_formula": "20*sin(2*pi*80*i/500), i=0..4999",
            "flex_formula": "5 + 2*sin(arange(500)/20) + 0.01*arange(500)",
            "signals": {"emg": [float(v) for v in emg], "flex": [float(v) for v in flex]},
        },
        "provider_output": provider,
        "minimal_call": [
            "from smartmuscle.emg_features import whole_session_features",
            "provider = whole_session_features(rep, signals)",
            "from smartmuscle.classification.routing import classify_rep",
            "classify_rep(rep, signals, availability, {'EMG_FLEX_WS': model}, a07_feature_provider=whole_session_features)",
        ],
        "read_only_provenance": {
            "mdf_profile": "welch_v04", "scope": "whole_session", "branch": "raw",
            "note": "Window is one effective prediction interval [rep.start_ms,rep.end_ms); not a phase average.",
        },
    }


def build_a12_sample() -> dict:
    n = 1000
    start_ms = 10000.0
    t = np.arange(n, dtype=np.float64) / 500.0
    raw = 20.0 * np.sin(2.0 * np.pi * 80.0 * t + 0.2) + 3.0 * np.sin(2.0 * np.pi * 50.0 * t)
    state = EmgProcessState()
    chunk = EmgChunk(
        samples_uv=raw, start_ms=start_ms, seq=0, session_id="a07-demo-session-1",
        source_id="a07-demo-emg-1", clock_segment="a07-demo-clock-1", message_id="a07-demo-chunk-1",
    )
    proc = process_emg(chunk, state)
    snapshot = state.snapshot()
    phase = {
        "phase_type": "concentric", "start_ms": 10300.0, "end_ms": 11200.0,
        "status": "pending", "phase_id": "a07-demo-phase-concentric-1",
        "session_id": "a07-demo-session-1", "set_id": "a07-demo-set-1", "rep_id": "a07-demo-rep-1",
    }
    quality = {"status": "clean", "quality": 1.0}
    result = phase_features(snapshot, phase, quality)
    result_dict = result.to_dict()
    env = result_dict["envelope"] or {}
    return {
        "schema_version": "a07.a12_phase_feature_sample.v1",
        "producer": MODULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "synthetic": True,
        "purpose": ("Physical-time feature sample for A12 progress projection. Use envelope.time_ms / "
                    "spectrum.window_start_ms and never re-window or stretch EMG on a progress axis."),
        "how_to_use_for_a12": {
            "projection_inputs": [
                "envelope.time_ms (midpoint session ms) + envelope.value_uv",
                "spectrum.window_start_ms (session ms) and spectrum.mdf_hz (one scalar for this phase)",
                "metrics.cog_ms/cog_pct are already session-time / phase-relative scalars",
            ],
            "rule": "Only project already-computed native-time features; do not recompute MDF on stretched samples.",
        },
        "input": {
            "chunk": {
                "start_ms": start_ms, "seq": 0, "session_id": "a07-demo-session-1",
                "source_id": "a07-demo-emg-1", "clock_segment": "a07-demo-clock-1",
                "message_id": "a07-demo-chunk-1",
                "samples_uv": [float(v) for v in raw],
            },
            "phase": phase,
            "quality": quality,
            "process_disposition": proc.disposition,
            "chunk_envelope_points": len(proc.envelope_uv),
            "warmup_samples": len(proc.warm),
            "warmup_mask_true_count": int(sum(proc.warm)),
            "state_generation": state.generation,
            "chunk_raw_sha256_f64le": _sha(raw),
            "rest_baseline": None,
            "threshold_source_note": "no rest baseline supplied: threshold = 0.20 * envelope peak",
        },
        "result": result_dict,
        "checks": {
            "n_envelope_points": len(env.get("time_ms", [])),
            "first_envelope_time_ms": env.get("time_ms", [None])[0],
            "last_envelope_time_ms": env.get("time_ms", [None])[-1],
            "first_window_start_ms": env.get("window_start_ms", [None])[0],
            "hop_ms": env.get("hop_ms"),
            "n_windows": result_dict["spectrum"]["n_windows"] if result_dict["spectrum"] else None,
            "window_start_ms": result_dict["spectrum"]["window_start_ms"] if result_dict["spectrum"] else None,
        },
    }


def main() -> None:
    a10 = build_a10_sample()
    a12 = build_a12_sample()
    p10 = OUT / "a10_whole_session_feature_sample.v1.json"
    p12 = OUT / "a12_phase_feature_sample.v1.json"
    p10.write_text(json.dumps(a10, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    p12.write_text(json.dumps(a12, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print("wrote", p10, p10.stat().st_size)
    print("wrote", p12, p12.stat().st_size)
    print(json.dumps(a12["checks"], ensure_ascii=False))
    print("A10 values[:2]", a10["provider_output"]["values"][:2])


if __name__ == "__main__":
    main()
