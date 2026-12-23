"""Deterministic synthetic builders shared by the A12 unit tests.

Every builder is synthetic (unless a test explicitly reads the saved A07/A11
samples).  No builder reads a plan label, file path class or future EMG.
"""

from __future__ import annotations

import numpy as np

from smartmuscle.alignment import AlignmentConfig, load_config, replace_config


def onset_scenario(*, include_flex: bool = False, include_emg: bool = True):
    """The task-book check-1 scenario: EMG 104 ms, IMU 135 ms observed.

    EMG starts at 0 ms (500 Hz, 104 ms is a sample), IMU starts at 5 ms
    (100 Hz, 135 ms is a sample), rep starts at 80 ms so a rest context
    exists.  A one-sample EMG envelope window makes the crossing land exactly
    on 104 ms.  Delays: EMG 4 ms, IMU 5 ms -> corrected difference +30 ms.
    """

    t_emg = np.arange(0.0, 500.0 + 1e-9, 2.0)
    emg = np.where(t_emg < 104.0, 0.5, 100.0)
    t_imu = 5.0 + np.arange(0.0, 50.0) * 10.0
    magnitude = np.where(t_imu < 135.0, 0.05, 1.0)
    gyro = np.column_stack([magnitude, np.zeros_like(magnitude), np.zeros_like(magnitude)])
    channels = {
        "emg": {
            "samples_uv": emg.tolist(),
            "start_ms": 0.0,
            "sampling_rate_hz": 500.0,
        },
        "imu": {
            "gyro_rad_s": gyro.tolist(),
            "start_ms": 5.0,
            "sampling_rate_hz": 100.0,
        },
    }
    quality = {"emg": "clean", "imu": "clean"}
    flex_info = None
    if include_flex:
        channels["flex"], flex_info = flex_ramp_scenario()
        quality["flex"] = "clean"
    native = {
        "session_id": "sess-a12",
        "set_id": "set-a12",
        "rep_id": "rep-a12-1",
        "rep_start_ms": 80.0,
        "rep_end_ms": 2000.0,
        "search_start_ms": 0.0,
        "search_end_ms": 500.0,
        "channels": channels,
    }
    delays = {
        "emg": {"delay_ms": 4.0, "sync_uncertainty_ms": 5.0},
        "imu": {"delay_ms": 5.0, "sync_uncertainty_ms": 5.0},
        "combined_uncertainty_ms": 35.0,
    }
    if include_flex:
        delays["flex"] = {"delay_ms": 3.0, "sync_uncertainty_ms": 4.0}
    config = replace_config(load_config(), emg_envelope_window_ms=2.0)
    return {
        "native": native,
        "quality": quality,
        "delays": delays,
        "config": config,
        "flex_info": flex_info,
    }


def flex_ramp_scenario():
    """Calibrated FLEX rising at 500 ADC/s from 420 ms onward (50 Hz)."""

    t_flex = np.arange(0.0, 1000.0 + 1e-9, 20.0)
    values = np.where(t_flex < 420.0, 100.0, 110.0 + (t_flex - 420.0) / 20.0 * 10.0)
    channel = {
        "values_adc": values.tolist(),
        "start_ms": 0.0,
        "sampling_rate_hz": 50.0,
        "calibration": {
            "record_type": "calibration",
            "status": "valid",
            "parameters": {
                "channels": {
                    "flex": {"calibrated": True, "polarity": 1},
                }
            },
        },
    }
    return channel, {"onset_expected_ms": 420.0, "slope_adc_per_s": 500.0}


def two_phase_rep(
    rep_id: str,
    concentric_ms: float,
    eccentric_ms: float,
    *,
    start_ms: float = 0.0,
    peak_fraction: float = 0.25,
    qualified: bool = True,
    sync_ok: bool = True,
    anchor_name: str = "concentric_peak",
):
    """A two-phase (concentric/eccentric) eligible rep with one interior anchor."""

    mid = start_ms + concentric_ms
    end = mid + eccentric_ms
    anchors = []
    if anchor_name:
        anchors.append(
            {
                "name": anchor_name,
                "phase_type": "concentric",
                "time_ms": start_ms + peak_fraction * concentric_ms,
            }
        )
    return {
        "rep_id": rep_id,
        "qualified": qualified,
        "sync_ok": sync_ok,
        "phases": [
            {
                "phase_type": "concentric",
                "start_ms": start_ms,
                "end_ms": mid,
                "status": "pending",
            },
            {
                "phase_type": "eccentric",
                "start_ms": mid,
                "end_ms": end,
                "status": "pending",
            },
        ],
        "kinematic_anchors": anchors,
    }


def same_shape_three():
    """Three same-shape reps of 2 s / 4 s / 3 s (check 2)."""

    return [
        two_phase_rep("rep-2s", 1000.0, 1000.0),
        two_phase_rep("rep-4s", 2000.0, 2000.0),
        two_phase_rep("rep-3s", 1500.0, 1500.0),
    ]


def make_feature_item(rep_id: str, envelope_times, envelope_values, *, start_ms, end_ms, phase_type="concentric"):
    return {
        "rep_id": rep_id,
        "phase_type": phase_type,
        "start_ms": float(start_ms),
        "end_ms": float(end_ms),
        "envelope": {
            "status": "available",
            "time_ms": [float(x) for x in envelope_times],
            "value_uv": [float(x) for x in envelope_values],
        },
        "spectrum": {
            "status": "available",
            "mdf_hz": 80.0,
            "mnf_hz": 81.0,
            "band_ratios": {"20_60": 0.1, "60_120": 0.8, "120_210": 0.1},
            "window_start_ms": [],
        },
    }


def make_config(**overrides) -> AlignmentConfig:
    return replace_config(load_config(), **overrides)
