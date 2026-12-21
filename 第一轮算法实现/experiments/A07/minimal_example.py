"""Small, runnable A07 example (synthetic data only).

Run from E:
    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A07/minimal_example.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.emg_features import (  # noqa: E402
    EmgChunk,
    EmgProcessState,
    phase_features,
    process_emg,
    trend_by_phase,
    welch_v04,
    whole_session_features,
)


def main() -> None:
    # 1) New deployment Welch MDF: 255/256/384 samples -> 0/1/2 windows.
    t = np.arange(900) / 500.0
    pure80 = np.sin(2.0 * np.pi * 80.0 * t)
    print("window_counts", [welch_v04(pure80[:n]).n_windows for n in (255, 256, 384)])
    w = welch_v04(pure80)
    print("welch_v04", {"status": w.status, "mdf_hz": round(w.mdf_hz, 5),
                        "band_ratios": {k: round(v, 6) for k, v in w.band_ratios.items()}})

    # 2) Causal state -> snapshot -> phase features on session-time ms.
    n = 1000
    raw = 20.0 * np.sin(2.0 * np.pi * 80.0 * (np.arange(n) / 500.0))
    state = EmgProcessState()
    r = process_emg(EmgChunk(samples_uv=raw, start_ms=0.0, seq=0, session_id="demo",
                            source_id="emg-1", clock_segment="clock-1"), state)
    assert r.disposition == "accepted" and sum(r.warm) == 125
    result = phase_features(
        state.snapshot(),
        {"phase_type": "concentric", "start_ms": 300.0, "end_ms": 1200.0, "status": "pending"},
        {"status": "clean", "quality": 1.0},
    )
    print("phase", {"status": result.status, "n_windows": result.value("n_windows"),
                    "mdf_hz": round(result.value("mdf_hz"), 4),
                    "rms_uv": round(result.value("rms_uv"), 4),
                    "n_envelope": result.value("n_envelope_windows"),
                    "envelope_time0_ms": result.envelope["time_ms"][0],
                    "cog_pct": round(result.value("cog_pct"), 4)})

    # 3) A10 whole-repetition 14-d provider (frozen EMG_FLEX_WS spec).
    n2 = 5000
    t2 = np.arange(n2) / 500.0
    signals = {"emg": 20.0 * np.sin(2.0 * np.pi * 80.0 * t2),
               "flex": 5.0 + 2.0 * np.sin(np.arange(n2 // 10) / 20.0)}
    rep = {"start_ms": 1000.0, "end_ms": 2000.0, "rep_id": "demo-rep"}
    provider = whole_session_features(rep, signals)
    print("a10_provider", {"scope": provider["feature_scope"], "mdf_profile": provider["mdf_profile"],
                           "branch": provider["branch"], "dim": len(provider["values"]),
                           "emg_rms_uV": round(provider["values"][0], 4),
                           "emg_mdf_Hz": round(provider["values"][1], 4)})

    # 4) Theil–Sen same-set/same-phase trend (3 synthetic points).
    points = []
    for i in range(3):
        points.append({
            "session_id": "demo", "set_id": "set-1", "rep_id": f"rep-{i}",
            "phase_type": "concentric", "rep_order": i,
            "mdf_hz": 100.0 - 2.0 * i, "band_20_60_ratio": 0.2 + 0.01 * i,
        })
    trend = trend_by_phase(points)[0]
    print("trend", {"n_used": trend.n_used, "mdf_slope": trend.mdf.slope,
                    "low_band_slope": trend.low_band_ratio.slope})

    # 5) Contract adapter sanity: evidence and metric records for the phase result.
    from smartmuscle.core import validate_record
    from smartmuscle.emg_features import phase_evidence_record, phase_metric_records

    ev = phase_evidence_record(result, record_id="a07-demo-evidence", revision=1,
                               source_ids=("emg-1",), event_time_ms=300.0, available_at_ms=1200.0)
    assert validate_record(ev).valid
    metrics = phase_metric_records(result, id_prefix="a07-demo", revision=1,
                                   source_ids=("emg-1",), event_time_ms=300.0, available_at_ms=1200.0)
    assert all(validate_record(record).valid for record in metrics)
    print("contract_records", {"evidence_valid": True, "metric_count": len(metrics)})

    print("ok")


if __name__ == "__main__":
    main()
