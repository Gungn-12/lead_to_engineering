"""Record the three mandatory A12 checks with input / expected / actual.

Run from E::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A12/verify_required_checks.py

Writes ``required_checks.v1.json``.
"""

from __future__ import annotations

import copy
import json
import math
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


def _arr(value):
    return round(float(value), 12)


def build_check1():
    t_emg = np.arange(0.0, 500.0 + 1e-9, 2.0)
    emg = np.where(t_emg < 104.0, 0.5, 100.0)
    t_imu = 5.0 + np.arange(0.0, 50.0) * 10.0
    magnitude = np.where(t_imu < 135.0, 0.05, 1.0)
    gyro = np.column_stack([magnitude, np.zeros_like(magnitude), np.zeros_like(magnitude)])
    native = {
        "session_id": "sess-a12-check1",
        "set_id": "set-a12-check1",
        "rep_id": "rep-a12-check1",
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


def check1():
    native, quality, delays, config = build_check1()
    result = estimate_onsets(native, quality, delays, config=config)
    diff = result.differences["imu_minus_emg"]
    actual = {
        "emg_observed_ms": result.channels["emg"].observed_ms,
        "emg_delay_ms": result.channels["emg"].delay_ms,
        "emg_corrected_ms": result.channels["emg"].corrected_ms,
        "imu_observed_ms": result.channels["imu"].observed_ms,
        "imu_delay_ms": result.channels["imu"].delay_ms,
        "imu_corrected_ms": result.channels["imu"].corrected_ms,
        "difference_ms": diff.difference_ms,
        "uncertainty_ms": diff.uncertainty_ms,
        "interval_lower_ms": diff.interval_lower_ms,
        "interval_upper_ms": diff.interval_upper_ms,
        "includes_zero": diff.includes_zero,
        "order": diff.order,
    }
    expected = {
        "emg_corrected_ms": 100.0,
        "imu_corrected_ms": 130.0,
        "difference_ms": 30.0,
        "uncertainty_ms": 35.0,
        "interval_lower_ms": -5.0,
        "interval_upper_ms": 65.0,
        "includes_zero": True,
        "order": "uncertain",
    }
    passed = all(
        actual[key] == expected[key]
        if isinstance(expected[key], (bool, str))
        else math.isclose(actual[key], expected[key], abs_tol=1e-9)
        for key in expected
    )
    # A companion case: a narrower bound of +/- 10 ms orders IMU later than EMG.
    narrower = dict(delays)
    narrower["combined_uncertainty_ms"] = 10.0
    narrow_result = estimate_onsets(native, quality, narrower, config=config)
    narrow = narrow_result.differences["imu_minus_emg"]
    return {
        "id": "C1",
        "requirement": "EMG observed 104 ms delay 4; IMU observed 135 ms delay 5 -> +30 ms; "
        "if error +/-35 ms the order is uncertain",
        "input": {
            "emg_samples_start_ms": 0.0,
            "emg_sampling_rate_hz": 500.0,
            "emg_step_time_ms": 104.0,
            "imu_start_ms": 5.0,
            "imu_sampling_rate_hz": 100.0,
            "imu_step_time_ms": 135.0,
            "rep_start_ms": 80.0,
            "rep_end_ms": 2000.0,
            "search_start_ms": 0.0,
            "search_end_ms": 500.0,
            "emg_envelope_window_ms": 2.0,
            "quality": {"emg": "clean", "imu": "clean"},
            "delays": delays,
        },
        "expected": expected,
        "actual": actual,
        "tolerance": "abs 1e-9 ms (exact sample times on the constructed grid)",
        "passed": passed,
        "companion_narrow_bound": {
            "combined_uncertainty_ms": 10.0,
            "difference_ms": narrow.difference_ms,
            "includes_zero": narrow.includes_zero,
            "order": narrow.order,
            "expect": {"difference_ms": 30.0, "includes_zero": False, "order": "imu_later"},
            "passed": narrow.order == "imu_later" and narrow.includes_zero is False,
        },
    }


def _rep(rep_id, concentric_ms, *, emg=None):
    mid = float(concentric_ms)
    item = {
        "rep_id": rep_id,
        "qualified": True,
        "sync_ok": True,
        "phases": [
            {"phase_type": "concentric", "start_ms": 0.0, "end_ms": mid},
            {"phase_type": "eccentric", "start_ms": mid, "end_ms": 2.0 * mid},
        ],
        "kinematic_anchors": [
            {"name": "concentric_peak", "phase_type": "concentric", "time_ms": 0.25 * mid}
        ],
    }
    if emg is not None:
        item["envelope"] = emg
    return item


def check2():
    reps = [_rep("rep-2s", 1000.0), _rep("rep-4s", 2000.0), _rep("rep-3s", 1500.0)]
    mapping = fit_progress(copy.deepcopy(reps))
    p2 = mapping.to_progress("rep-2s", 250.0)
    p4 = mapping.to_progress("rep-4s", 500.0)
    back = mapping.to_time("rep-2s", p2)
    # Change only EMG; the kinematic flow is unchanged.
    changed = copy.deepcopy(reps)
    for index, rep in enumerate(changed):
        rep["envelope"] = {"time_ms": [1.0, 2.0], "value_uv": [999.0 + index, 1000.0 + index]}
        rep["emg_features"] = {"mdf_hz": 12.0 + index}
    mapping_changed = fit_progress(changed)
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
        },
        {
            "rep_id": "rep-4s",
            "phase_type": "concentric",
            "start_ms": 0.0,
            "end_ms": 2000.0,
            "envelope": {
                "status": "available",
                "time_ms": [0.0, 500.0, 1200.0, 2000.0],
                "value_uv": [1.0, 50.0, 2.0, 3.0],
            },
        },
    ]
    projection = project_features(mapping, features)
    peak_2s = projection.projection("rep-2s").envelope.peak_progress_pct
    peak_4s = projection.projection("rep-4s").envelope.peak_progress_pct
    actual = {
        "rep_2s_peak_time_ms": 250.0,
        "rep_2s_peak_progress_pct": p2,
        "rep_4s_peak_time_ms": 500.0,
        "rep_4s_peak_progress_pct": p4,
        "envelope_peak_progress_rep_2s_pct": peak_2s,
        "envelope_peak_progress_rep_4s_pct": peak_4s,
        "inverse_time_of_12_5_pct_ms": back,
        "mapping_digest": mapping.mapping_digest,
        "mapping_digest_after_emg_change": mapping_changed.mapping_digest,
    }
    expected = {
        "rep_2s_peak_progress_pct": 12.5,
        "rep_4s_peak_progress_pct": 12.5,
        "inverse_time_of_12_5_pct_ms": 250.0,
    }
    passed = (
        math.isclose(p2, 12.5, abs_tol=1e-9)
        and math.isclose(p4, 12.5, abs_tol=1e-9)
        and math.isclose(back, 250.0, abs_tol=1e-9)
        and math.isclose(peak_2s, 12.5, abs_tol=1e-9)
        and math.isclose(peak_4s, 12.5, abs_tol=1e-9)
        and mapping.mapping_digest == mapping_changed.mapping_digest
    )
    return {
        "id": "C2",
        "requirement": "2 s and 4 s same-shape corresponding peaks map to the same progress; "
        "changing EMG leaves the mechanical mapping identical; inverse restores the original time",
        "input": {"template_reps": ["rep-2s", "rep-4s", "rep-3s"], "phase": "concentric",
                  "peak_times_ms": {"rep-2s": 250.0, "rep-4s": 500.0}},
        "expected": expected,
        "actual": actual,
        "tolerance": "abs 1e-9 % / ms",
        "passed": bool(passed),
    }


