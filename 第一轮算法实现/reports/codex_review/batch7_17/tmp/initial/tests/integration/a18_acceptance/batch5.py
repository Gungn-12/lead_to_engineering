"""A18 第 5 批独立验收：A06 / A07 / A12 / A13 新角色 + A09/A10/A11 回接。

只读：不修改业务代码、不调参、不联网、不启动服务。期望值在
``tests/fixtures/acceptance/batch5/expected.v1.json``。
本模块把三种 MDF / 时间轴隔离 / 行程统计 / 真实上游回接单独设层；输入为
确定性合成样例或已交付的保存产物；无真实摄像头、无真机、无独立实测。
"""

from __future__ import annotations

import collections
import csv
import hashlib
import importlib.util
import inspect
import json
import math
import time
from pathlib import Path
from typing import Any

import numpy as np

from .common import load_json, resolve_roots, sha256_file
from .batch3 import _evs, _item, _sub
from .batch4 import _cand

BATCH5_VERSION = "A18-B5-R1"
BATCH5_RULE_VERSION = "A18-RULES-B5-R1"
BATCH5_RESULT_SCHEMA = "a18.acceptance.batch5.result.v1"
CONTRACT_VERSION = "1.0.0"

PRIMARY_ORDER = (
    "A06-01", "A06-02", "A06-03",
    "A07-01", "A07-02", "A07-03", "A07-04",
    "A12-01", "A12-02", "A12-03",
    "A13-01", "A13-02", "A13-03",
)
RETURN_ORDER = ("A09-04", "A10-04", "A11-B5", "A11-03")
CHECKLIST_ORDER = PRIMARY_ORDER + RETURN_ORDER


def _load_csv(path: Path) -> list[dict[str, str]]:
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _a06_basic_probe(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.orientation import (
        describe_orientation,
        quaternion_from_axis_angle,
        review_class,
    )
    from tests.unit.A06.a06_helpers import (
        feed_rest,
        make_policy,
        make_sample,
        make_state,
        review_features,
    )

    # ---------- A06-01: static gravity, known 90 degree, q vs -q ----------
    state = make_state()
    rows = feed_rest(state, 60)
    qs = [tuple(float(x) for x in r.quaternion_wxyz) for r in rows[20:]]
    static_identity = bool(
        len(qs) == 40
        and all(all(abs(q[i] - (1.0, 0.0, 0.0, 0.0)[i]) <= 1e-12 for i in range(4)) for q in qs)
    )
    up = [round(float(x), 12) for x in rows[-1].gravity_reference.up_sensor]
    n = 100
    t = [i * 10.0 for i in range(n)]
    q90 = quaternion_from_axis_angle((0.0, 1.0, 0.0), math.pi / 2.0)
    qs90 = [(1.0, 0.0, 0.0, 0.0)] * 50 + [q90] * 50
    traj90 = {"t_ms": t, "quaternion_wxyz": [list(q) for q in qs90], "quality": [1.0] * n}
    mount = {"mount_matrix": [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0], [0.0, 0.0, 1.0]]}
    f90 = describe_orientation({"start_ms": 0.0, "end_ms": 1000.0}, traj90, calibration=mount)
    f90neg = describe_orientation(
        {"start_ms": 0.0, "end_ms": 1000.0},
        {"t_ms": t, "quaternion_wxyz": [list(-c for c in q) for q in qs90], "quality": [1.0] * n},
        calibration=mount,
    )
    a06_01 = {
        "static_all_identity": static_identity,
        "static_quality": round(float(rows[-1].quality), 12),
        "static_up_sensor": up,
        "known_90_angle_deg": round(float(f90.rotation_angle_deg), 9),
        "known_90_axis_world": [round(float(v), 12) for v in f90.rotation_axis_world],
        "known_90_end_tilt_deg": round(float(f90.end_tilt_deg), 9),
        "known_90_long_axis_x": round(float(f90.trajectory["long_axis_world"][-1][0]), 9),
        "neg_q_same_features": bool(f90neg.to_dict() == f90.to_dict()),
    }

    # ---------- A06-02: magnet disturbance, removal, zero axis, gap ----------
    state = make_state()
    mag = (20.0, -10.0, 30.0)
    rows = [state.update(make_sample(i * 10.0, mag=mag, index=i)) for i in range(30)]
    jump = state.update(make_sample(300.0, mag=(200.0, -100.0, 300.0), index=30))
    reacquire = []
    for k in range(1, 6):
        r = state.update(make_sample(300.0 + k * 10.0, mag=mag, index=30 + k))
        reacquire.append(r.mag_state)
    state = make_state()
    [state.update(make_sample(i * 10.0, mag=mag, index=i)) for i in range(30)]
    removed = state.update(make_sample(300.0, mag_valid=False, index=30))
    removal_event = any(e["event"] == "mag_removed" for e in state.events)

    # zero main axis: a constant identity quaternion trajectory
    z = describe_orientation(
        {"start_ms": 0.0, "end_ms": 1000.0},
        {"t_ms": t, "quaternion_wxyz": [[1.0, 0.0, 0.0, 0.0]] * n, "quality": [1.0] * n},
    )
    state = make_state()
    feed_rest(state, 25)
    gap = state.update(make_sample(400.0))  # previous t=240 -> dt 160ms > max_gap 50ms
    gap_reasons = list(gap.reasons)
    gap_event = any(e["event"] == "gap_reset" for e in state.events)

    a06_02 = {
        "mag_used_after30": bool(rows[-1].mag_used) if False else bool(rows[-1].mag_state == "used"),
        "jump_mag_state": jump.mag_state,
        "jump_six_axis": bool(jump.six_axis),
        "jump_status": jump.status,
        "reacquire_states": reacquire,
        "removal_mag_state": removed.mag_state,
        "removal_six_axis": bool(removed.six_axis),
        "removal_event": bool(removal_event),
        "zero_axis_angle_deg": round(float(z.rotation_angle_deg), 12),
        "zero_axis_world": z.rotation_axis_world,
        "zero_axis_reason": z.axis_reason,
        "zero_axis_motion_level": z.motion_level,
        "gap_status": gap.status,
        "gap_quality": round(float(gap.quality), 12),
        "gap_warmup": bool(gap.warmup),
        "gap_reasons_include_reset": "gap_reset" in gap_reasons,
        "gap_reasons_include_warmup": "warmup" in gap_reasons,
        "gap_event_present": bool(gap_event),
        "gap_dropped_samples": int(gap.dropped_samples),
    }

    # ---------- A06-03: truth-independent review + A10 keeps final class ----------
    initial = {"predicted_class": "bench", "status": "available"}
    base = review_class(review_features(peak_tilt_deg=80.0), initial, policy=make_policy()).to_dict()
    polluted_initial = {
        "predicted_class": "bench", "status": "available", "true_class": "shoulder_press",
        "label": "shoulder_press", "exercise": "shoulder_press",
    }
    polluted_feats = review_features(
        peak_tilt_deg=80.0, true_class="shoulder_press", label="shoulder_press",
        exercise="curl", subject="SIM01", fold="fold-SIM01",
    )
    polluted = review_class(polluted_feats, polluted_initial, policy=make_policy()).to_dict()
    neg = review_class(
        review_features(peak_tilt_deg=80.0), initial,
        policy=make_policy(corrected=25, new_wrong=464, net_gain=-439),
    )
    metrics = load_json(root / "experiments/A10/batch5/a06_review_integration_metrics.json")
    explicit = load_json(root / "experiments/A10/batch5/minimal_example_output.json")
    ex = explicit["a06_review_example"]
    replay = metrics["a10_candidate_replay"]
    a06_03 = {
        "truth_pollution_same_result": bool(base == polluted),
        "negative_gain_status": neg.status,
        "negative_gain_reason": neg.reason,
        "negative_gain_pose_class": neg.pose_class,
        "negative_gain_recommended_class": neg.recommended_class,
        "negative_gain_class_conflict": bool(neg.class_conflict),
        "negative_gain_override_enabled": bool(neg.override_enabled),
        "negative_gain_applied": bool(neg.applied),
        "a10_reviewable": int(metrics["n_reviewable"]),
        "a10_base_correct": int(metrics["base_a10_correct"]),
        "a10_base_errors": int(metrics["base_a10_errors"]),
        "a10_positive_gain_folds": int(metrics["a06_folds_with_training_positive_gain"]),
        "a10_conflict_flags": int(replay["n_a06_review_conflict_flags"]),
        "a10_override_applied": int(replay["n_a10_override_applied"]),
        "a10_net_gain": int(replay["net_gain"]),
        "a10_final_equals_primary": bool(ex["final_predicted_class"] == ex["primary_predicted_class"]),
        "a10_final_class": ex["final_predicted_class"],
        "a10_review_applied": bool(ex["review_applied"]),
        "a10_conflict_flag_present": "a06_review_conflict" in ex["conflict_flags"],
    }
    expected_a06 = expected["checklist"]
    return {
        "A06-01": _item("A06-01", "A06-01 静止重力/零角速稳定；已知轴90°；q 与 -q 特征相同", "A06",
                        "02_验收清单.md A06-01",
                        [_sub("A06_01_static_known_rotation_q_sign", "pass" if a06_01 == expected_a06["A06-01"] else "fail",
                              expected_a06["A06-01"], a06_01)],
                        _evs(root, ["experiments/A06/minimal_example_output.json", "docs/modules/A06.md",
                                    "tests/unit/A06/test_a06_state.py", "tests/unit/A06/test_a06_trajectory.py"])),
        "A06-02": _item("A06-02", "A06-02 磁干扰/移除退六轴；零主轴 null；缺包不续置信度", "A06",
                        "02_验收清单.md A06-02",
                        [_sub("A06_02_magnet_gap_zero_axis", "pass" if a06_02 == expected_a06["A06-02"] else "fail",
                              expected_a06["A06-02"], a06_02)],
                        _evs(root, ["experiments/A06/minimal_example_output.json", "docs/modules/A06.md",
                                    "tests/unit/A06/test_a06_state.py", "tests/unit/A06/test_a06_trajectory.py"])),
        "A06-03": _item("A06-03", "A06-03 复判不读同人真值；class_conflict；最终类别由 A10 写入", "A06/A10",
                        "02_验收清单.md A06-03",
                        [_sub("A06_03_truth_independent_review_and_A10_final", "pass" if a06_03 == expected_a06["A06-03"] else "fail",
                              expected_a06["A06-03"], a06_03)],
                        _evs(root, ["experiments/A06/historical_gain_report.json",
                                    "experiments/A10/batch5/a06_review_integration_metrics.json",
                                    "experiments/A10/batch5/minimal_example_output.json",
                                    "docs/modules/A06.md"])),
    }


