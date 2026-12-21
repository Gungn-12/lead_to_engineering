"""A12 minimal executable example (deterministic synthetic inputs).

Run from E::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A12/minimal_example.py

Writes ``minimal_example_output.json`` next to this file.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.alignment import (  # noqa: E402
    estimate_onsets,
    fit_progress,
    load_config,
    project_features,
    replace_config,
)

OUT = Path(__file__).resolve().parent


def onset_inputs():
    t_emg = np.arange(0.0, 500.0 + 1e-9, 2.0)
    emg = np.where(t_emg < 104.0, 0.5, 100.0)
    t_imu = 5.0 + np.arange(0.0, 50.0) * 10.0
    magnitude = np.where(t_imu < 135.0, 0.05, 1.0)
    gyro = np.column_stack([magnitude, np.zeros_like(magnitude), np.zeros_like(magnitude)])
    native = {
        "session_id": "sess-min",
        "set_id": "set-min",
        "rep_id": "rep-min",
        "rep_start_ms": 80.0,
        "rep_end_ms": 2000.0,
        "search_start_ms": 0.0,
        "search_end_ms": 500.0,
        "channels": {
            "emg": {"samples_uv": emg.tolist(), "start_ms": 0.0, "sampling_rate_hz": 500.0},
            "imu": {"gyro_rad_s": gyro.tolist(), "start_ms": 5.0, "sampling_rate_hz": 100.0},
        },
    }
    quality = {"emg": "clean", "imu": "clean"}
    delays = {
        "emg": {"delay_ms": 4.0, "sync_uncertainty_ms": 5.0},
        "imu": {"delay_ms": 5.0, "sync_uncertainty_ms": 5.0},
        "combined_uncertainty_ms": 35.0,
    }
    config = replace_config(load_config(), emg_envelope_window_ms=2.0)
    return native, quality, delays, config


def template_reps():
    def rep(rep_id, concentric_ms):
        mid = concentric_ms
        end = 2.0 * concentric_ms
        return {
            "rep_id": rep_id,
            "qualified": True,
            "sync_ok": True,
            "phases": [
                {"phase_type": "concentric", "start_ms": 0.0, "end_ms": mid},
                {"phase_type": "eccentric", "start_ms": mid, "end_ms": end},
            ],
            "kinematic_anchors": [
                {"name": "concentric_peak", "phase_type": "concentric", "time_ms": 0.25 * mid}
            ],
        }

    return [rep("rep-2s", 1000.0), rep("rep-4s", 2000.0), rep("rep-3s", 1500.0)]


def main() -> int:
    native, quality, delays, config = onset_inputs()
    onsets = estimate_onsets(native, quality, delays, config=config)
    mapping = fit_progress(template_reps())
    features = [
        {
            "rep_id": "rep-2s",
            "phase_type": "concentric",
            "start_ms": 0.0,
            "end_ms": 1000.0,
            "envelope": {
                "status": "available",
                "time_ms": [0.0, 250.0, 600.0, 1000.0],
                "value_uv": [1.0, 50.0, 2.0, 3.0],
            },
            "spectrum": {
                "status": "available",
                "mdf_hz": 80.0,
                "band_ratios": {"20_60": 0.1, "60_120": 0.8, "120_210": 0.1},
            },
        }
    ]
    projection = project_features(mapping, features)
    rep_projection = projection.projection("rep-2s")
    payload = {
        "evidence_level": "deterministic_synthetic_minimal_call_not_performance",
        "entry_order": ["estimate_onsets", "fit_progress", "project_features"],
        "onset": {
            "status": onsets.status,
            "emg_observed_ms": onsets.channels["emg"].observed_ms,
            "emg_corrected_ms": onsets.channels["emg"].corrected_ms,
            "imu_observed_ms": onsets.channels["imu"].observed_ms,
            "imu_corrected_ms": onsets.channels["imu"].corrected_ms,
            "imu_minus_emg_ms": onsets.differences["imu_minus_emg"].difference_ms,
            "uncertainty_ms": onsets.differences["imu_minus_emg"].uncertainty_ms,
            "interval_ms": [
                onsets.differences["imu_minus_emg"].interval_lower_ms,
                onsets.differences["imu_minus_emg"].interval_upper_ms,
            ],
            "includes_zero": onsets.differences["imu_minus_emg"].includes_zero,
            "order": onsets.differences["imu_minus_emg"].order,
            "parameters_frozen": onsets.parameters_frozen,
        },
        "progress": {
            "status": mapping.status,
            "phase_types": list(mapping.template.phase_types) if mapping.template else None,
            "anchor_names": list(mapping.template.anchor_names) if mapping.template else None,
            "anchor_progress_pct": list(mapping.template.anchor_progress_pct)
            if mapping.template
            else None,
            "rep_2s_peak_progress_pct": mapping.to_progress("rep-2s", 250.0),
            "rep_4s_peak_progress_pct": mapping.to_progress("rep-4s", 500.0),
            "inverse_250ms_progress_pct": mapping.to_progress("rep-2s", 250.0),
            "inverse_time_ms": mapping.to_time("rep-2s", 12.5),
            "mapping_digest": mapping.mapping_digest,
        },
        "projection": {
            "status": projection.status,
            "envelope_progress_pct": list(rep_projection.envelope.progress_pct),
            "envelope_peak_progress_pct": rep_projection.envelope.peak_progress_pct,
            "mdf_value_hz": next(
                s.value for s in rep_projection.spectral_scalars if s.name == "mdf_hz"
            ),
            "mdf_progress_start_end_pct": [
                next(s.progress_start_pct for s in rep_projection.spectral_scalars if s.name == "mdf_hz"),
                next(s.progress_end_pct for s in rep_projection.spectral_scalars if s.name == "mdf_hz"),
            ],
        },
        "summary": "ok: EMG 104-4=100 ms, IMU 135-5=130 ms, diff +30 +/-35 -> uncertain; "
        "2 s and 4 s same-shape peaks both at 12.5 % progress",
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    (OUT / "minimal_example_output.json").write_text(text, encoding="utf-8")
    print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