def check3():
    two = [_rep("rep-2s", 1000.0), _rep("rep-4s", 2000.0)]
    two_mapping = fit_progress(two)
    # contaminated window: three good + one contaminated -> excluded with reason
    four = [_rep("rep-2s", 1000.0), _rep("rep-4s", 2000.0), _rep("rep-3s", 1500.0),
            _rep("rep-5s", 2500.0)]
    four[1]["qualified"] = False
    four[1]["exclusion_reason"] = "contaminated_window"
    contaminated = fit_progress(four)
    # missing sync
    missing_sync = fit_progress([_rep("rep-2s", 1000.0),
                                 {**_rep("rep-4s", 2000.0), "sync_ok": False},
                                 _rep("rep-3s", 1500.0)])
    # monotonicity violation: anchor after the turn boundary
    bad = [_rep("rep-2s", 1000.0), _rep("rep-4s", 2000.0), _rep("rep-3s", 1500.0)]
    bad[0]["kinematic_anchors"][0]["time_ms"] = 1200.0
    non_monotonic = fit_progress(bad)
    actual = {
        "two_valid_reps_status": two_mapping.status,
        "two_valid_reps_reason": two_mapping.reason,
        "two_valid_reps_template_established": two_mapping.template_established,
        "contaminated_excluded": contaminated.diagnostics["excluded"],
        "contaminated_template_ids": list(contaminated.template.source_rep_ids)
        if contaminated.template
        else None,
        "missing_sync_status": missing_sync.status,
        "missing_sync_excluded": missing_sync.diagnostics["excluded"],
        "non_monotonic_status": non_monotonic.status,
        "non_monotonic_reason": non_monotonic.reason,
        "non_monotonic_detail": non_monotonic.diagnostics.get("non_monotonic_anchors"),
        "unfrozen_parameter_count": len(load_config_diagnostics()),
        "unfrozen_parameters": load_config_diagnostics(),
    }
    passed = (
        two_mapping.status == "unavailable"
        and two_mapping.reason == "insufficient_qualified_reps"
        and two_mapping.template_established is False
        and any(item["rep_id"] == "rep-4s" and "contaminated_window" in item["reasons"]
                for item in contaminated.diagnostics["excluded"])
        and missing_sync.status == "unavailable"
        and any("sync_missing" in item["reasons"] for item in missing_sync.diagnostics["excluded"])
        and non_monotonic.status == "unavailable"
        and non_monotonic.reason == "non_monotonic_anchors"
        and actual["unfrozen_parameter_count"] > 0
    )
    return {
        "id": "C3",
        "requirement": "two valid reps cannot establish a three-rep template; contaminated window, "
        "missing sync, monotonicity violation and unfrozen parameters are diagnosable",
        "input": {"two_reps": ["rep-2s", "rep-4s"], "contaminated_rep": "rep-4s",
                  "missing_sync_rep": "rep-4s", "monotonic_anchor_time_ms": 1200.0},
        "expected": {
            "two_valid_reps_status": "unavailable",
            "two_valid_reps_reason": "insufficient_qualified_reps",
            "two_valid_reps_template_established": False,
            "non_monotonic_reason": "non_monotonic_anchors",
            "unfrozen_parameter_count_positive": True,
        },
        "actual": actual,
        "tolerance": "discrete status/reason assertions",
        "passed": bool(passed),
    }


def load_config_diagnostics():
    from smartmuscle.alignment import unfrozen_parameters

    return list(unfrozen_parameters(load_config()))


def main() -> int:
    checks = [check1(), check2(), check3()]
    payload = {
        "schema_version": "a12.required_checks.v1",
        "producer": "A12-B5-R1",
        "evidence_level": "deterministic synthetic checks (not real-device validation)",
        "all_passed": all(item["passed"] for item in checks),
        "checks": checks,
    }
    text = json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n"
    (OUT / "required_checks.v1.json").write_text(text, encoding="utf-8")
    print(json.dumps({"all_passed": payload["all_passed"],
                      "checks": [{"id": c["id"], "passed": c["passed"]} for c in checks]}))
    return 0 if payload["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