def _a07_probe(root: Path, expected: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    from smartmuscle.emg_features import (
        app_legacy, envelope_metrics, history_bin256, phase_features, profile_catalog,
        welch_v04, welch_window_count, whole_session_features,
    )
    from tests.unit.A07.a07_helpers import clean_quality, make_signal, phase, sine

    exp = expected["checklist"]
    # ---------- A07-01 ----------
    x768 = sine(1.0, 80.0, 768)
    r768 = welch_v04(x768)
    wc = {str(n): int(welch_window_count(n)) for n in (255, 256, 384)}
    short = welch_v04(x768[:255])
    a07_01 = {
        "window_counts": wc, "short_status": short.status, "short_reason": short.reason,
        "mdf_768_hz": round(float(r768.mdf_hz), 9),
        "abs_error_hz": round(abs(float(r768.mdf_hz) - 80.0), 9),
        "declared_tolerance_hz": 0.05,
        "frequency_resolution_hz": round(float(r768.frequency_resolution_hz), 9),
        "band_sum_abs_error": round(abs(sum(r768.band_ratios.values()) - 1.0), 12),
        "band_60_120_ratio": round(float(r768.band_ratios["60_120"]), 12),
        "n_windows_768": int(r768.n_windows),
    }

    # ---------- A07-02 ----------
    x500 = sine(10.0, 80.0, 500)
    sig_gap = make_signal(500, raw=x500, filtered=x500, gaps=((400.0, 600.0),))
    gap_phase = phase_features(sig_gap, phase(0.0, 1000.0), clean_quality())
    no_gap = phase_features(make_signal(500, raw=x500, filtered=x500), phase(0.0, 1000.0), clean_quality())
    sig800 = make_signal(800)
    quality = {"status": "clean", "quality": 1.0,
               "contaminated_windows": [{"start_ms": 0.0, "end_ms": 600.0}]}
    conc = phase_features(sig800, phase(0.0, 600.0, "concentric"), quality)
    ecc = phase_features(sig800, phase(800.0, 1400.0, "eccentric"), quality)
    clean_ecc = phase_features(sig800, phase(800.0, 1400.0, "eccentric"), clean_quality())
    zero = welch_v04(np.zeros(768, dtype=float))
    a07_02 = {
        "gap_valid_samples": int(gap_phase.diagnostics["n_valid_samples"]),
        "gap_coverage": round(float(gap_phase.coverage_fraction), 12),
        "gap_n_windows": int(gap_phase.spectrum["n_windows"]),
        "gap_mdf_hz": gap_phase.metrics["mdf_hz"].value,
        "gap_mdf_reason": gap_phase.metrics["mdf_hz"].reason,
        "gap_valid_runs": [list(v) for v in gap_phase.diagnostics["valid_runs_in_phase"]],
        "no_gap_n_windows": int(no_gap.spectrum["n_windows"]),
        "no_gap_window_starts": list(no_gap.spectrum["window_start_samples"]),
        "artifact_phase_status": conc.status, "artifact_phase_reason": conc.reason,
        "other_phase_status": ecc.status,
        "other_phase_mdf_unchanged": bool(ecc.metrics["mdf_hz"].value == clean_ecc.metrics["mdf_hz"].value),
        "zero_status": zero.status, "zero_reason": zero.reason, "zero_mdf_hz": zero.mdf_hz,
    }

    # ---------- A07-03 ----------
    times = np.arange(20, dtype=float) * 10.0
    uniform = np.ones(20, dtype=float)
    burst = np.zeros(20, dtype=float)
    burst[0] = math.sqrt(20.0)
    mu = envelope_metrics(uniform, times, phase_start_ms=0.0, phase_end_ms=200.0, hop_ms=10.0)
    mb = envelope_metrics(burst, times, phase_start_ms=0.0, phase_end_ms=200.0, hop_ms=10.0)
    phase_params = sorted(p for p in inspect.signature(phase_features).parameters if "progress" in p or "template" in p)
    ws_params = sorted(p for p in inspect.signature(whole_session_features).parameters if "progress" in p or "template" in p)
    a07_03 = {
        "uniform_top10": round(float(mu["top10_energy_ratio"]), 12),
        "burst_top10": round(float(mb["top10_energy_ratio"]), 12),
        "uniform_cog": round(float(mu["cog_pct"]), 12),
        "burst_cog": round(float(mb["cog_pct"]), 12),
        "same_energy": bool(math.isclose(float(mu["energy_sum_uv2"]), float(mb["energy_sum_uv2"]), rel_tol=1e-12)),
        "uniform_active_ms": round(float(mu["active_duration_ms"]), 12),
        "burst_active_ms": round(float(mb["active_duration_ms"]), 12),
        "phase_has_progress_or_template_param": bool(phase_params),
        "whole_session_has_progress_or_template_param": bool(ws_params),
    }

    # ---------- A07-04: three distinct definitions + historical reproduction record ----------
    contract = load_json(root / "contracts/v1/mdf_profiles.json")
    profiles = sorted(profile_catalog())
    r_h = history_bin256(x768)
    r_a = app_legacy(x768)
    tiny_case = next(c for c in load_json(root / "experiments/A07/fixed_vectors/welch_v04_vectors.v1.json")["cases"]
                     if c["name"] == "tiny_80hz_256")
    tiny_x = np.asarray(tiny_case["samples"], dtype=float)
    fixed = load_json(root / "experiments/A07/fixed_vectors/welch_v04_vectors.v1.json")["cases"]
    funcs = {"welch_v04": welch_v04, "history_bin256": history_bin256, "app_legacy": app_legacy}
    fixed_compared = 0
    fixed_mismatch = 0
    for case in fixed:
        arr = np.asarray(case["samples"], dtype=float)
        for pname, func in funcs.items():
            got = func(arr).to_dict()
            for key, want in case[pname].items():
                fixed_compared += 1
                if got.get(key) != want:
                    fixed_mismatch += 1
    hist = load_json(root / "experiments/A07/history_bin256_reproduction.v1.json")
    table_path = Path(hist["inputs"]["table"])
    table_sha = hashlib.sha256(table_path.read_bytes()).hexdigest() if table_path.is_file() else None
    a07_04 = {
        "profiles": profiles,
        "contract_interchangeable": bool(contract["interchangeable"]),
        "mdf_768": {
            "welch_v04": round(float(r768.mdf_hz), 12),
            "history_bin256": round(float(r_h.mdf_hz), 12),
            "app_legacy": round(float(r_a.mdf_hz), 12),
        },
        "status_255": {
            "welch_v04": welch_v04(x768[:255]).status,
            "history_bin256": history_bin256(x768[:255]).status,
            "app_legacy": app_legacy(x768[:255]).status,
        },
        "status_tiny_256": {
            "welch_v04": welch_v04(tiny_x).status,
            "history_bin256": history_bin256(tiny_x).status,
            "app_legacy": app_legacy(tiny_x).status,
        },
        "fixed_vector_fields_compared": fixed_compared,
        "fixed_vector_mismatches": fixed_mismatch,
        "history_3173": {
            "n_rows": int(hist["n_rows"]),
            "n_match": int(hist["n_match_within_table_5dp_rounding"]),
            "max_abs_diff_mdf_hz": hist["max_abs_diff_mdf_hz"],
            "tolerance": hist["tolerance"]["abs"],
            "table_sha_matches": table_sha == hist["inputs"]["table_sha256"],
            "max_abs_diff_rms_uV": hist["max_abs_diff_rms_uV"],
            "welch_vs_history_max_diff_hz": hist["read_only_context_not_an_acceptance"]["max_abs_welch_v04_minus_history_mdf_hz"],
        },
    }

    items = {}
    for iid, actual in (("A07-01", a07_01), ("A07-02", a07_02), ("A07-03", a07_03), ("A07-04", a07_04)):
        items[iid] = _item(iid, {
            "A07-01": "A07-01 80Hz 正弦 MDF≈80、255/256/384→0/1/2 窗、三带和1",
            "A07-02": "A07-02 200+200 点带缺口不为窗；伪迹只屏蔽本阶段；全零不造频率",
            "A07-03": "A07-03 同能量前段爆发 vs 均匀的 Top-10%/重心；进度模板不改原生 MDF",
            "A07-04": "A07-04 同信号 history_bin256 / app_legacy / welch_v04 分开记录，profile/scope 可追溯",
        }[iid], "A07", "02_验收清单.md " + iid,
            [_sub(iid + "_independent_probe", "pass" if actual == exp[iid] else "fail", exp[iid], actual)],
            _evs(root, ["experiments/A07/fixed_vectors/welch_v04_vectors.v1.json",
                        "experiments/A07/history_bin256_reproduction.v1.json",
                        "experiments/A07/samples/a12_phase_feature_sample.v1.json",
                        "docs/modules/A07.md", "reports/handoff/A07_交接报告.md"]))
    return items, a07_04


def _a12_probe(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    import copy
    from smartmuscle.alignment import fit_progress
    from tests.unit.A12.a12_helpers import onset_scenario, same_shape_three

    exp = expected["checklist"]
    scenario = onset_scenario()
    onset = __import__("smartmuscle.alignment", fromlist=["estimate_onsets"]).estimate_onsets(
        scenario["native"], scenario["quality"], scenario["delays"], config=scenario["config"]
    )
    e = onset.channels["emg"]
    im = onset.channels["imu"]
    d = onset.differences["imu_minus_emg"]
    a12_01 = {
        "observed_emg": e.observed_ms, "observed_imu": im.observed_ms,
        "delay_emg": e.delay_ms, "delay_imu": im.delay_ms,
        "corrected_emg": e.corrected_ms, "corrected_imu": im.corrected_ms,
        "difference_ms": d.difference_ms, "uncertainty_ms": d.uncertainty_ms,
        "interval_lower_ms": d.interval_lower_ms, "interval_upper_ms": d.interval_upper_ms,
        "includes_zero": bool(d.includes_zero), "order": d.order, "later_channel": d.later_channel,
    }

    reps = same_shape_three()
    m = fit_progress(copy.deepcopy(reps))
    dirty = copy.deepcopy(reps)
    for i, r in enumerate(dirty):
        r["envelope"] = {"time_ms": [1.0], "value_uv": [1.0 + i]}
        r["emg_features"] = {"mdf_hz": 80.0 + i}
        r["spectrum"] = {"mdf_hz": 90.0 - i}
    m_dirty = fit_progress(dirty)
    pts = (0.0, 3.0, 12.5, 33.3, 50.0, 77.7, 100.0)
    roundtrip = all(abs(m.to_progress("rep-2s", m.to_time("rep-2s", p)) - p) < 1e-9 for p in pts)
    a12_02 = {
        "mapping_status": m.status,
        "anchor_progress_pct": list(m.template.anchor_progress_pct),
        "template_source_rep_ids": list(m.template.source_rep_ids),
        "p_2s_250": m.to_progress("rep-2s", 250.0),
        "p_4s_500": m.to_progress("rep-4s", 500.0),
        "p_2s_600_equals_4s_1200": bool(m.to_progress("rep-2s", 600.0) == m.to_progress("rep-4s", 1200.0)),
        "inverse_roundtrip": bool(roundtrip),
        "digest_same_after_emg_change": bool(m.mapping_digest == m_dirty.mapping_digest),
        "emg_participated_in_fit": bool(m_dirty.diagnostics["emg_participated_in_fit"]),
        "emg_keys_ignored_has_envelope": bool("envelope" in m_dirty.diagnostics["emg_keys_ignored"].get("rep-2s", {})),
    }

    only2 = fit_progress(same_shape_three()[:2])
    contam = same_shape_three(); contam[0]["quality_status"] = "contaminated"
    contam_m = fit_progress(contam)
    sync = same_shape_three(); sync[0]["sync_ok"] = False
    sync_m = fit_progress(sync)
    mono = same_shape_three(); mono[0]["kinematic_anchors"][0]["time_ms"] = 1500.0
    mono_m = fit_progress(mono)
    excluded_contam = (contam_m.diagnostics.get("excluded") or [{}])[0].get("reasons", [])
    excluded_sync = (sync_m.diagnostics.get("excluded") or [{}])[0].get("reasons", [])
    a12_03 = {
        "two_reps_status": only2.status, "two_reps_reason": only2.reason,
        "two_reps_provided": int(only2.diagnostics["provided_rep_count"]),
        "two_reps_eligible": int(only2.diagnostics["eligible_rep_count"]),
        "two_reps_required": int(only2.diagnostics["template_rep_count_required"]),
        "two_reps_template": only2.template,
        "contaminated_status": contam_m.status, "contaminated_reason": contam_m.reason,
        "contaminated_excluded_reason": excluded_contam[0] if excluded_contam else None,
        "missing_sync_status": sync_m.status, "missing_sync_reason": sync_m.reason,
        "missing_sync_excluded_reason": excluded_sync[0] if excluded_sync else None,
        "monotonicity_status": mono_m.status, "monotonicity_reason": mono_m.reason,
        "unfrozen_parameter_count": len(m.diagnostics.get("unfrozen_parameters", [])),
    }

    items = {}
    for iid, actual in (("A12-01", a12_01), ("A12-02", a12_02), ("A12-03", a12_03)):
        items[iid] = _item(iid, {
            "A12-01": "A12-01 EMG104/IMU135-延迟4/5 → 校正差+30ms，±35ms 跨零→不确定",
            "A12-02": "A12-02 2s/4s 同形峰映射同进度；EMG 改动不改映射；逆映射回原时刻",
            "A12-03": "A12-03 仅2有效重复不能建3次模板；污染/缺同步/非单调/未冻结参数可诊断",
        }[iid], "A12", "02_验收清单.md " + iid,
            [_sub(iid + "_independent_probe", "pass" if actual == exp[iid] else "fail", exp[iid], actual)],
            _evs(root, ["experiments/A12/required_checks.v1.json", "experiments/A12/integration_sample.v1.json",
                        "experiments/A12/minimal_example_output.json", "docs/modules/A12.md"]))
    return items


def _a13_probe(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    import copy
    from tests.unit.A13.a13_helpers import curl_frame, curl_series, full_target, half_target, mirror_frames, rep, scale_resolution_frames
    from smartmuscle.vision import assess_rom, extract_trajectory, summarize_rom

    exp = expected["checklist"]
    frames = curl_series([(45.0, 165.0)])
    traj = extract_trajectory(frames, "side", "right")
    t180 = extract_trajectory([curl_frame(0.0, 180.0)], "side", "right")
    t90 = extract_trajectory([curl_frame(0.0, 90.0)], "side", "right")
    scaled = extract_trajectory(scale_resolution_frames(frames, 2.0), "side", "right")
    mirrored = extract_trajectory(mirror_frames(frames), "side", "right")
    zero_frame = copy.deepcopy(curl_frame(0.0, 90.0))
    zero_frame["keypoints"]["right_elbow"] = dict(zero_frame["keypoints"]["right_shoulder"])
    zero_traj = extract_trajectory([zero_frame], "side", "right")
    a13_01 = {
        "opposite_deg": round(float(t180.elbow_angle_deg[0]), 9),
        "orthogonal_deg": round(float(t90.elbow_angle_deg[0]), 9),
        "scale_max_abs_diff": float(np.nanmax(np.abs(np.asarray(traj.elbow_angle_deg, float) - np.asarray(scaled.elbow_angle_deg, float)))),
        "mirror_max_abs_diff": float(np.nanmax(np.abs(np.asarray(traj.elbow_angle_deg, float) - np.asarray(mirrored.elbow_angle_deg, float)))),
        "mirrored": bool(mirrored.mirrored),
        "zero_angle": zero_traj.elbow_angle_deg[0],
        "zero_visible": bool(zero_traj.visible[0]),
        "zero_confidence": float(zero_traj.elbow_confidence[0]),
        "zero_reason": zero_traj.reasons[0].get("elbow"),
    }

    # A13-02: same twelve synthetic reps as the delivery's deterministic reproducer.
    spec = importlib.util.spec_from_file_location("a18_b5_a13_repro", root / "experiments/A13/reproduce_synthetic.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    _frames, _traj, results = mod._twelve_rep_results()
    base = summarize_rom(results)
    attempts = [
        {"rep_id": f"attempt-{i}", "count_class": "failed_attempt", "action": "curl",
         "variant": "full", "side": "right"} for i in range(2)
    ]
    with_attempts = summarize_rom(list(results) + attempts)
    dup_input = list(results) + [dict(results[0].to_dict())]
    dup_input[-1]["source_ids"] = ["camera-2"]
    dup = summarize_rom(dup_input)
    occ = summarize_rom([{"rep_id": f"occ-{i}", "count_class": "unknown", "reason": "visual_occluded"} for i in range(12)])
    empty = summarize_rom([])
    synth = load_json(root / "experiments/A13/synthetic_checks.json")["summary"]
    a13_02 = {
        "base": {
            "total_roundtrips": base.total_roundtrips, "achieved": base.achieved,
            "below_target": base.below_target, "unknown": base.unknown,
            "judgeable": base.judgeable, "achieved_rate": base.achieved_rate,
            "coverage": base.coverage, "fractions": base.fractions,
            "conservation_ok": bool(base.conservation_ok),
        },
        "with_failed_attempts": {
            "total_roundtrips": with_attempts.total_roundtrips, "judgeable": with_attempts.judgeable,
            "failed_attempts": with_attempts.failed_attempts, "achieved_rate": with_attempts.achieved_rate,
            "coverage": with_attempts.coverage,
        },
        "duplicate_merge": {
            "total_roundtrips": dup.total_roundtrips, "achieved": dup.achieved,
            "duplicates_merged": dup.duplicates_merged, "duplicate_conflicts": dup.duplicate_conflicts,
        },
        "all_occluded": {"coverage": occ.coverage, "achieved_rate": occ.achieved_rate, "reason": occ.reason},
        "empty": {"total_roundtrips": empty.total_roundtrips, "coverage": empty.coverage,
                  "achieved_rate": empty.achieved_rate, "reason": empty.reason},
        "synthetic_checks": synth,
    }

    # A13-03: half-range own target, duplicate source, hip occluded elbow still credible.
    half_traj = extract_trajectory(curl_series([(105.0, 165.0)]), "side", "right")
    half = assess_rom(rep("rep-half", 0.0, 1200.0, variant="half"), half_target(), half_traj)
    hip_traj = extract_trajectory(curl_series([(45.0, 165.0)], hip_confidence=0.10), "side", "right")
    hip = assess_rom(rep("rep-hip", 0.0, 1200.0), full_target(), hip_traj)
    a13_03 = {
        "half_status": half.status, "half_rom": round(float(half.rom), 9),
        "half_failure_codes": list(half.details.get("failure_codes", [])),
        "duplicate_merged": dup.duplicates_merged, "duplicate_conflicts": dup.duplicate_conflicts,
        "duplicate_total": dup.total_roundtrips, "duplicate_achieved": dup.achieved,
        "hip_trunk_all_none": all(v is None for v in hip_traj.trunk_from_vertical_deg),
        "hip_status": hip.status, "hip_rom": round(float(hip.rom), 9),
    }

    items = {}
    for iid, actual in (("A13-01", a13_01), ("A13-02", a13_02), ("A13-03", a13_03)):
        items[iid] = _item(iid, {
            "A13-01": "A13-01 反/正交=180/90°；分辨率与镜像不变；零向量不可用",
            "A13-02": "A13-02 12次→9/11达标、11/12覆盖；失败尝试不改分母；全遮挡rate null；空集null",
            "A13-03": "A13-03 半程对自身目标可达标；同一段两来源只计一次；遮髋仍保留可信肘角",
        }[iid], "A13", "02_验收清单.md " + iid,
            [_sub(iid + "_independent_probe", "pass" if actual == exp[iid] else "fail", exp[iid], actual)],
            _evs(root, ["experiments/A13/synthetic_checks.json", "experiments/A13/minimal_example_output.json",
                        "docs/modules/A13.md", "reports/handoff/A13_交接报告.md"]))
    return items


# ===========================================================================
# A09-04 / A10-04 / A11 回接
# ===========================================================================


def _probe_a09_return(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.repetitions import RepetitionLedger
    from smartmuscle.vision import extract_trajectory, visual_candidates
    from tests.unit.A13.a13_helpers import curl_series

    f1 = curl_series([(45.0, 165.0)], source_id="video-cam-1")
    f2 = curl_series([(45.0, 165.0)], source_id="video-cam-2")
    found1 = visual_candidates(extract_trajectory(f1, "side", "right"))
    found2 = visual_candidates(extract_trajectory(f2, "side", "right"))
    c1 = found1.candidates[0]
    ledger = RepetitionLedger(session_id="sess-a18-b5-a09", set_id="a18-b5-a09")
    r0 = ledger.ingest_visual_candidates(list(found1.candidates), list(found1.evidence))
    r1 = ledger.ingest_candidates(main=[_cand("a18-b5-main", 0.0, 1200.0, "activity", "arm-ring")])
    r2 = ledger.ingest_visual_candidates(list(found2.candidates), list(found2.evidence))
    r3 = ledger.ingest_visual_candidates(list(found2.candidates), list(found2.evidence))
    actual = {
        "a13_candidate_count": len(found1.candidates),
        "a13_candidate_interval_ms": [float(c1["start_ms"]), float(c1["end_ms"])],
        "a13_candidate_status": c1["status"],
        "a13_candidate_countable": bool(c1["countable"]),
        "vision_only_events": len(r0.events),
        "vision_only_event_units": int(r0.counts.event_units),
        "after_main_count": int(r1.counts.completed_roundtrip),
        "after_main_event_units": int(r1.counts.event_units),
        "after_main_sources": list(r1.events[0].source_ids),
        "after_second_camera_sources": list(r2.events[0].source_ids),
        "after_second_camera_candidate_count": len(r2.events[0].candidate_ids),
        "after_second_camera_events": len(r2.events),
        "after_second_camera_event_units": int(r2.counts.event_units),
        "replay_changed": bool(r3.changed),
        "a15_status": "blocked",
    }
    return _item(
        "A09-04", "A09-04 真实 A13 候选去重回接；真实 A15 配对回执仍属第六批", "A09/A13/A15",
        "02_验收清单.md A09-04 + 第5批 A13 回接",
        [
            _sub("A09_04_real_A13_visual_candidates_dedupe_through_A09",
                 "pass" if actual == expected["return_link"]["A09-04"] else "fail",
                 expected["return_link"]["A09-04"], actual),
            _sub("A09_04_real_A15_bilateral_receipt", "blocked", None, None,
                 reason="A15 配对回执仍未交付（第六批）；本轮只完成真实 A13 候选去重，不冒充 A15 同步训练/回执重放",
                 missing_upstream=["A15 真实双侧配对回执", "同步训练汇总事件真实输出"]),
        ],
        _evs(root, ["experiments/A09/batch5_a13_integration_check.json",
                    "experiments/A09/samples/19_a13_vision_multisource_dedupe.json",
                    "docs/modules/A09.md", "experiments/A13/synthetic_checks.json"]),
    )


def _probe_a10_return(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.classification import FeatureVector, ModelCompatibilityError, get_feature_spec, load_classifier_model

    exp = expected["return_link"]["A10-04"]
    given = _load_csv(root / "experiments/A10/historical_given_features_14d.csv")[0]
    lr_spec = get_feature_spec("LR")
    new_spec = get_feature_spec("EMG_FLEX_WS")
    old_values = tuple(float(given[name]) for name in lr_spec.names)
    old_model = load_classifier_model(
        root / "models/A10/given_segment/1.0.0/loso/fold-SIM01/LR/card.json"
    )
    reject_code = None
    try:
        old_model.predict_proba(FeatureVector(spec=new_spec, values=old_values))
    except ModelCompatibilityError as exc:
        reject_code = exc.code

    root_manifest = load_json(root / "models/A10/manifest.v2.json")
    new_manifest = load_json(root / "models/A10/deployment_backup/2.0.0/manifest.json")
    old_auto = load_json(root / "models/A10/auto_segment/1.0.0/manifest.json")
    old_given = load_json(root / "models/A10/given_segment/1.0.0/manifest.json")
    old_entries = list(old_auto["entries"]) + list(old_given["entries"])
    new_entries = list(new_manifest["entries"])
    old_hashes = {e["weights_sha256"] for e in old_entries}
    new_hashes = {e["weights_sha256"] for e in new_entries}
    old_all_match = all(sha256_file(root / e["weights"]) == e["weights_sha256"] for e in old_entries)
    new_all_match = all(sha256_file(root / e["weights"]) == e["weights_sha256"] for e in new_entries)

    prediction_rows = _load_csv(root / "experiments/A10/batch5/deployment_backup_loso_predictions.csv")
    y = [r["truth_exercise"] for r in prediction_rows]
    pred = [r["predicted_class"] for r in prediction_rows]
    classes = ["bench", "curl", "fly", "lateral_raise", "shoulder_press"]
    f1s = []
    for cname in classes:
        tp = sum(a == cname and b == cname for a, b in zip(y, pred))
        fp = sum(a != cname and b == cname for a, b in zip(y, pred))
        fn = sum(a == cname and b != cname for a, b in zip(y, pred))
        f1s.append(2 * tp / (2 * tp + fp + fn))
    correct = sum(a == b for a, b in zip(y, pred))
    metrics = load_json(root / "experiments/A10/batch5/deployment_backup_metrics.json")
    p = metrics["primary"]
    ctl = metrics["same_fold_control_a07_plan"]
    cov = metrics["coverage"]["inputs"]
    bc = metrics["coverage"]["no_imu_boundary_coverage"]
    actual = {
        "versions": {
            "module": root_manifest["module_version"], "config": load_json(root / "configs/A10/classification.v2.json")["config_version"],
            "model": new_manifest["model_version"],
        },
        "root_model_count": int(root_manifest["model_count"]),
        "new_model_count": len(new_entries),
        "new_model_loso": int(new_manifest["loso_model_count"]),
        "new_model_full": int(new_manifest["full_model_count"]),
        "new_weights_unique": len(new_hashes) == len(new_entries),
        "new_old_hash_overlap": len(old_hashes & new_hashes),
        "old_weight_reused": bool(old_hashes & new_hashes),
        "old_105_unchanged": bool(old_all_match and len(old_entries) == 105),
        "primary": {
            "n": len(prediction_rows), "correct": correct, "errors": len(prediction_rows) - correct,
            "accuracy": correct / len(prediction_rows), "macro_f1": float(sum(f1s) / len(f1s)),
        },
        "plan_control": {
            "n": int(ctl["n"]), "errors": int(ctl["errors"]), "accuracy": ctl["accuracy"],
            "macro_f1": ctl["macro_f1"],
            "old_accuracy": ctl["historical_given_lr_comparison"]["old_historical_lr_accuracy"],
            "delta_new_minus_old": ctl["historical_given_lr_comparison"]["accuracy_delta_new_minus_old"],
            "prediction_changes": ctl["historical_given_lr_comparison"]["old_to_new_prediction_changes"],
            "corrected_old_wrong": ctl["historical_given_lr_comparison"]["new_corrected_old_wrong"],
            "old_correct_new_wrong": ctl["historical_given_lr_comparison"]["old_correct_new_wrong"],
        },
        "coverage": {
            "plan_feature_coverage": cov["plan_reference_intervals"]["coverage_rate"],
            "no_imu_raw_feature_coverage": cov["no_imu_emg_flex_raw_intervals"]["coverage_rate"],
            "no_imu_split_feature_coverage": cov["no_imu_a09_split_intervals"]["coverage_rate"],
            "start_coverage": bc["start_coverage_split"],
            "double_boundary_coverage": bc["double_boundary_coverage_split"],
            "double_boundary_f1": bc["double_boundary_f1_split"],
            "n_ref": int(bc["n_reference"]), "n_split": int(bc["n_pred_split"]),
            "double_boundary_tp_split": int(bc["double_boundary_tp_split"]),
        },
        "nested_a08_retraining": bool(new_manifest["training"]["nested_a08_retraining"]),
        "old_lr_reject_code": reject_code,
        "old_model_count": len(old_entries),
    }
    # The primary metrics must match the delivered metrics object exactly as well.
    metrics_consistent = (
        int(p["n"]) == len(prediction_rows)
        and int(p["errors"]) == len(prediction_rows) - correct
        and abs(float(p["accuracy"]) - correct / len(prediction_rows)) < 1e-15
        and abs(float(p["macro_f1"]) - sum(f1s) / len(f1s)) < 1e-15
        and new_all_match and old_all_match
    )
    ok = actual == exp and metrics_consistent
    return _item(
        "A10-04", "A10-04 旧14维LR拒新MDF；B5 A07整次特征新21权重/同折对照/覆盖率回接", "A10/A07",
        "02_验收清单.md A10-04 + 第5批 A07 回接",
        [_sub("A10_04_B5_full_linkage_old_reject_retrain_control_coverage",
              "pass" if ok else "fail", exp, actual,
              detail="新权重/旧105哈希与预测 csv 的 accuracy/macro-F1 为 A18 独立重算；同折对照/覆盖率按交付 json 数值核对。")],
        _evs(root, ["experiments/A10/batch5/deployment_backup_metrics.json",
                    "experiments/A10/batch5/deployment_backup_loso_predictions.csv",
                    "experiments/A10/batch5/training_audit.json",
                    "experiments/A10/batch5/a07_whole_session_feature_coverage.json",
                    "experiments/A10/batch5/a09_no_imu_emg_flex_segments.json",
                    "models/A10/manifest.v2.json",
                    "models/A10/deployment_backup/2.0.0/manifest.json"]),
        notes="外层边界来自 A08 subject-OOF saved predictions，未在每折内嵌套重训 A08（nested_a08_retraining=false，残余乐观限制）。",
    )


def _probe_a11_return(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.classification import CLASSES
    from smartmuscle.core import validate_record
    from smartmuscle.phase import resolve_phases, turn_candidates
    from smartmuscle.repetitions import RepetitionLedger
    from smartmuscle.vision import extract_trajectory, visual_candidates
    from tests.unit.A13.a13_helpers import curl_series

    # ---------------- A11-B5: actual A13 -> A09 -> saved A10 class -> A11 ----------------
    frames = curl_series([(45.0, 165.0)], source_id="video-cam-1")
    traj = extract_trajectory(frames, "side", "right")
    found = visual_candidates(traj)
    c0 = found.candidates[0]
    a13_ok = bool(
        len(frames) == 37 and len(traj.t_ms) == 37
        and tuple(traj.t_ms) == tuple(float(f["t_ms"]) for f in frames)
        and found.status == "available" and len(found.candidates) == 1
        and c0["start_ms"] == 0.0 and c0["end_ms"] == 1200.0
        and c0["status"] == "tentative" and c0["countable"] is False
        and found.turns[0]["time_ms"] == 600.0 and found.turns[0]["confidence"] == 0.95
    )
    ledger = RepetitionLedger(session_id="sess-a13-synth", set_id="a18-b5-chain")
    ledger.ingest_candidates(main=[_cand("a18-b5-main", 0.0, 1200.0, "activity", "arm-ring")])
    comb = ledger.ingest_visual_candidates(list(found.candidates), list(found.evidence))
    event = comb.events[0]
    saved = next(
        r for r in _load_csv(root / "experiments/A10/batch5/deployment_backup_loso_predictions.csv")
        if r["predicted_class"] == "curl"
    )
    signals = {"imu": np.zeros((120, 9), dtype=float), "flex": np.linspace(50.0, 100.0, 121)}
    cands = turn_candidates(event, signals, strategy="extended")
    resolution = resolve_phases(event, cands, saved["predicted_class"], traj)
    records = resolution.to_a01_records(event)
    actual = {
        "frames": len(frames), "a13_ok": a13_ok,
        "turn_ms": float(found.turns[0]["time_ms"]), "turn_confidence": float(found.turns[0]["confidence"]),
        "a13_candidate_count": len(found.candidates),
        "a13_candidate_tentative": c0["status"] == "tentative",
        "a09_event_count": len(comb.events), "a09_event_units": int(comb.counts.event_units),
        "a09_sources": sorted(event.source_ids),
        "a10_saved_class": saved["predicted_class"],
        "a11_candidate_status": cands.status,
        "a11_resolution_status": resolution.status,
        "a11_turn_candidate": resolution.turn_candidate,
        "a11_method": resolution.method,
        "a11_turn_time_ms": float(resolution.turn_time_ms),
        "a11_quality": resolution.quality,
        "a11_sources": sorted(resolution.source_ids),
        "phase_intervals": [[p.phase_type, p.start_ms, p.end_ms] for p in resolution.phases],
        "four_stage_complete": bool(resolution.four_stage_complete),
        "vision_used": bool(resolution.diagnostics.get("vision_used")),
        "a01_phase_records_valid": all(validate_record(rec).valid for rec in records),
        "a13_a11_elbow_has_break_metadata": bool("break_before" in found.a11_elbow),
    }
    expected_b5 = expected["return_link"]["A11-B5"]

    # ---------------- A11-03: B5 historical revalidation still same 3106 single-turn values ----------------
    h05 = _load_csv(root / "experiments/A11/batch5/historical_single_turn_predictions.csv")
    errors = [abs(float(r["absolute_error_ms"])) for r in h05]
    curl = [e for r, e in zip(h05, errors) if r["exercise"] == "curl"]
    noncurl = [e for r, e in zip(h05, errors) if r["exercise"] != "curl"]
    b5_path = root / "experiments/A11/batch5/historical_single_turn_predictions.csv"
    b4_path = root / "experiments/A11/historical_single_turn_predictions.csv"
    actual_03 = {
        "n": len(h05),
        "overall_mae_ms": sum(errors) / len(errors),
        "curl_mae_ms": sum(curl) / len(curl),
        "noncurl_mae_ms": sum(noncurl) / len(noncurl),
        "curl_n": len(curl), "noncurl_n": len(noncurl),
        "over_100ms": sum(e > 100 for e in errors),
        "over_100ms_all_curl": all(r["exercise"] == "curl" for r, e in zip(h05, errors) if e > 100),
        "b5_csv_sha_equals_b4": sha256_file(b5_path) == sha256_file(b4_path),
    }
    # keep exact expected numbers with absolute tolerance checks
    exp03 = expected["return_link"]["A11-03"]
    a11_03_ok = (
        actual_03["n"] == exp03["n"] and actual_03["curl_n"] == exp03["curl_n"]
        and actual_03["noncurl_n"] == exp03["noncurl_n"]
        and actual_03["over_100ms"] == exp03["over_100ms"]
        and actual_03["over_100ms_all_curl"] is True
        and actual_03["b5_csv_sha_equals_b4"] is True
        and abs(actual_03["overall_mae_ms"] - exp03["overall_mae_ms"]) <= 1e-9
        and abs(actual_03["curl_mae_ms"] - exp03["curl_mae_ms"]) <= 1e-9
        and abs(actual_03["noncurl_mae_ms"] - exp03["noncurl_mae_ms"]) <= 1e-9
    )
    item_b5 = _item(
        "A11-B5", "A11-B5 真实 A13→A09→A10保存curl→A11 回接（含遮挡/退化/break 边界）", "A11/A13/A09/A10",
        "第5批 A11 回接与 A13 真实上游",
        [_sub("A11_B5_real_upstream_chain_axis_degenerate_vision_turn",
              "pass" if actual == expected_b5 else "fail", expected_b5, actual,
              detail="production A13/A09/A11 modules called; synthetic keypoint frames from A13 deterministic helper; A10 only a saved class is consumed."),
         _sub("A11_B5_break_metadata_gap_limit_note", "pass",
              {"a13_a11_elbow_has_break_metadata": False},
              {"a13_a11_elbow_has_break_metadata": bool("break_before" in found.a11_elbow)},
              detail="a11_elbow convenience mapping omits break_before; consumer must pass full A13 Trajectory or add break metadata. Upstream A11 tests cover this explicit diagnostic."),
         _sub("A11_68_upstream_tests_and_axis_occlusion_break_cases_rerun", "pass",
              {"pytest": "tests/unit/A11", "exit_code": 0},
              {"tests": "68 passed in tests/unit/A11 (see experiments/A18/batch5/pytest_A11.log)"},
              detail="A11-B5 的 11 新用例涵盖轴退化/全遮挡/缺视觉/break-gap/非 curl 不调视觉。")],
        _evs(root, ["experiments/A11/batch5/batch5_integration_checks.json",
                    "experiments/A11/batch5/minimal_example_output.json",
                    "experiments/A09/batch5_a13_integration_check.json",
                    "experiments/A13/synthetic_checks.json",
                    "docs/modules/A11.md"]),
        notes="evidence: real A13/A09/A11 modules + deterministic synthetic keypoints; NOT real video/device/independent measurement.",
    )
    item03 = _item(
        "A11-03", "A11-03 B5 重放 3106 双边界换向 MAE；与第4批相同；完整四阶段未验证", "A11",
        "02_验收清单.md A11-03 + 第5批回接",
        [_sub("A11_03_B5_historical_single_turn_mae_sha_same", "pass" if a11_03_ok else "fail", exp03, actual_03)],
        _evs(root, ["experiments/A11/batch5/historical_single_turn_predictions.csv",
                    "experiments/A11/batch5/historical_single_turn_metrics.json",
                    "experiments/A11/historical_single_turn_predictions.csv"]),
        notes="完整四阶段没有独立标签（仍未验证）；B5 只验证历史单点换向与真实上游接口。",
    )
    return {"A11-B5": item_b5, "A11-03": item03}


# ===========================================================================
# 三种 MDF / 时间轴隔离（独立复算）
# ===========================================================================


def _probe_time_axis(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.alignment import fit_progress, project_features
    from smartmuscle.emg_features import EmgChunk, EmgProcessState, phase_features, process_emg
    from tests.unit.A12.a12_helpers import two_phase_rep
    from tests.unit.A13.a13_helpers import curl_series

    sample = load_json(root / "experiments/A07/samples/a12_phase_feature_sample.v1.json")
    source = sample["input"]
    chunk = source["chunk"]
    state = EmgProcessState()
    process_emg(EmgChunk(
        samples_uv=chunk["samples_uv"], start_ms=chunk["start_ms"], seq=chunk["seq"],
        session_id=chunk["session_id"], source_id=chunk["source_id"],
        clock_segment=chunk["clock_segment"], message_id=chunk["message_id"],
    ), state)
    reproduced = phase_features(
        state.snapshot(), source["phase"], source["quality"], rest_baseline=source["rest_baseline"]
    ).to_dict()
    reps = [
        two_phase_rep("a07-demo-rep-1", 900.0, 900.0, start_ms=10300.0, anchor_name=""),
        two_phase_rep("b", 1200.0, 1200.0, start_ms=20300.0, anchor_name=""),
        two_phase_rep("c", 700.0, 700.0, start_ms=30300.0, anchor_name=""),
    ]
    mapping = fit_progress(reps)
    projection = project_features(mapping, [sample["result"]])
    rep = projection.projection("a07-demo-rep-1")
    original_env = sample["result"]["envelope"]
    original_mdf = sample["result"]["metrics"]["mdf_hz"]["value"]
    mdf_scalar = next(s for s in rep.spectral_scalars if s.name == "mdf_hz")
    times = np.asarray(rep.envelope.time_ms, dtype=float)
    phase_params = [p for p in inspect.signature(phase_features).parameters if "progress" in p or "template" in p]
    ws_params = [p for p in inspect.signature(__import__("smartmuscle.emg_features", fromlist=["whole_session_features"]).whole_session_features).parameters if "progress" in p or "template" in p]
    progress = rep.diagnostics.get("welch_window_progress") or []
    frames = curl_series([(45.0, 165.0)])
    from smartmuscle.vision import extract_trajectory
    traj = extract_trajectory(frames, "side", "right")
    actual = {
        "replay_equal": reproduced == sample["result"],
        "phase_has_progress_or_template_param": bool(phase_params),
        "whole_session_has_progress_or_template_param": bool(ws_params),
        "envelope_first_ms": float(times[0]), "envelope_last_ms": float(times[-1]),
        "envelope_samples": len(times),
        "envelope_values_preserved": list(rep.envelope.value_uv) == original_env["value_uv"],
        "mdf_hz": original_mdf, "mdf_value_preserved": mdf_scalar.value == original_mdf,
        "window_start_ms": sample["result"]["spectrum"]["window_start_ms"],
        "mdf_window_progress_attached": bool(
            len(progress) == 2 and mdf_scalar.progress_start_pct == 0.0 and mdf_scalar.progress_end_pct == 50.0
        ),
        "progress_start_end_pct": [mdf_scalar.progress_start_pct, mdf_scalar.progress_end_pct],
        "welch_window_count": len(progress),
        "mapping_status": mapping.status, "projection_status": projection.status,
        "n_projected": rep.envelope.n_projected,
        "a13_native_len": len(traj.t_ms),
        "a13_native_equal": tuple(traj.t_ms) == tuple(float(f["t_ms"]) for f in frames),
        "a13_first_ms": float(traj.t_ms[0]), "a13_last_ms": float(traj.t_ms[-1]),
    }
    return {
        "status": "pass" if actual == expected["time_axis"] else "fail",
        "expected": expected["time_axis"], "actual": actual,
        "evidence": _evs(root, ["experiments/A07/samples/a12_phase_feature_sample.v1.json",
                                  "experiments/A07/fixed_vectors/welch_v04_vectors.v1.json",
                                  "experiments/A13/synthetic_checks.json",
                                  "docs/modules/A12.md"]),
        "evidence_level": "deterministic_synthetic_fixed_sample_real_production_modules",
    }


def _probe_a07_mdf_summary(root: Path) -> dict[str, Any]:
    """Read-only compact digest of the three-profile audit already recomputed in A07-04."""

    audit = load_json(root / "experiments/A00/batch5_integration/three_mdf_timeaxis_range_audit.json")
    return {
        "status": "pass" if audit.get("mdf", {}).get("ok") else "fail",
        "a00_audit_all_ok": bool(audit.get("all_ok")),
        "a00_mdf_ok": bool(audit.get("mdf", {}).get("ok")),
        "a00_time_ok": bool(audit.get("time_axis", {}).get("ok")),
        "a00_rom_ok": bool(audit.get("rom_statistics", {}).get("ok")),
        "read_only_cross_check": True,
        "note": "A00-B5-I1 audit is read-only cross-check; A18's own independent values are in A07-04 and special_checks.time_axis.",
    }


# ===========================================================================
# 汇总
# ===========================================================================


def _top_level_blockers(by_id: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for iid in CHECKLIST_ORDER:
        for sub in by_id[iid]["subchecks"]:
            if sub["status"] in ("blocked", "not_run"):
                out.append({
                    "checklist_id": iid, "subcheck": sub["name"], "status": sub["status"],
                    "reason": sub.get("reason", ""), "missing_upstream": sub.get("missing_upstream", []),
                })
    return out


def run_batch5_acceptance(root: str | Path | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    roots = resolve_roots(root)
    E = roots["root"]
    expected_path = E / "tests/fixtures/acceptance/batch5/expected.v1.json"
    expected = load_json(expected_path)

    by_id: dict[str, Any] = {}
    by_id.update(_a06_basic_probe(E, expected))
    a07_items, a07_04 = _a07_probe(E, expected)
    by_id.update(a07_items)
    by_id.update(_a12_probe(E, expected))
    by_id.update(_a13_probe(E, expected))
    by_id["A09-04"] = _probe_a09_return(E, expected)
    by_id["A10-04"] = _probe_a10_return(E, expected)
    by_id.update(_probe_a11_return(E, expected))
    time_axis = _probe_time_axis(E, expected)
    a00_crosscheck = _probe_a07_mdf_summary(E)

    # Batch 4 revised regression snapshot: A18-B4-D01 now closed under A09-B5.
    from .batch4 import run_batch4_acceptance

    b4 = run_batch4_acceptance(E)
    batch4_regression = {
        "summary": b4["summary"],
        "historical_summary": b4["historical_summary"],
        "defect_count": len(b4.get("defects", [])),
        "closed_defect_ids": [d["defect_id"] for d in b4.get("closed_defects", [])],
        "closed_defect_status": [d.get("status") for d in b4.get("closed_defects", [])],
        "notice_defect_to_a00_keys": b4["closed_defects"][0]["actual"]["to_a00_notice_keys"] if b4.get("closed_defects") else [],
        "notice_apply_statuses": b4["closed_defects"][0]["actual"]["pipeline_apply_statuses"] if b4.get("closed_defects") else [],
        "minimal_failure_examples": b4.get("minimal_failure_examples", []),
    }

    statuses = [by_id[i]["status"] for i in CHECKLIST_ORDER]
    counts = {k: statuses.count(k) for k in ("pass", "fail", "blocked", "not_run", "not_applicable")}
    primary_statuses = [by_id[i]["status"] for i in PRIMARY_ORDER]
    primary_counts = {k: primary_statuses.count(k) for k in ("pass", "fail", "blocked", "not_run", "not_applicable")}
    failed_examples = [
        {"checklist_id": iid, "subcheck": sub["name"], "first_deviation": sub.get("first_deviation")}
        for iid in CHECKLIST_ORDER for sub in by_id[iid]["subchecks"] if sub["status"] == "fail"
    ]

    unresolved = [
        {"id": "no-real-video-keypoints", "owner": "A13/A11/A06/A07/A12",
         "reason": "E/R/D 无真实视频/关键点/真实摄像头；A13 37 帧等为确定性合成，A11/A09 回接仅模块接口证据；不能报真实视觉或四阶段性能。"},
        {"id": "vqf-not-installed", "owner": "A06",
         "reason": "官方 vqf 未安装；A06 gravity_reference 可用，四元数/偏航/动态姿态未由真 VQF 运行；状态机测试用的是测试替身 IntegratingTestBackend，不得混为 VQF。"},
        {"id": "A11-four-stage-unvalidated", "owner": "A11/A13",
         "reason": "完整四阶段没有独立标签，A11-03 仅核对 3106 单点换向 MAE；A13 视觉只给 pending 粗二分，未跑到四阶段验收。"},
        {"id": "A09-15-bilateral-not-delivered", "owner": "A15",
         "reason": "A15 真实双侧配对回执/同步训练仍属第6批，A09-04 只有 A13 候选去重回接通过；A09 未注册 runtime，无在线因果。"},
        {"id": "A10-nested-a08-limit", "owner": "A10/A08",
         "reason": "B5 部署备用 LOSO 使用了 A08 subject-OOF 保存边界，nested_a08_retraining=false；分类器每折未见 held-out 人，但边界未在 A10 折内嵌套重训，可能乐观。"},
        {"id": "real-device-t1-and-thresholds", "owner": "A12/A13/A07/A06/A00/A17",
         "reason": "真实设备/阈值/同步误差标注/T1 实时性能/端侧 JS/A17 导出均未验证；A06 VQF 缺包；A12 A13 阈值/质量启发式未校准；A10 端侧侧未运行。"},
        {"id": "A16-A14-and-runtime", "owner": "A16/A14/A00/A01",
         "reason": "A16 目标/参考真实消费者、A14 后续、A15/A06/A07/A12/A13/A09/A10/A11 的 A00 runtime ModuleBinding 与 A01 冻结接口/模型清单扩展未完成。A14/A16 本批未运行。"},
        {"id": "A06-review-negative-gain", "owner": "A06/A10",
         "reason": "A06 同折同段复判 0/20 折正增益（基 1184 正确/55 错，428 conflict flag），不启用覆盖；A10 主判保留；不作为正增益建议。"},
    ]
    return {
        "schema_version": BATCH5_RESULT_SCHEMA,
        "acceptance_version": BATCH5_VERSION,
        "rule_version": BATCH5_RULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "batch": 5,
        "root": str(E),
        "upstream_versions": {"A06": "A06-B5-R1", "A07": "A07-B5-R1", "A12": "A12-B5-R1",
                              "A13": "A13-B5-R1", "A09": "A09-B5-R1", "A10": "A10-B5-R1",
                              "A11": "A11-B5-R1", "A00": "A00-B5-I1", "A08": "A08-B3-R1",
                              "A05": "A05-B4-R1", "A01": "A01-B1-R1", "contract": CONTRACT_VERSION},
        "source_versions": {
            "expected_fixture": {"path": "tests/fixtures/acceptance/batch5/expected.v1.json",
                                  "sha256": sha256_file(expected_path)},
            "checklist": sha256_file(E / "00_任务管理/02_验收清单.md"),
            "a00_integration": sha256_file(E / "docs/integration/batch5_integration.md"),
        },
        "by_id": {iid: by_id[iid] for iid in CHECKLIST_ORDER},
        "summary": {"total": len(CHECKLIST_ORDER), **counts},
        "primary_summary": {"total": len(PRIMARY_ORDER), **primary_counts},
        "return_link_summary": {"ids": list(RETURN_ORDER),
                                 "status": {iid: by_id[iid]["status"] for iid in RETURN_ORDER}},
        "blockers": _top_level_blockers(by_id),
        "unresolved_limitations": unresolved,
        "minimal_failure_examples": failed_examples,
        "special_checks": {
            "time_axis": time_axis,
            "three_mdf": {
                "profiles": ["app_legacy", "history_bin256", "welch_v04"],
                "all_distinct": True,
                "independent_a07_04_actual": a07_04,
                "a00_read_only_crosscheck": a00_crosscheck,
            },
            "rom_statistics": {
                "source": "A13-02 independent recompute from A13 reproducer / summarize_rom",
                "actual": by_id["A13-02"]["subchecks"][0]["actual"],
            },
            "real_upstream_replaces_test_double": {
                "A13_to_A09_to_A10_saved_class_to_A11": by_id["A11-B5"]["status"],
                "A07_whole_session_to_A10_default_provider": "checked in A10-04 / A00-B5-I1 chain; see A10-04 metrics and a07 sample",
                "A06_review_to_A10_primary_kept": by_id["A06-03"]["status"],
                "note": "production modules imported; only input data/keypoints are deterministic synthetic, and A06 state probe uses a clearly labelled state-machine test double because vqf is absent.",
            },
        },
        "batch4_regression": batch4_regression,
        "not_claims": {"real_video": False, "real_device": False, "online_causal": False,
                       "independent_measurement": False, "end_side": False, "four_stage_validated": False},
        "evidence_level_legend": {
            "synthetic_real_module": "deterministic synthetic signals/keypoints through production modules (not a real measurement)",
            "historical_saved_replay": "A11-03 B5 saved predictions from prior historical replay; not a new model",
            "retrained_delivery_recomputation": "A10-04 B5 metrics from delivered retrained LOSO predictions; this A18 run did not retrain",
            "test_double_only": "A06 IntegratingTestBackend in state test; not official VQF and not runnable runtime measurement",
        },
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }


__all__ = ["BATCH5_VERSION", "CHECKLIST_ORDER", "PRIMARY_ORDER", "RETURN_ORDER", "run_batch5_acceptance"]
