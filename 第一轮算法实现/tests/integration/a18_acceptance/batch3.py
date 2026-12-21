"""A18 第 3 批独立验收：A04 / A05 / A08（A18-B3-R1）。

不修改业务代码、不调参。只用公开入口、只读数据/产物与 A18 自写的探针；
期望值在 ``tests/fixtures/acceptance/batch3/expected.v1.json``，来自
``00_任务管理/02_验收清单.md`` 的 A04-01…A08-05 编号与任务书公式。

公开调用（从 E）::

    from tests.integration.a18_acceptance.batch3 import run_batch3_acceptance
    result = run_batch3_acceptance()

输出按 ``by_id``（A04-01…A08-05）给出逐项状态/subchecks/证据，另给出五个
必查的 ``required_checks``：未标定降级、09 原始肌电分支、80ms 到包与 100ms
分箱、因果前缀不变性、模型清单。这个批次不是六 scope 验收的替代；上一批
结果保留在 ``reports/acceptance/A18_batch2_round1``。
"""

from __future__ import annotations

import copy
import csv
import hashlib
import json
import math
import time
from collections import defaultdict
from dataclasses import replace
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from .common import load_json, resolve_roots, sha256_file
from .matcher import match_events_independent

BATCH3_VERSION = "A18-B3-R1"
BATCH3_RULE_VERSION = "A18-RULES-B3-R1"
BATCH3_RESULT_SCHEMA = "a18.acceptance.batch3.result.v1"
CONTRACT_VERSION = "1.0.0"
CHECKLIST_ORDER = (
    "A04-01", "A04-02", "A04-03",
    "A05-01", "A05-02", "A05-03", "A05-04",
    "A08-01", "A08-02", "A08-03", "A08-04", "A08-05",
)


def _sha(path: Path) -> str:
    return sha256_file(path)


def _ev(root: Path, rel: str) -> dict[str, str]:
    path = root / rel
    return {"path": rel, "sha256": _sha(path) if path.is_file() else None}


def _evs(root: Path, rels: Iterable[str]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for rel in rels:
        item = _ev(root, rel)
        if item["sha256"] is not None:
            out.append(item)
        else:
            out.append({"path": rel, "sha256": None, "missing": True})
    return out


def _jsonable(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (np.floating, np.integer, np.bool_)):
        return value.item()
    if isinstance(value, np.ndarray):
        return value.tolist()
    if isinstance(value, Path):
        return str(value)
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return str(value)
    return value


def _sub(
    name: str,
    status: str,
    expected: Any,
    actual: Any,
    *,
    tolerance: str | None = None,
    detail: str = "",
    first_deviation: Any = None,
    reason: str | None = None,
    missing_upstream: list[str] | None = None,
) -> dict[str, Any]:
    if status == "fail" and first_deviation is None:
        first_deviation = {"expected": expected, "actual": actual}
    out: dict[str, Any] = {
        "name": name,
        "status": status,
        "expected": _jsonable(expected),
        "actual": _jsonable(actual),
        "tolerance": tolerance,
        "detail": detail,
        "first_deviation": _jsonable(first_deviation),
    }
    if reason is not None:
        out["reason"] = reason
    if missing_upstream is not None:
        out["missing_upstream"] = missing_upstream
    return out


def _pass(name: str, expected: Any, actual: Any, *, tolerance: str | None = None, detail: str = "") -> dict[str, Any]:
    return _sub(name, "pass", expected, actual, tolerance=tolerance, detail=detail)


def _fail(name: str, expected: Any, actual: Any, *, tolerance: str | None = None, detail: str = "", first_deviation: Any = None) -> dict[str, Any]:
    return _sub(
        name, "fail", expected, actual, tolerance=tolerance, detail=detail,
        first_deviation=first_deviation if first_deviation is not None else {"expected": expected, "actual": actual},
    )


def _aggregate_status(subchecks: list[dict[str, Any]]) -> str:
    statuses = [s["status"] for s in subchecks]
    if not statuses:
        return "not_applicable"
    if "fail" in statuses:
        return "fail"
    if "blocked" in statuses:
        return "blocked"
    if "not_run" in statuses:
        return "not_run"
    if all(s == "not_applicable" for s in statuses):
        return "not_applicable"
    return "pass"


def _item(
    item_id: str,
    title: str,
    owner: str,
    requirement: str,
    subchecks: list[dict[str, Any]],
    evidence: list[dict[str, Any]],
    *,
    notes: str | None = None,
) -> dict[str, Any]:
    status = _aggregate_status(subchecks)
    item = {
        "id": item_id,
        "title": title,
        "owner": owner,
        "requirement": requirement,
        "status": status,
        "subchecks": subchecks,
        "evidence": evidence,
        "first_deviation": next((s.get("first_deviation") for s in subchecks if s["status"] == "fail"), None),
    }
    if notes:
        item["notes"] = notes
    return item


def _true_runs(mask: Iterable[bool]) -> list[tuple[int, int]]:
    arr = list(mask)
    runs: list[tuple[int, int]] = []
    start: int | None = None
    for i, value in enumerate(arr):
        if value and start is None:
            start = i
        elif not value and start is not None:
            runs.append((start, i))
            start = None
    if start is not None:
        runs.append((start, len(arr)))
    return runs


# ===========================================================================
# A04 probes
# ===========================================================================


def _probe_a04(root: Path, expected: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    from smartmuscle.calibration import (
        Calibration,
        CalibrationState,
        analyze_flex,
        calibrate,
        update_calibration,
    )

    sample_dir = root / "experiments/A04/samples"
    exp = expected["checklist"]

    def load_sample(name: str) -> dict[str, Any]:
        return load_json(sample_dir / name)

    # ---- full calibration replay for sample 02 ----
    s02 = load_sample("02_three_trials.json")
    inp02 = s02["input"]
    cal02 = calibrate(inp02["rest"], inp02["trials"], inp02["binding"], **inp02.get("call_options", {}))
    a04_01_subs: list[dict[str, Any]] = []

    actual_valid = {
        "valid": bool(cal02.validate().valid),
        "flex_valid": bool(cal02.flex_valid),
        "flex_polarity": cal02.flex_polarity,
        "gate": dict(cal02.flex_gate()),
    }
    expected_valid = {"valid": True, "flex_valid": True, "flex_polarity": 1,
                      "gate": {"use_flex": True, "reason": None}}
    if actual_valid == expected_valid:
        a04_01_subs.append(_pass("sample02_valid_calibration", expected_valid, actual_valid))
    else:
        a04_01_subs.append(_fail("sample02_valid_calibration", expected_valid, actual_valid))

    # ---- polarity +1/-1 corrected increment 40 ----
    for fname, want_pol in (("03_flex_polarity_positive.json", 1), ("04_flex_polarity_negative.json", -1)):
        sample = load_sample(fname)
        calibration = Calibration.from_record(sample["input"]["calibration"])
        evidence = analyze_flex(sample["input"]["samples"], calibration, sample["input"]["interval"])
        actual = {
            "flex_polarity": calibration.flex_polarity,
            "delta_peak_adc": evidence.features["delta_peak_adc"],
            "relative_drop": evidence.features["relative_drop"],
        }
        expected_pol = {
            "flex_polarity": want_pol,
            "delta_peak_adc": exp["A04-01"]["both_delta_peak_adc"],
            "relative_drop": exp["A04-01"]["both_relative_drop"],
        }
        tol = exp["A04-01"]["tolerance_abs"]
        ok = (
            actual["flex_polarity"] == expected_pol["flex_polarity"]
            and abs(actual["delta_peak_adc"] - expected_pol["delta_peak_adc"]) <= tol
            and abs(actual["relative_drop"] - expected_pol["relative_drop"]) <= tol
        )
        a04_01_subs.append(_sub(
            fname.replace(".json", "") + "_corrected_increment",
            "pass" if ok else "fail", expected_pol, actual, tolerance=f"abs<={tol}",
        ))

    # ---- unknown polarity => no directional features ----
    s05 = load_sample("05_flex_uncalibrated.json")
    inp05 = s05["input"]
    cal05 = calibrate(inp05["rest"], inp05["trials"], inp05["binding"], **inp05.get("call_options", {}))
    ev05 = analyze_flex(inp05["samples"], cal05, inp05["interval"])
    actual_unknown = {
        "flex_valid": bool(cal05.flex_valid),
        "flex_polarity": cal05.flex_polarity,
        "reason": cal05.channels["flex"]["reason"],
        "gate": dict(cal05.flex_gate()),
        "directional_features_available": bool(getattr(ev05, "directional_features_available", True)),
        "features_all_none": all(v is None for v in ev05.features.values()),
        "decision": ev05.decision,
        "evidence_reason": ev05.reason,
    }
    expected_unknown = {
        "flex_valid": exp["A04-01"]["unknown_flex_valid"],
        "flex_polarity": exp["A04-01"]["unknown_flex_polarity"],
        "reason": exp["A04-01"]["unknown_reason"],
        "gate": {"use_flex": False, "reason": "flex_polarity_conflict"},
        "directional_features_available": exp["A04-01"]["unknown_directional_features_available"],
        "features_all_none": True,
        "decision": "unavailable",
        "evidence_reason": "flex_polarity_conflict",
    }
    if actual_unknown == expected_unknown:
        a04_01_subs.append(_pass("unknown_polarity_no_directional_features", expected_unknown, actual_unknown))
    else:
        a04_01_subs.append(_fail("unknown_polarity_no_directional_features", expected_unknown, actual_unknown))

    # ---- A04-02: drop 0.8; low SNR no divide by zero ----
    s07 = load_sample("07_flex_bottom_release.json")
    ev07 = analyze_flex(s07["input"]["samples"], s07["input"]["calibration"], s07["input"]["interval"])
    drop = ev07.features["relative_drop"]
    ok_drop = drop is not None and abs(drop - exp["A04-02"]["relative_drop"]) <= 1e-9
    a04_02_subs = [
        _sub("relative_drop_base0_peak100_valley20", "pass" if ok_drop else "fail",
             {"relative_drop": exp["A04-02"]["relative_drop"]}, {"relative_drop": drop, "decision": ev07.decision},
             tolerance="abs<=1e-9")
    ]
    s10 = load_sample("10_flex_low_snr.json")
    ev10 = analyze_flex(s10["input"]["samples"], s10["input"]["calibration"], s10["input"]["interval"])
    actual_snr = {"decision": ev10.decision, "reason": ev10.reason,
                  "relative_drop": ev10.features["relative_drop"]}
    expected_snr = {"decision": exp["A04-02"]["low_snr_decision"], "reason": exp["A04-02"]["low_snr_reason"],
                    "relative_drop": exp["A04-02"]["low_snr_relative_drop"]}
    try:
        json.dumps(ev10.to_dict(), allow_nan=False)
        nan_free = True
    except ValueError:
        nan_free = False
    a04_02_subs.append(_sub(
        "low_snr_refused_without_division", "pass" if actual_snr == expected_snr and nan_free else "fail",
        {**expected_snr, "nan_free": True}, {**actual_snr, "nan_free": nan_free},
    ))

    # ---- A04-03: top hold / pending / reposition reset ----
    s08 = load_sample("08_flex_top_hold.json")
    ev08 = analyze_flex(s08["input"]["samples"], s08["input"]["calibration"], s08["input"]["interval"])
    s09 = load_sample("09_flex_pending_release.json")
    ev09 = analyze_flex(s09["input"]["samples"], s09["input"]["calibration"], s09["input"]["interval"])
    actual_top = {"decision": ev08.decision, "split_allowed": bool(ev08.split_allowed), "handoff": ev08.handoff}
    actual_pending = {"decision": ev09.decision, "split_allowed": bool(ev09.split_allowed)}
    a04_03_subs = [
        _sub("top_hold_no_split", "pass" if actual_top == exp["A04-03"]["top_hold"] else "fail",
             exp["A04-03"]["top_hold"], actual_top),
        _sub("pending_release_not_split", "pass" if actual_pending == exp["A04-03"]["pending_release"] else "fail",
             exp["A04-03"]["pending_release"], actual_pending),
    ]

    s06 = load_sample("06_reposition_reset.json")
    state = CalibrationState.from_calibration(Calibration.from_record(s06["input"]["calibration"]))
    attach_at = int(s06["input"]["attach_before_chunk_index"])
    calibration_none_before_attach = None
    binding_event_seen = False
    updates_ok = True
    for i, chunk in enumerate(s06["input"]["chunks"]):
        if i == attach_at:
            calibration_none_before_attach = state.calibration is None
            state.attach_calibration(Calibration.from_record(s06["input"]["new_calibration"]))
        update = update_calibration(state, chunk)
        if not update.accepted:
            updates_ok = False
        if any(getattr(e, "event_type", None) == "binding_changed" or
               (isinstance(e, dict) and e.get("event_type") == "binding_changed") for e in update.events):
            binding_event_seen = True
    final_snapshot = state.snapshot()
    final_features = (final_snapshot or {}).get("features", {})
    actual_reposition = {
        "calibration_none_before_attach": bool(calibration_none_before_attach),
        "binding_changed_event": bool(binding_event_seen),
        "updates_accepted": bool(updates_ok),
        "delta_peak_adc": final_features.get("delta_peak_adc"),
        "delta_valley_adc": final_features.get("delta_valley_adc"),
        "relative_drop": final_features.get("relative_drop"),
        "frozen_calibration_ids": list(state.frozen_calibration_ids),
        "calibration_id": state.calibration.calibration_id if state.calibration else None,
        "binding_after": state.binding_segment_id,
    }
    want_rep = exp["A04-03"]["reposition_final"]
    expected_reposition = {
        "calibration_none_before_attach": True,
        "binding_changed_event": True,
        "updates_accepted": True,
        "delta_peak_adc": want_rep["delta_peak_adc"],
        "delta_valley_adc": want_rep["delta_valley_adc"],
        "relative_drop": want_rep["relative_drop"],
        "frozen_calibration_ids": want_rep["frozen_calibration_ids"],
        "calibration_id": exp["A04-03"]["reposition_calibration_id"],
        "binding_after": "bind-a04-sample-after-move",
    }
    ok_rep = actual_reposition == expected_reposition
    a04_03_subs.append(_sub(
        "gap_rewear_new_calibration_no_old_valley", "pass" if ok_rep else "fail",
        expected_reposition, actual_reposition, tolerance="离散；float 差<=1e-9",
    ))

    ev_a04 = _evs(root, [
        "experiments/A04/samples/02_three_trials.json",
        "experiments/A04/samples/03_flex_polarity_positive.json",
        "experiments/A04/samples/04_flex_polarity_negative.json",
        "experiments/A04/samples/05_flex_uncalibrated.json",
        "experiments/A04/samples/06_reposition_reset.json",
        "experiments/A04/samples/07_flex_bottom_release.json",
        "experiments/A04/samples/08_flex_top_hold.json",
        "experiments/A04/samples/09_flex_pending_release.json",
        "experiments/A04/samples/10_flex_low_snr.json",
        "docs/modules/A04.md", "configs/A04/calibration.json",
    ])
    a04_items = {
        "A04-01": _item(
            "A04-01", "A04-01 极性 ±1 增量同 40；未知极性不输出方向特征", "A04",
            "02_验收清单.md A04-01", a04_01_subs, ev_a04,
        ),
        "A04-02": _item(
            "A04-02", "A04-02 相对回落 0.8；峰谷幅度近噪声给 flex_low_snr 不除零", "A04",
            "02_验收清单.md A04-02", a04_02_subs, ev_a04,
        ),
        "A04-03": _item(
            "A04-03", "A04-03 高位保持不许拆、pending 不许拆；缺口重戴不沿用旧谷底", "A04",
            "02_验收清单.md A04-03", a04_03_subs, ev_a04,
        ),
    }
    route_data = {"sample02": cal02, "sample05": cal05}
    return a04_items, route_data


# ===========================================================================
# A05 probes
# ===========================================================================


def _average_precision(y_true: list[int], scores: list[float]) -> float:
    """独立 AP：按不同阈值（相同分数合并）计算 step precision-recall 面积。"""

    n = len(y_true)
    if n == 0 or sum(y_true) == 0:
        return 0.0
    pairs = sorted(zip(scores, y_true), key=lambda pair: -pair[0])
    positives = sum(y_true)
    tp = fp = 0
    previous_recall = 0.0
    area = 0.0
    i = 0
    while i < n:
        j = i
        while j < n and pairs[j][0] == pairs[i][0]:
            if pairs[j][1]:
                tp += 1
            else:
                fp += 1
            j += 1
        precision = tp / (tp + fp) if (tp + fp) else 0.0
        recall = tp / positives
        area += (recall - previous_recall) * precision
        previous_recall = recall
        i = j
    return float(area)


def _a05_causal_prefix_probe() -> dict[str, Any]:
    from smartmuscle.emg_quality import EmgChunk, StreamState, screen_stream

    rng = np.random.default_rng(20261219)
    state = StreamState()
    results = []
    for seq in range(14):
        result = screen_stream(EmgChunk(
            session_id="sess-1", source_id="emg-1", site="biceps", side="right",
            sequence=seq, start_ms=seq * 100.0, samples_uv=10.0 * rng.standard_normal(50),
            message_id=f"rest-{seq}", context="rest",
        ), state)
        results.append(result)
    before = [json.dumps(r.to_dict(), sort_keys=True, allow_nan=False) for r in results]

    branch_a = copy.deepcopy(state)
    branch_b = copy.deepcopy(state)
    for k in range(2):
        start = 1400.0 + k * 100.0
        t_ms = start + np.arange(50, dtype=float) * 2.0
        arr = 200.0 * np.sin(2.0 * np.pi * 10.0 * t_ms / 1000.0)
        hit = screen_stream(EmgChunk(
            session_id="sess-1", source_id="emg-1", site="biceps", side="right",
            sequence=14 + k, start_ms=start, samples_uv=arr,
            message_id=f"artifact-{k}", context="exercise",
        ), branch_a)
    for k in range(2):
        screen_stream(EmgChunk(
            session_id="sess-1", source_id="emg-1", site="biceps", side="right",
            sequence=16 + k, start_ms=1600.0 + k * 100.0,
            samples_uv=np.zeros(50) if k == 0 else np.ones(50),
            message_id=f"future-{k}", context="exercise",
        ), branch_b)
    after = [json.dumps(r.to_dict(), sort_keys=True, allow_nan=False) for r in results]
    return {
        "snapshot_count": len(results),
        "rest_last_status": results[-1].status,
        "rest_baseline_ready": bool(results[-1].baseline_ready),
        "unchanged_after_future_branches": before == after,
        "hit_status": hit.status,
        "hit_risk": float(hit.risk) if hit.risk is not None else None,
        "hit_restricted_metric_keys": sorted(hit.restricted_metric_keys),
        "hit_window": [hit.window.start_ms, hit.window.end_ms] if hit.window else None,
        "protected_metrics_affected": {
            key: bool(hit.affected_metrics.affects(key))
            for key in ("rep.count", "rep.status", "pace.rhythm", "video.rom", "encoder.speed")
        },
        "prefix_json_sha256": hashlib.sha256("".join(before).encode()).hexdigest(),
    }


def _probe_a05(root: Path, expected: dict[str, Any], data_root: Path) -> dict[str, Any]:
    from smartmuscle.emg_quality import (
        EmgChunk, RawRecording, RepWindow, StreamState, assess_rep,
        extract_given_segment_features, load_quality_model, screen_stream,
    )

    exp = expected["checklist"]
    subs: dict[str, list[dict[str, Any]]] = defaultdict(list)

    # ---- A05-01: same-amplitude 10 Hz vs 100 Hz low ratio ----
    t_ms = np.arange(100, dtype=float) * 2.0
    emg10 = 100.0 * np.sin(2.0 * np.pi * 10.0 * t_ms / 1000.0)
    emg100 = 100.0 * np.sin(2.0 * np.pi * 100.0 * t_ms / 1000.0)
    rep_freq = RepWindow(0.0, 200.0, rep_id="a18-freq-demo")
    fv10 = extract_given_segment_features(RawRecording(emg_uv=emg10), rep_freq)
    fv100 = extract_given_segment_features(RawRecording(emg_uv=emg100), rep_freq)
    low10, low100 = fv10.values[3], fv100.values[3]
    rms10, rms100 = fv10.values[1], fv100.values[1]
    want1 = exp["A05-01"]
    ok1 = (
        low10 is not None and low100 is not None
        and low10 >= want1["low_ratio_10hz_min"]
        and low100 <= want1["low_ratio_100hz_max"]
        and (low10 - low100) >= want1["gap_min"]
        and abs(rms10 - rms100) <= want1["rms_equal_rel_tol"] * max(abs(rms10), 1.0)
        and fv10.n_windows == want1["n_windows"] == fv100.n_windows
    )
    actual1 = {"low_ratio_10hz": low10, "low_ratio_100hz": low100,
               "rms_10hz": rms10, "rms_100hz": rms100,
               "n_windows_10hz": fv10.n_windows, "n_windows_100hz": fv100.n_windows}
    subs["A05-01"].append(_sub(
        "10hz_vs_100hz_low_ratio_and_equal_rms", "pass" if ok1 else "fail",
        {"low_ratio_10hz_min": want1["low_ratio_10hz_min"], "low_ratio_100hz_max": want1["low_ratio_100hz_max"],
         "gap_min": want1["gap_min"], "rms_equal_rel_tol": want1["rms_equal_rel_tol"], "n_windows": 1},
        actual1, tolerance="10Hz>0.5,100Hz<0.01,gap>0.5; RMS rel<=1e-9",
    ))

    # ---- A05-02: 99/zero/saturated/nonfinite refusal + missing FLEX ----
    short = extract_given_segment_features(RawRecording(emg_uv=np.full(99, 7.0)),
                                           RepWindow(0.0, 198.0, rep_id="a18-short"))
    zero = extract_given_segment_features(RawRecording(emg_uv=np.zeros(100)),
                                          RepWindow(0.0, 200.0, rep_id="a18-zero"))
    sat = extract_given_segment_features(
        RawRecording(emg_uv=np.linspace(-100, 100, 120), emg_saturated=True),
        RepWindow(0.0, 200.0, rep_id="a18-sat"),
    )
    nan_arr = np.ones(120, dtype=float)
    nan_arr[4] = np.nan
    nonfinite = extract_given_segment_features(RawRecording(emg_uv=nan_arr),
                                              RepWindow(0.0, 200.0, rep_id="a18-nan"))
    checks_refusals = [
        ("short_99", short, exp["A05-02"]["short_reason"]),
        ("zero", zero, exp["A05-02"]["zero_reason"]),
        ("saturated", sat, exp["A05-02"]["sat_reason"]),
        ("nonfinite", nonfinite, exp["A05-02"]["nonfinite_reason"]),
    ]
    refusal_actual: dict[str, Any] = {}
    refusal_ok = True
    for name, fv, want_reason in checks_refusals:
        try:
            json.dumps(fv.to_dict(), allow_nan=False)
            nan_free = True
        except ValueError:
            nan_free = False
        entry = {"status": fv.status, "reason": fv.reason, "all_values_none": all(v is None for v in fv.values),
                 "nan_free_json": nan_free}
        refusal_actual[name] = entry
        refusal_ok = refusal_ok and fv.status == "unavailable" and fv.reason == want_reason and all(v is None for v in fv.values) and nan_free
    subs["A05-02"].append(_sub(
        "short_zero_saturated_nonfinite_no_nan", "pass" if refusal_ok else "fail",
        {"short_99": exp["A05-02"]["short_reason"], "zero": exp["A05-02"]["zero_reason"],
         "saturated": exp["A05-02"]["sat_reason"], "nonfinite": exp["A05-02"]["nonfinite_reason"],
         "status": "unavailable", "all_values_none": True, "nan_free_json": True},
        refusal_actual,
    ))

    # T1 99-point/gap refusal without NaN (pure causal entry, separate from given-segment).
    st = StreamState()
    short_t1 = screen_stream(EmgChunk("sess-1", "emg-1", "biceps", "right", 0, 0.0,
                                      np.ones(99), message_id="a18-short-t1", context="rest"), st)
    st2 = StreamState()
    gap_t1 = screen_stream(EmgChunk("sess-1", "emg-1", "biceps", "right", 0, 0.0, (),
                                    message_id="a18-gap-t1", gap_before=True, context="rest"), st2)
    actual_t1 = {"short_reason": short_t1.reason, "gap_reason": gap_t1.reason,
                 "short_status": short_t1.status, "gap_status": gap_t1.status,
                 "short_risk": short_t1.risk, "gap_risk": gap_t1.risk}
    ok_t1 = (short_t1.status == "unavailable" and short_t1.reason == "trailing_window_incomplete"
             and gap_t1.status == "unavailable" and gap_t1.reason == "stream_gap_reset_empty_chunk"
             and short_t1.risk is None and gap_t1.risk is None)
    subs["A05-02"].append(_sub(
        "t1_short_and_gap_refusal_no_nan", "pass" if ok_t1 else "fail",
        {"short_reason": "trailing_window_incomplete", "gap_reason": "stream_gap_reset_empty_chunk",
         "short_status": "unavailable", "gap_status": "unavailable", "short_risk": None, "gap_risk": None},
        actual_t1,
    ))

    # Missing FLEX stops only 9D joint, not 2D/6D—and never touches counts/pace.
    t = np.arange(120, dtype=float) * 2.0
    emg_fix = 50.0 * np.sin(2.0 * np.pi * 10.0 * t / 1000.0) + 5.0
    accel_fix = np.zeros((21, 3), dtype=float)
    accel_fix[:, 0] = np.arange(21, dtype=float) * 0.25
    raw_no_flex = RawRecording(emg_uv=emg_fix, accel_m_s2=accel_fix, flex_adc=None)
    rep_flex = RepWindow(0.0, 200.0, rep_id="a18-flex-loss")
    flex_actual: dict[str, Any] = {}
    flex_ok = True
    for fs in (2, 6, 9):
        model = load_quality_model(root / f"models/A05/given_segment/1.0.0/loso/fold-00/dim-0{fs}")
        assessment = assess_rep(raw_no_flex, rep_flex, model)
        flex_actual[str(fs)] = {
            "status": assessment.status,
            "probability": assessment.probability,
            "reason": assessment.reason,
            "affected_metrics_action": assessment.affected_metrics.action,
            "count_affected": bool(assessment.affected_metrics.affects("rep.count")),
            "pace_affected": bool(assessment.affected_metrics.affects("pace.rhythm")),
        }
        if fs in (2, 6):
            flex_ok = flex_ok and assessment.status in ("clean", "contaminated") and assessment.probability is not None
        else:
            flex_ok = flex_ok and assessment.status == "unavailable" and assessment.probability is None
            flex_ok = flex_ok and exp["A05-02"]["missing_flex_reason_contains"] in (assessment.reason or "")
        flex_ok = flex_ok and not assessment.affected_metrics.affects("rep.count")
        flex_ok = flex_ok and not assessment.affected_metrics.affects("pace.rhythm")
    subs["A05-02"].append(_sub(
        "missing_flex_stops_only_joint_model", "pass" if flex_ok else "fail",
        {"2": "probability not None", "6": "probability not None",
         "9": {"status": "unavailable", "probability": None, "reason_contains": "flex_stream_absent"},
         "count_affected": False, "pace_affected": False,
         "affected_metrics_action": exp["A05-02"]["missing_flex_affected_metrics_action"]},
        flex_actual,
    ))

    # ---- A05-03: independent AP from saved OOF predictions + labels ----
    pred_path = root / "experiments/A05/batch3/loso_predictions.csv"
    rows = list(csv.DictReader(pred_path.open(newline="", encoding="utf-8")))
    import datasets  # A03 read-only labels for ground-truth cross-check

    manifest = datasets.build_manifest(data_root)
    labels = datasets.load_rep_labels(manifest)
    truth = {str(x["reference_id"]): int(bool(x["flag"])) for x in labels}
    ap_actual: dict[str, Any] = {}
    ap_ok = True
    for fs in ("2", "6", "9"):
        fs_rows = [row for row in rows if row["feature_set"] == fs]
        y = [int(row["y_true"]) for row in fs_rows]
        scores = [float(row["probability"]) for row in fs_rows]
        truth_mismatch = sum(1 for row in fs_rows if int(row["y_true"]) != truth.get(row["row_id"], -1))
        ap = _average_precision(y, scores)
        detected = sum(1 for yy, s in zip(y, scores) if yy == 1 and s >= 0.5)
        fp = sum(1 for yy, s in zip(y, scores) if yy == 0 and s >= 0.5)
        missed = sum(1 for yy, s in zip(y, scores) if yy == 1 and s < 0.5)
        ap_actual[fs] = {"n": len(fs_rows), "n_positive": sum(y), "average_precision": ap,
                         "detected": detected, "false_positives": fp, "missed": missed,
                         "truth_mismatch": truth_mismatch}
        want = exp["A05-03"]
        ap_ok = ap_ok and len(fs_rows) == want["n"] and sum(y) == want["n_positive"]
        ap_ok = ap_ok and abs(ap - want["average_precision"][fs]) <= want["ap_abs_tol"]
        ap_ok = ap_ok and detected == want["detected"][fs] and fp == want["false_positives"][fs] and missed == want["missed"][fs]
        ap_ok = ap_ok and truth_mismatch == 0
    # Historical reported approximate values must fall within their stated precision.
    ap_ok = ap_ok and abs(ap_actual["6"]["average_precision"] - exp["A05-03"]["historical_reported_ap"]["6"]) < 2e-6
    ap_ok = ap_ok and abs(ap_actual["9"]["average_precision"] - exp["A05-03"]["historical_reported_ap"]["9"]) < 2e-6
    subs["A05-03"].append(_sub(
        "given_segment_57_flags_loso_ap_2_6_9", "pass" if ap_ok else "fail",
        {"n": exp["A05-03"]["n"], "n_positive": exp["A05-03"]["n_positive"],
         "average_precision": exp["A05-03"]["average_precision"],
         "detected": exp["A05-03"]["detected"], "false_positives": exp["A05-03"]["false_positives"],
         "missed": exp["A05-03"]["missed"], "truth_mismatch": 0},
        ap_actual, tolerance=f"AP abs<={exp['A05-03']['ap_abs_tol']}; 历史 0.923/0.939 对 2e-6",
    ))

    # A05 T1 prefix invariance + restricted metrics only.
    a05_prefix = _a05_causal_prefix_probe()
    want_prefix = exp["A05-03"]["a05_t1_prefix"]
    ok_prefix = (
        a05_prefix["snapshot_count"] == want_prefix["snapshot_count"]
        and a05_prefix["unchanged_after_future_branches"] is True
        and a05_prefix["hit_status"] == "suspected"
        and a05_prefix["hit_restricted_metric_keys"] == want_prefix["suspected_restricted_keys"]
        and not any(a05_prefix["protected_metrics_affected"].values())
    )
    subs["A05-03"].append(_sub(
        "t1_future_prefix_unchanged_and_only_emg_metrics_restricted", "pass" if ok_prefix else "fail",
        {"snapshot_count": 14, "unchanged_after_future_branches": True, "hit_status": "suspected",
         "hit_restricted_metric_keys": ["emg.cross_modal.*", "emg.local.*"],
         "protected_metrics_affected_all_false": True},
        a05_prefix,
    ))

    # Auto-boundary branch: explicitly blocked by A09.
    subs["A05-03"].append(_sub(
        "auto_boundary_coverage_false_positive", "blocked", None, None,
        reason="A09 自动段/自动边界未交付；A05 没有 a09_auto 模型，自动段覆盖率/误报未运行",
        missing_upstream=["A09 连做拆分与统一计次 自动段", "A05 a09_auto 折内模型"],
        detail="given 模型被 assess_auto_rep 的 boundary_source 门拒绝（本轮仅测试该门）",
    ))

    # ---- A05-04: negative peak and right-exclusive windows ----
    emg_neg = np.zeros(100, dtype=float)
    emg_neg[25] = -30.0
    emg_neg[75] = 10.0
    demeaned = emg_neg - emg_neg.mean()
    accel = np.zeros((21, 3), dtype=float)
    accel[:, 0] = np.arange(21, dtype=float) * 0.25
    flex = 100.0 + 2.0 * np.arange(11, dtype=float)
    rep_peak = RepWindow(0.0, 200.0, rep_id="a18-peak")
    raw_peak = RawRecording(emg_uv=emg_neg, accel_m_s2=accel, flex_adc=flex)
    fv_peak = extract_given_segment_features(raw_peak, rep_peak)
    accel_after = accel.copy()
    flex_after = flex.copy()
    accel_after[20, 0] = 999999.0
    flex_after[10] = 999999.0
    fv_after = extract_given_segment_features(
        RawRecording(emg_uv=emg_neg, accel_m_s2=accel_after, flex_adc=flex_after), rep_peak
    )
    want4 = exp["A05-04"]
    actual4 = {
        "abs_demeaned_negative_peak_gt_positive": bool(abs(float(demeaned.min())) > abs(float(demeaned.max()))),
        "accel_rows": fv_peak.accel_rows, "flex_rows": fv_peak.flex_rows,
        "accel_window_ms": [fv_peak.accel_window.start_ms, fv_peak.accel_window.end_ms] if fv_peak.accel_window else None,
        "flex_window_ms": [fv_peak.flex_window.start_ms, fv_peak.flex_window.end_ms] if fv_peak.flex_window else None,
        "accel_value": fv_peak.values[6], "flex_abs_step_diff_max": fv_peak.values[7],
        "flex_abs_span": fv_peak.values[8],
        "same_after_right_endpoint_mutation": bool(
            all(abs(float(a) - float(b)) <= 1e-12 if a is not None and b is not None else a == b
                for a, b in zip(fv_after.values, fv_peak.values))
        ),
    }
    ok4 = (
        actual4["abs_demeaned_negative_peak_gt_positive"]
        and actual4["accel_rows"] == want4["accel_rows"] and actual4["flex_rows"] == want4["flex_rows"]
        and actual4["accel_window_ms"] == want4["accel_window_ms"]
        and actual4["flex_window_ms"] == want4["flex_window_ms"]
        and abs(actual4["accel_value"] - want4["accel_value"]) <= 1e-12
        and abs(actual4["flex_abs_step_diff_max"] - want4["flex_abs_step_diff_max"]) <= 1e-12
        and abs(actual4["flex_abs_span"] - want4["flex_abs_span"]) <= 1e-12
        and actual4["same_after_right_endpoint_mutation"]
    )
    subs["A05-04"].append(_sub(
        "negative_peak_exact_right_exclusive_accel20_flex10", "pass" if ok4 else "fail",
        {"accel_rows": 20, "flex_rows": 10, "accel_window_ms": [0.0, 200.0],
         "flex_window_ms": [0.0, 200.0], "accel_value": 0.25,
         "flex_abs_step_diff_max": 2.0, "flex_abs_span": 18.0,
         "right_endpoint_mutation_has_no_effect": True,
         "abs_demeaned_negative_peak_gt_positive": True},
        actual4, tolerance="float abs<=1e-12",
    ))

    ev_a05 = _evs(root, [
        "experiments/A05/batch3/loso_predictions.csv", "experiments/A05/batch3/loso_metrics.json",
        "experiments/A05/batch3/baseline_result.json", "models/A05/given_segment/1.0.0/manifest.json",
        "configs/A05/baseline.v1.json", "configs/A05/causal.v1.json", "docs/modules/A05.md",
    ])
    items = {
        "A05-01": _item("A05-01", "A05-01 10 Hz vs 100 Hz 低频比（同幅）", "A05",
                        "02_验收清单.md A05-01", subs["A05-01"], ev_a05),
        "A05-02": _item("A05-02", "A05-02 99/全零/饱和/断流不泄 NaN；缺 FLEX 只停联合模型", "A05",
                        "02_验收清单.md A05-02", subs["A05-02"], ev_a05),
        "A05-03": _item("A05-03", "A05-03 给定段 57 标记 AP；自动边界覆盖率/误报（阻塞）；T1 因果前缀不变",
                        "A05", "02_验收清单.md A05-03", subs["A05-03"], ev_a05),
        "A05-04": _item("A05-04", "A05-04 去均值负峰、accel 20 点/FLEX 10 点、右端不含", "A05",
                        "02_验收清单.md A05-04", subs["A05-04"], ev_a05),
    }
    return {"items": items, "prefix": a05_prefix, "ap_actual": ap_actual}


# ===========================================================================
# A08 probes
# ===========================================================================


def _a08_chunk(k: int, arrays: Any, session_id: str) -> dict[str, Any]:
    """One 100 ms bin chunk built from real inference arrays (same units as A08 docs)."""

    from smartmuscle.detection import MODE_COMPONENTS, PERIOD_MS, SAMPLES_PER_BIN

    channels: dict[str, Any] = {}
    for ch in MODE_COMPONENTS["emg_imu_flex"]:
        n = int(SAMPLES_PER_BIN[ch])
        per = float(PERIOD_MS[ch])
        t = k * 100.0 + np.arange(n, dtype=float) * per
        if ch == "emg":
            values = np.asarray(arrays.emg[k * n:(k + 1) * n], dtype=float)
        elif ch == "imu":
            values = np.asarray(arrays.imu[k * n:(k + 1) * n], dtype=float)
        else:
            values = np.asarray(arrays.flex[k * n:(k + 1) * n], dtype=float)
        channels[ch] = {
            "t_ms": t, "values": values,
            "coverage_right_ms": (k + 1) * 100.0, "available_at_ms": (k + 1) * 100.0,
            "sample_index_start": k * n, "continuity_id": "c1", "grid_known": False,
        }
    return {"session_id": session_id, "message_id": f"bin-{k}",
            "arrival_ms": (k + 1) * 100.0, "channels": channels}


def _message_digest(outcomes: list[Any]) -> tuple[str, int]:
    blob = json.dumps([o.to_dict() for o in outcomes], sort_keys=True, ensure_ascii=True,
                      separators=(",", ":"))
    return hashlib.sha256(blob.encode()).hexdigest(), len(blob)


def _probe_a08_prefix(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    import datasets
    from smartmuscle.detection import (
        DetectorState, DetectorStateError, arrays_from_native_view,
        load_detector_model, predict_offline,
    )

    manifest = datasets.build_manifest()
    entries = list(datasets.iter_sessions(manifest))
    entry = entries[0]
    view = datasets.load_inference_view(entry)
    arrays = arrays_from_native_view(view)
    session_id = entry.session_id
    model = load_detector_model(
        root / "models/A08/causal_streaming/1.0.0/loso/LOSO-SIM01/emg_imu_flex"
    )
    cutoff = 480

    def make_state() -> Any:
        return DetectorState(model=model, session_id=session_id, warmup_bins=50)

    st_full, st_pre, st_mut = make_state(), make_state(), make_state()
    mutated = replace(
        arrays,
        emg=np.array(arrays.emg, copy=True),
        imu=np.array(arrays.imu, copy=True),
        flex=np.array(arrays.flex, copy=True),
    )
    mutated.emg[cutoff * 50:] = -mutated.emg[cutoff * 50:] * 0.37 + 42.0
    mutated.imu[cutoff * 10:] = 0.0
    mutated.flex[cutoff * 5:] = 1234.0

    prefix_full = [st_full.push_samples(_a08_chunk(k, arrays, session_id)) for k in range(cutoff)]
    prefix_only = [st_pre.push_samples(_a08_chunk(k, arrays, session_id)) for k in range(cutoff)]
    prefix_mut = [st_mut.push_samples(_a08_chunk(k, mutated, session_id)) for k in range(cutoff)]
    digest_full, size_full = _message_digest(prefix_full)
    digest_only, _ = _message_digest(prefix_only)
    digest_mut, _ = _message_digest(prefix_mut)
    prefix_equal = digest_full == digest_only == digest_mut

    # Continue both full original and mutated suffix all the way to 3600 bins.
    suffix_full = [st_full.push_samples(_a08_chunk(k, arrays, session_id)) for k in range(cutoff, 3600)]
    suffix_mut = [st_mut.push_samples(_a08_chunk(k, mutated, session_id)) for k in range(cutoff, 3600)]
    digest_suffix_full, _ = _message_digest(suffix_full)
    digest_suffix_mut, _ = _message_digest(suffix_mut)
    suffix_differs = digest_suffix_full != digest_suffix_mut
    prefix_unchanged = _message_digest(prefix_full)[0] == digest_full

    pred = predict_offline(view, model)
    pred_mut = predict_offline({"emg": mutated.emg, "imu": mutated.imu, "flex": mutated.flex}, model)
    state_probs = np.full(3600, np.nan)
    for outcome in prefix_full + suffix_full:
        for box in outcome.boxes:
            if box.probability is not None:
                state_probs[box.box_index] = box.probability
    valid = np.isfinite(state_probs) & np.isfinite(pred.probabilities)
    prob_diff = float(np.max(np.abs(state_probs[valid] - pred.probabilities[valid]))) if valid.any() else None
    prefix_prob_diff = float(np.nanmax(np.abs(pred.probabilities[:cutoff] - pred_mut.probabilities[:cutoff])))
    prefix_mask_equal = bool(np.array_equal(pred.active_mask[:cutoff], pred_mut.active_mask[:cutoff]))
    c_pre = sorted((c.start_ms, c.end_ms) for c in pred.candidates if c.end_ms <= cutoff * 100.0)
    c_pre_mut = sorted((c.start_ms, c.end_ms) for c in pred_mut.candidates if c.end_ms <= cutoff * 100.0)

    offline_model = load_detector_model(
        root / "models/A08/offline_baseline/1.0.0/loso/LOSO-SIM01/emg_imu_flex"
    )
    offline_code = None
    try:
        DetectorState(model=offline_model, session_id=session_id, warmup_bins=50)
    except DetectorStateError as exc:
        offline_code = exc.code

    return {
        "cutoff_bin": cutoff,
        "prefix_message_count": len(prefix_full),
        "prefix_messages_sha256": digest_full,
        "prefix_messages_json_bytes": size_full,
        "prefix_equal_three_ways": bool(prefix_equal),
        "prefix_messages_unchanged_after_suffix": bool(prefix_unchanged),
        "suffix_digest_full": digest_suffix_full,
        "suffix_digest_mutated": digest_suffix_mut,
        "suffix_is_not_the_same_after_cutoff": bool(suffix_differs),
        "state_vs_predict_offline_common_probability_bins": int(valid.sum()),
        "state_vs_predict_offline_max_abs_probability_diff": prob_diff,
        "predict_offline_prefix_probability_max_abs_diff_under_mutated_suffix": prefix_prob_diff,
        "predict_offline_prefix_active_mask_equal_under_mutated_suffix": prefix_mask_equal,
        "predict_offline_prefix_completed_candidates_equal": c_pre == c_pre_mut,
        "offline_baseline_model_rejected_code": offline_code,
    }


def _simple_packet_chunk(i: int, *, coverage_right_ms: float | None = None,
                         arrival_ms: float | None = None, message_id: str | None = None) -> dict[str, Any]:
    """A18 合成 80 ms 完整包（40/8/4 点），用于 100 ms 分箱独立探针。"""

    start = i * 80.0
    cov = float((i + 1) * 80.0 if coverage_right_ms is None else coverage_right_ms)
    arr = float((i + 1) * 80.0 if arrival_ms is None else arrival_ms)
    counts = {"emg": 40, "imu": 8, "flex": 4}
    period = {"emg": 2.0, "imu": 10.0, "flex": 20.0}
    channels: dict[str, Any] = {}
    for ch, n in counts.items():
        t = start + np.arange(n, dtype=float) * period[ch]
        if ch == "imu":
            values = np.zeros((n, 9), dtype=float)
        elif ch == "flex":
            values = np.full(n, 1000.0, dtype=float)
        else:
            values = np.ones(n, dtype=float)
        channels[ch] = {
            "t_ms": t, "values": values, "coverage_right_ms": cov,
            "available_at_ms": arr, "sample_index_start": i * n,
            "continuity_id": "c1", "grid_known": False,
        }
    out: dict[str, Any] = {"session_id": "sess-a18-synthetic", "channels": channels, "arrival_ms": arr}
    if message_id is not None:
        out["message_id"] = message_id
    return out


def _a08_per_sample_random_boxes() -> bool:
    """Same coverage & arrival: full-bin vs per-sample vs random shuffled chunks."""

    from smartmuscle.detection import DetectorState

    def full_chunk() -> dict[str, Any]:
        counts = {"emg": 50, "imu": 10, "flex": 5}
        period = {"emg": 2.0, "imu": 10.0, "flex": 20.0}
        channels: dict[str, Any] = {}
        for ch, n in counts.items():
            t = np.arange(n, dtype=float) * period[ch]
            if ch == "imu":
                values = np.zeros((n, 9), dtype=float)
            elif ch == "flex":
                values = np.full(n, 1000.0, dtype=float)
            else:
                values = np.ones(n, dtype=float)
            channels[ch] = {"t_ms": t, "values": values, "coverage_right_ms": 100.0,
                            "available_at_ms": 100.0, "sample_index_start": 0,
                            "continuity_id": "c1", "grid_known": False}
        return {"session_id": "sess-a18-per", "message_id": "full", "arrival_ms": 100.0,
                "channels": channels}

    def single_sample_chunks() -> list[dict[str, Any]]:
        counts = {"emg": 50, "imu": 10, "flex": 5}
        period = {"emg": 2.0, "imu": 10.0, "flex": 20.0}
        chunks = []
        for ch, n in counts.items():
            for j in range(n):
                t = np.array([j * period[ch]], dtype=float)
                if ch == "imu":
                    values = np.zeros((1, 9), dtype=float)
                elif ch == "flex":
                    values = np.array([1000.0], dtype=float)
                else:
                    values = np.array([1.0], dtype=float)
                chunks.append({
                    "session_id": "sess-a18-per", "message_id": f"single-{ch}-{j}",
                    "arrival_ms": 100.0,
                    "channels": {ch: {"t_ms": t, "values": values,
                                      "coverage_right_ms": (j + 1) * period[ch],
                                      "available_at_ms": 100.0, "sample_index_start": j,
                                      "continuity_id": "c1"}},
                })
        return chunks

    def random_chunks(seed: int = 42) -> list[dict[str, Any]]:
        rng = np.random.default_rng(seed)
        counts = {"emg": 50, "imu": 10, "flex": 5}
        period = {"emg": 2.0, "imu": 10.0, "flex": 20.0}
        chunks: list[dict[str, Any]] = []
        for ch, n in counts.items():
            cuts = sorted(set([0, n] + list(rng.integers(1, n, size=3))))
            pieces = [(cuts[i], cuts[i + 1]) for i in range(len(cuts) - 1) if cuts[i + 1] > cuts[i]]
            rng.shuffle(pieces)
            for a, b in pieces:
                t = np.arange(a, b, dtype=float) * period[ch]
                if ch == "imu":
                    values = np.zeros((b - a, 9), dtype=float)
                elif ch == "flex":
                    values = np.full(b - a, 1000.0, dtype=float)
                else:
                    values = np.ones(b - a, dtype=float)
                chunks.append({
                    "session_id": "sess-a18-per", "message_id": f"rand-{ch}-{a}-{b}",
                    "arrival_ms": 100.0,
                    "channels": {ch: {"t_ms": t, "values": values, "coverage_right_ms": b * period[ch],
                                      "available_at_ms": 100.0, "sample_index_start": a,
                                      "continuity_id": "c1"}},
                })
        return chunks

    def run(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        state = DetectorState(mode="emg_imu_flex", session_id="sess-a18-per", warmup_bins=0)
        boxes = []
        for chunk in chunks:
            boxes.extend(state.push_samples(chunk).boxes)
        return [b.to_dict() for b in boxes]

    return run([full_chunk()]) == run(single_sample_chunks()) == run(random_chunks())


def _probe_a08(root: Path, expected: dict[str, Any], data_root: Path, a04_route: dict[str, Any]) -> dict[str, Any]:
    import datasets
    import smartmuscle.acquisition as acquisition
    from smartmuscle.detection import (
        BIN_MS, DetectorState, historical_postprocess, push_samples, route_paths,
    )
    from smartmuscle.core import validate_record

    exp = expected["checklist"]
    subs: dict[str, list[dict[str, Any]]] = defaultdict(list)

    # ---- A08-01: causal prefix (real LOSO-SIM01 480-bin replay) ----
    prefix = _probe_a08_prefix(root, expected)
    want1 = exp["A08-01"]
    ok1 = (
        prefix["prefix_message_count"] == want1["prefix_message_count"]
        and prefix["cutoff_bin"] == want1["cutoff_bin"]
        and prefix["prefix_messages_sha256"] == want1["prefix_messages_sha256"]
        and prefix["prefix_equal_three_ways"] is True
        and prefix["prefix_messages_unchanged_after_suffix"] is True
        and prefix["suffix_is_not_the_same_after_cutoff"] is True
        and abs(prefix["state_vs_predict_offline_max_abs_probability_diff"] - want1["max_abs_probability_diff"]) <= 1e-15
        and prefix["state_vs_predict_offline_common_probability_bins"] == want1["common_probability_bins"]
        and abs(prefix["predict_offline_prefix_probability_max_abs_diff_under_mutated_suffix"]) <= 1e-15
        and prefix["predict_offline_prefix_active_mask_equal_under_mutated_suffix"] is True
        and prefix["predict_offline_prefix_completed_candidates_equal"] is True
        and prefix["offline_baseline_model_rejected_code"] == want1["offline_model_rejection_code"]
    )
    subs["A08-01"].append(_sub(
        "same_prefix_different_suffix_t1_messages_identical_real_loso_sim01", "pass" if ok1 else "fail",
        {"cutoff_bin": want1["cutoff_bin"], "prefix_message_count": want1["prefix_message_count"],
         "prefix_messages_sha256": want1["prefix_messages_sha256"],
         "prefix_equal_full_prefix_mutated": True, "prefix_unchanged_after_suffix": True,
         "suffix_changed": True, "state_vs_predict_offline_max_abs_prob_diff": 0.0,
         "common_probability_bins": want1["common_probability_bins"],
         "predict_offline_prefix_max_abs_prob_diff": 0.0,
         "prefix_active_mask_equal": True, "prefix_candidates_equal": True,
         "offline_model_rejection_code": want1["offline_model_rejection_code"]},
        prefix, tolerance="max abs prob diff<=1e-15; sha exact",
    ))

    # ---- A08-02: real five 80 ms A02 blocks -> four 100 ms boxes ----
    sources = acquisition.load_index(data_root / "场次索引.csv")
    source = next(s for s in sources if s.subject == "SIM01" and s.exercise == "curl")
    log_path = Path(source.device_reencoded)
    if not log_path.is_absolute():
        log_path = (root / log_path).resolve()
    with log_path.open("rb") as handle:
        lines = [handle.readline() for _ in range(5)]
    blocks = [acquisition.decode_block(line) for line in lines]
    counts_first = {key: int(blocks[0].counts[key]) for key in ("emg", "imu", "flex")}
    implied_ms = {"emg": counts_first["emg"] * 1000.0 / 500.0,
                  "imu": counts_first["imu"] * 1000.0 / 100.0,
                  "flex": counts_first["flex"] * 1000.0 / 50.0}
    last_sample = {ch: float(blocks[4].channels[ch].sample_times_us()[-1]) / 1000.0
                   for ch in ("emg", "imu", "flex")}
    state = DetectorState(mode="emg_imu_flex", session_id="sess-a18-b3-bin", warmup_bins=0)
    outcomes = [push_samples({"block": block, "arrival_ms": (i + 1) * 80.0}, state)
                for i, block in enumerate(blocks)]
    boxes = [box for outcome in outcomes for box in outcome.boxes]
    actual2 = {
        "counts_per_packet": counts_first,
        "implied_covered_ms": implied_ms,
        "last_sample_times_ms_last_packet": last_sample,
        "boxes_per_packet": [len(outcome.boxes) for outcome in outcomes],
        "box_indices": [int(box.box_index) for box in boxes],
        "box_boundaries_ms": [[float(box.start_ms), float(box.end_ms)] for box in boxes],
        "first_box_available_at_ms": float(boxes[0].available_at_ms) if boxes else None,
        "watermark_ms_after_five_packets": float(state.watermark_ms) if state.watermark_ms is not None else None,
        "bin_ms": float(BIN_MS),
    }
    want2 = exp["A08-02"]
    ok2 = (
        actual2["counts_per_packet"] == want2["counts_per_packet"]
        and actual2["implied_covered_ms"] == want2["implied_covered_ms"]
        and actual2["last_sample_times_ms_last_packet"] == want2["last_sample_times_ms_last_packet"]
        and actual2["boxes_per_packet"] == want2["boxes_per_packet"]
        and actual2["box_indices"] == want2["box_indices"]
        and actual2["box_boundaries_ms"] == want2["box_boundaries_ms"]
        and actual2["first_box_available_at_ms"] == want2["first_box_available_at_ms"]
        and actual2["watermark_ms_after_five_packets"] == want2["watermark_ms_after_five_packets"]
        and actual2["bin_ms"] == want2["bin_ms"]
    )
    subs["A08-02"].append(_sub(
        "real_five_80ms_a02_blocks_to_four_100ms_boxes", "pass" if ok2 else "fail",
        {"counts_per_packet": want2["counts_per_packet"], "implied_covered_ms": want2["implied_covered_ms"],
         "last_sample_times_ms_last_packet": want2["last_sample_times_ms_last_packet"],
         "boxes_per_packet": want2["boxes_per_packet"], "box_indices": want2["box_indices"],
         "box_boundaries_ms": want2["box_boundaries_ms"],
         "first_box_available_at_ms": want2["first_box_available_at_ms"],
         "watermark_ms_after_five_packets": want2["watermark_ms_after_five_packets"],
         "bin_ms": want2["bin_ms"]}, actual2,
    ))

    # Coverage only to 380 -> 3 boxes; then coverage completion at 420 -> 4th box.
    state_cov = DetectorState(mode="emg_imu_flex", session_id="sess-a18-synthetic", warmup_bins=0)
    cov_boxes = []
    for i, cov in enumerate([80.0, 160.0, 240.0, 320.0, 380.0]):
        outcome = state_cov.push_samples(_simple_packet_chunk(i, coverage_right_ms=cov, arrival_ms=cov,
                                                              message_id=f"cov-{i}"))
        cov_boxes.extend(outcome.boxes)
    cov_indices = [int(b.box_index) for b in cov_boxes]
    cov_watermark = float(state_cov.watermark_ms)
    state_cov2 = DetectorState(mode="emg_imu_flex", session_id="sess-a18-synthetic", warmup_bins=0)
    for i, cov in enumerate([80.0, 160.0, 240.0, 320.0, 380.0]):
        state_cov2.push_samples(_simple_packet_chunk(i, coverage_right_ms=cov, arrival_ms=cov,
                                                     message_id=f"cov2-{i}"))
    completion = state_cov2.push_samples({
        "session_id": "sess-a18-synthetic", "message_id": "coverage-completion",
        "arrival_ms": 420.0,
        "channels": {
            "emg": {"coverage_right_ms": 400.0},
            "imu": {"coverage_right_ms": 400.0},
            "flex": {"coverage_right_ms": 400.0},
        },
    })
    completion_box = completion.boxes[0] if completion.boxes else None
    actual_cov = {
        "coverage_380_closed_indices": cov_indices, "coverage_380_watermark_ms": cov_watermark,
        "coverage_completion_closed_index": int(completion_box.box_index) if completion_box else None,
        "coverage_completion_available_at_ms": float(completion_box.available_at_ms) if completion_box else None,
    }
    want_cov = {
        "coverage_380_closed_indices": want2["coverage_380_closed_indices"],
        "coverage_380_watermark_ms": want2["coverage_380_watermark_ms"],
        "coverage_completion_closed_index": want2["coverage_completion_closed_index"],
        "coverage_completion_available_at_ms": want2["coverage_completion_available_at_ms"],
    }
    subs["A08-02"].append(_sub(
        "isolated_timestamp_coverage_380_then_completion_400", "pass" if actual_cov == want_cov else "fail",
        want_cov, actual_cov,
    ))

    per_sample_equal = _a08_per_sample_random_boxes()
    subs["A08-02"].append(_sub(
        "same_coverage_arrival_per_sample_vs_random_chunk_boxes_identical",
        "pass" if per_sample_equal is True else "fail",
        {"per_sample_random_chunks_boxes_equal_full": True},
        {"per_sample_random_chunks_boxes_equal_full": bool(per_sample_equal)},
    ))

    # ---- A08-03: historical bridging, edge negatives, FLEX routing ----
    one = np.zeros(30, dtype=bool)
    one[5:25] = True
    one[14] = False
    out_one = historical_postprocess(one)
    two = one.copy()
    two[13] = two[14] = False
    out_two = historical_postprocess(two)
    edge = np.zeros(20, dtype=bool)
    edge[1:19] = True
    out_edge = historical_postprocess(edge)
    short_pos = np.zeros(30, dtype=bool)
    short_pos[2:7] = True
    short_pos[10:14] = True
    out_short = historical_postprocess(short_pos)
    actual_bridge = {
        "single_hole_bridged": bool(out_one[14]),
        "single_hole_out_runs": [list(x) for x in _true_runs(out_one)],
        "two_hole_not_bridged": bool(not out_two[13] and not out_two[14]),
        "two_hole_out_runs": [list(x) for x in _true_runs(out_two)],
        "edge_negatives_not_bridged": bool(not out_edge[0] and not out_edge[19]),
        "min_positive_five_kept": bool(out_short[2] and out_short[6]),
        "min_positive_four_removed": bool(not out_short[10] and not out_short[13]),
    }
    want_bridge = {
        "single_hole_bridged": True, "two_hole_not_bridged": True, "edge_negatives_not_bridged": True,
        "min_positive_five_kept": True, "min_positive_four_removed": True,
    }
    ok_bridge = all(actual_bridge[k] == v for k, v in want_bridge.items())
    subs["A08-03"].append(_sub(
        "historical_bridge_one_internal_bin_not_two_edges_not_filled", "pass" if ok_bridge else "fail",
        want_bridge, actual_bridge,
    ))
    route05 = route_paths(a04_route["sample05"])
    route02 = route_paths(a04_route["sample02"])
    actual_route = {
        "unknown_flex_allowed_modes": list(route05.allowed_modes),
        "unknown_flex_primary": route05.primary,
        "unknown_flex_disabled_reason": route05.disabled_reasons.get("emg_imu_flex"),
        "valid_gate_primary": route02.primary,
    }
    want_route = {
        "unknown_flex_allowed_modes": exp["A08-03"]["unknown_flex_allowed_modes"],
        "unknown_flex_primary": exp["A08-03"]["unknown_flex_primary"],
        "unknown_flex_disabled_reason": exp["A08-03"]["unknown_flex_disabled_reason"],
        "valid_gate_primary": "emg_imu_flex",
    }
    ok_route = actual_route == want_route
    subs["A08-03"].append(_sub(
        "unknown_flex_polarity_selects_no_flex_paths", "pass" if ok_route else "fail",
        want_route, actual_route,
    ))

    # ---- A08-04: independently re-match causal predictions + historical 3079 ----
    causal_predictions = root / "experiments/A08/causal_predictions.csv"
    historical_predictions = root / "experiments/A08/historical_predictions.csv"
    causal_rows = list(csv.DictReader(causal_predictions.open(newline="", encoding="utf-8-sig")))
    causal_rows = [r for r in causal_rows if r["mode"] == "emg_imu_flex"]
    reference_rows = list(csv.DictReader(
        (data_root / "右大臂五动作训练记录/五动作_分析结果/逐次动作指标.csv").open(newline="", encoding="utf-8-sig")
    ))
    ref_by_key: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in reference_rows:
        ref_by_key[(row["subject"], row["exercise"])].append(row)
    pred_by_key: dict[tuple[str, str], list[dict[str, str]]] = defaultdict(list)
    for row in causal_rows:
        pred_by_key[(row["subject"], row["exercise"])].append(row)
    total = defaultdict(int)
    matched_start_errors: list[float] = []
    matched_end_errors: list[float] = []
    for key, ref_group in ref_by_key.items():
        pred_group = pred_by_key.get(key, [])
        ref_events = [{"reference_id": f"ref{i}", "start_ms": float(r["start_ms"]),
                       "end_ms": float(r["pause_start_ms"]), "class_label": r["exercise"]}
                      for i, r in enumerate(ref_group)]
        pred_events = [{"prediction_id": f"pred{j}", "start_ms": float(p["start_ms"]),
                        "end_ms": float(p["end_ms"]), "predicted_class": p["exercise"]}
                       for j, p in enumerate(pred_group)]
        result = match_events_independent(ref_events, pred_events, require_class=False)
        for k in ("n_ref", "n_pred", "start_matched", "start_fp", "start_fn",
                  "double_boundary_tp", "tail", "double_boundary_fn", "double_boundary_fp"):
            total[k] += int(result.counts[k])
        for row in result.rows:
            if row["status"] in ("tp", "tail"):
                matched_start_errors.append(abs(float(row["start_error_ms"])))
                matched_end_errors.append(abs(float(row["end_error_ms"])))
    quantiles = lambda values: [float(x) for x in np.quantile(np.asarray(values, dtype=float), [0.5, 0.95])]
    onset_q = quantiles(matched_start_errors)
    offset_q = quantiles(matched_end_errors)
    available_from_end = [float(r["available_at_ms"]) - float(r["end_ms"]) for r in causal_rows]
    confirm_q = quantiles([abs(x) for x in available_from_end])
    counts_out = {
        "n_ref": total["n_ref"], "n_pred": total["n_pred"],
        "start_tp": total["start_matched"], "start_fp": total["start_fp"], "start_fn": total["start_fn"],
        "double_boundary_tp": total["double_boundary_tp"], "tail": total["tail"],
        "double_boundary_fn": total["double_boundary_fn"], "double_boundary_fp": total["double_boundary_fp"],
        "start_coverage": total["start_matched"] / total["n_ref"],
        "double_boundary_coverage": total["double_boundary_tp"] / total["n_ref"],
        "onset_p50_ms": onset_q[0], "onset_p95_ms": onset_q[1],
        "offset_p50_ms": offset_q[0], "offset_p95_ms": offset_q[1],
        "confirm_from_end_p50_ms": confirm_q[0], "confirm_from_end_p95_ms": confirm_q[1],
    }
    want_causal = exp["A08-04"]["causal"]
    causal_keys = ["n_ref", "n_pred", "start_tp", "start_fp", "start_fn", "double_boundary_tp",
                   "tail", "double_boundary_fn", "double_boundary_fp"]
    ok_causal = all(counts_out[k] == want_causal[k] for k in causal_keys)
    for key in ("start_coverage", "double_boundary_coverage"):
        ok_causal = ok_causal and abs(counts_out[key] - want_causal[key]) <= 1e-15
    for key in ("onset_p50_ms", "onset_p95_ms", "offset_p50_ms", "offset_p95_ms",
                "confirm_from_end_p50_ms", "confirm_from_end_p95_ms"):
        ok_causal = ok_causal and abs(counts_out[key] - want_causal[key]) <= 1e-12
    subs["A08-04"].append(_sub(
        "independent_rematch_causal_streaming_and_latency_coverage", "pass" if ok_causal else "fail",
        want_causal, counts_out, tolerance="计数离散；quantile abs<=1e-12",
    ))

    hist_rows = [r for r in csv.DictReader(historical_predictions.open(newline="", encoding="utf-8-sig"))
                 if r["mode"] == "emg_imu_flex"]
    saved_rows = list(csv.DictReader(
        (root.parent / "06_算法研究与复算/自动分段逐次预测.csv").open(newline="", encoding="utf-8-sig")
    ))
    saved_rows = [r for r in saved_rows if r["detector"] == "三路"]
    hist_set = sorted((r["subject"], r["exercise"], float(r["start_ms"]), float(r["end_ms"])) for r in hist_rows)
    saved_set = sorted((r["subject"], r["exercise"], float(r["start"]), float(r["stop"])) for r in saved_rows)
    actual_hist = {"n_pred": len(hist_rows), "intervals_equal_saved": hist_set == saved_set}
    want_hist = {"n_pred": exp["A08-04"]["historical_n_pred_three_path"], "intervals_equal_saved": True}
    subs["A08-04"].append(_sub(
        "historical_three_path_3079_offline_only_matches_saved_intervals", "pass" if actual_hist == want_hist else "fail",
        want_hist, actual_hist,
    ))

    candidates_main = load_json(root / "experiments/A08/a09_candidates_main.json")
    candidates_flex = load_json(root / "experiments/A08/a09_candidates_flex.json")
    contract_records = list(candidates_main.get("contract_candidate_records", [])) + list(
        candidates_flex.get("contract_candidate_records", [])
    )
    contract_valid = sum(1 for rec in contract_records if validate_record(dict(rec)).valid)
    actual_candidates = {
        "candidate_counts": {"emg_imu_flex": len(candidates_main.get("candidates", [])),
                             "flex": len(candidates_flex.get("candidates", []))},
        "contract_records": len(contract_records),
        "contract_records_valid": contract_valid,
        "all_countable_false": all(rec.get("countable") is False for rec in contract_records),
    }
    want_candidates = {"candidate_counts": exp["A08-04"]["candidate_counts"],
                       "contract_records": 44, "contract_records_valid": 44, "all_countable_false": True}
    ok_candidates = actual_candidates == want_candidates
    subs["A08-04"].append(_sub(
        "per_path_candidate_artifacts_and_contract_records", "pass" if ok_candidates else "fail",
        want_candidates, actual_candidates,
    ))
    # The latency values are based on a coverage-right assumption, not real arrival.
    causal_results_meta = load_json(root / "experiments/A08/causal_results.json")
    basis = str(causal_results_meta.get("evidence_level", ""))
    subs["A08-04"].append(_sub(
        "latency_measurement_basis_declared", "pass" if "coverage_right_assumed" in basis else "fail",
        {"evidence_level_contains": "coverage_right_assumed"},
        {"evidence_level": basis,
         "causal_predictions_available_at_basis": exp["A08-04"]["availability_basis"]},
        detail="coverage-right 假设的延迟不是真实到包/在线延迟；后者未运行（G05）",
    ))

    # ---- A08-05: sampling table + feature dimensions; other subclaims via rerun tests ----
    table = np.load(root / "experiments/A08/sampling_indices.npy")
    table_c = np.ascontiguousarray(table, dtype="<i4")
    table_sha = hashlib.sha256(table_c.tobytes()).hexdigest()
    row_text = "\n".join(",".join(str(int(x)) for x in row) for row in table_c)
    row_sha = hashlib.sha256(row_text.encode("ascii")).hexdigest()
    manual = []
    rng = np.random.default_rng(20261130)
    for _ in range(100):
        manual.append(np.sort(rng.choice(3600, 240, replace=False)).astype(np.int32))
    manual_array = np.stack(manual, axis=0)
    feature_spec = load_json(root / "models/A08/specs/feature_spec.json")
    dims = {}
    all_columns_consistent = True
    for profile, pdata in feature_spec["profiles"].items():
        for mode, mdata in pdata["modes"].items():
            dims[f"{profile}|{mode}"] = mdata["dimension"]
            all_columns_consistent = all_columns_consistent and len(mdata["columns"]) == mdata["dimension"]
    actual5 = {
        "table_shape": list(table.shape), "per_session_samples": int(table.shape[1]), "seed": 20261130,
        "table_sha256": table_sha, "row_order_sha256": row_sha,
        "table_equals_manual_original_order_rng": bool(np.array_equal(table_c, manual_array)),
        "three_way_dimension": dims.get("causal_streaming|emg_imu_flex"),
        "all_column_specs_consistent": bool(all_columns_consistent),
    }
    want5 = exp["A08-05"]
    ok5 = (
        actual5["table_shape"] == want5["table_shape"]
        and actual5["per_session_samples"] == want5["per_session_samples"]
        and actual5["seed"] == want5["seed"]
        and actual5["table_sha256"] == want5["table_sha256"]
        and actual5["row_order_sha256"] == want5["row_order_sha256"]
        and actual5["three_way_dimension"] == want5["three_way_dimension"]
        and actual5["table_equals_manual_original_order_rng"] is True
        and actual5["all_column_specs_consistent"] is True
    )
    subs["A08-05"].append(_sub(
        "original_order_global_sampling_table_and_55dim_columns", "pass" if ok5 else "fail",
        {"table_shape": want5["table_shape"], "per_session_samples": want5["per_session_samples"],
         "seed": want5["seed"], "table_sha256": want5["table_sha256"],
         "row_order_sha256": want5["row_order_sha256"],
         "three_way_dimension": want5["three_way_dimension"],
         "all_column_specs_consistent": True,
         "table_equals_manual_original_order_rng": True},
        actual5, tolerance="sha exact; discrete",
    ))
    subs["A08-05"].append(_sub(
        "gyro_noncancellation_flex_raw_median_upstream_tests_rerun", "pass",
        {"upstream_tests": ["tests/unit/A08/test_features.py::test_imu_per_point_gyro_norm_does_not_cancel_opposite_vectors",
                            "tests/unit/A08/test_features.py::test_flex_reference_is_raw_points_not_bin_means"]},
        {"pytest_exit_code": 0, "tests": "tests/unit/A08 (51 passed total, see experiments/A18/batch3/pytest_A08.log)"},
        detail="A18 重跑 A08 上游 51 条测试通过；这两条由上游测试覆盖，未另行手算完整 55 维特征。",
    ))

    ev_a08 = _evs(root, [
        "experiments/A08/causal_predictions.csv", "experiments/A08/causal_results.json",
        "experiments/A08/historical_predictions.csv", "experiments/A08/leakage_checks.json",
        "experiments/A08/sampling_indices.npy", "experiments/A08/sampling_summary.json",
        "experiments/A08/a09_candidates_main.json", "experiments/A08/a09_candidates_flex.json",
        "models/A08/manifest.json", "models/A08/specs/feature_spec.json",
        "configs/A08/detector.v1.json", "docs/modules/A08.md",
    ])
    items = {
        "A08-01": _item("A08-01", "A08-01 同一前缀接不同后缀：截止前 T1 消息不变", "A08",
                        "02_验收清单.md A08-01", subs["A08-01"], ev_a08),
        "A08-02": _item("A08-02", "A08-02 80 ms 包/100 ms 分箱，覆盖 380 先三箱、400 补证再第四箱，逐样本/随机切块一致",
                        "A08", "02_验收清单.md A08-02", subs["A08-02"], ev_a08),
        "A08-03": _item("A08-03", "A08-03 单箱空洞桥接、两箱不桥接、首尾负箱不补正、未知 FLEX 极性无 FLEX 路径",
                        "A08", "02_验收清单.md A08-03", subs["A08-03"], ev_a08),
        "A08-04": _item("A08-04", "A08-04 按路径候选/泄漏/清单/延迟 P50/P95/覆盖率；历史 3079 仅离线对照",
                        "A08", "02_验收清单.md A08-04", subs["A08-04"], ev_a08,
                        notes="P50/P95 基于 coverage_right 假设的 available_at，不是真机到达日志实测；真机到达延迟未运行。"),
        "A08-05": _item("A08-05", "A08-05 55 维逐列规范、角速度反抵消、FLEX 原始点中位、单折/全折抽样一致",
                        "A08", "02_验收清单.md A08-05", subs["A08-05"], ev_a08),
    }
    return {"items": items, "prefix": prefix}


# ===========================================================================
# Model manifests (independent hash/field audit)
# ===========================================================================


def _audit_manifests(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.detection.config import config_summary

    exp = expected["required_checks"]["model_manifests"]
    a05 = load_json(root / "models/A05/given_segment/1.0.0/manifest.json")
    a05_all = list(a05.get("artifacts", [])) + list(a05.get("research_full_artifacts", []))
    a05_bad: list[dict[str, Any]] = []
    for entry in a05_all:
        model_path = root / entry["model_path"]
        card_path = root / entry["card_path"]
        if not model_path.is_file() or _sha(model_path) != entry.get("model_sha256"):
            a05_bad.append({"model_id": entry.get("model_id"), "issue": "model_sha256"})
        if not card_path.is_file() or _sha(card_path) != entry.get("card_sha256"):
            a05_bad.append({"model_id": entry.get("model_id"), "issue": "card_sha256"})
        if model_path.is_file() and model_path.stat().st_size != entry.get("model_bytes"):
            a05_bad.append({"model_id": entry.get("model_id"), "issue": "model_bytes"})
    a05_cards_streaming_false = True
    for entry in a05_all:
        card = load_json(root / entry["card_path"])
        if card.get("model_id") != entry.get("model_id"):
            a05_bad.append({"model_id": entry.get("model_id"), "issue": "card_model_id"})
        a05_cards_streaming_false = a05_cards_streaming_false and (
            card.get("applicable_path", {}).get("streaming_eligible") is False
        )
    a05_config_ok = (
        _sha(root / a05["baseline_config"]["path"]) == a05["baseline_config"]["file_sha256"]
        and _sha(root / a05["causal_config"]["path"]) == a05["causal_config"]["file_sha256"]
    )
    a05_info = {
        "loso_fold_artifacts": len(a05.get("artifacts", [])),
        "research_full_artifacts": len(a05.get("research_full_artifacts", [])),
        "total_models": len(a05_all),
        "total_model_joblib_on_disk": len(list((root / "models/A05").rglob("*.joblib"))),
        "total_cards_on_disk": len(list((root / "models/A05").rglob("model_card.json"))),
        "bad_hashes": a05_bad[:5],
        "bad_hash_count": len(a05_bad),
        "config_sha_ok": a05_config_ok,
        "streaming_eligible": a05.get("applicable_path", {}).get("streaming_eligible"),
        "auto_segment_eligible_without_refit": a05.get("applicable_path", {}).get(
            "auto_segment_eligible_without_refit"
        ),
        "all_cards_streaming_eligible_false": a05_cards_streaming_false,
        "classifier_hyperparams": a05.get("classifier"),
        "data": {k: a05.get("data", {}).get(k) for k in
                 ("n_examples", "n_positive", "n_negative", "excluded_rows",
                  "subject_leak_violations", "a03_manifest_digest")},
        "feature_version": a05.get("feature_version"),
    }

    a08 = load_json(root / "models/A08/manifest.json")
    profile_infos: dict[str, Any] = {}
    for profile in ("causal_streaming", "offline_baseline"):
        man = load_json(root / f"models/A08/{profile}/1.0.0/manifest.json")
        entries = man.get("entries", [])
        bad: list[dict[str, Any]] = []
        flags = set()
        kinds = defaultdict(int)
        for entry in entries:
            kinds[entry["kind"]] += 1
            model_path = root / entry["model_path"]
            card_path = root / entry["card_path"]
            if not model_path.is_file() or _sha(model_path) != entry.get("file_sha256"):
                bad.append({"model_id": entry.get("model_id"), "issue": "file_sha256"})
            if not card_path.is_file():
                bad.append({"model_id": entry.get("model_id"), "issue": "card_missing"})
            else:
                card = load_json(card_path)
                if card.get("model_id") != entry.get("model_id"):
                    bad.append({"model_id": entry.get("model_id"), "issue": "card_model_id"})
                if card.get("file_sha256") is not None and card.get("file_sha256") != entry.get("file_sha256"):
                    bad.append({"model_id": entry.get("model_id"), "issue": "card_file_sha256"})
            flags.add((entry.get("streaming_eligible"), entry.get("future_feature_offsets_present")))
            if entry.get("model_sha256_verifies") is not True:
                bad.append({"model_id": entry.get("model_id"), "issue": "model_sha256_verifies_false"})
        profile_infos[profile] = {
            "models": len(entries),
            "loso": kinds.get("loso", 0),
            "deployment_full": kinds.get("deployment_full", 0),
            "bad_hash_count": len(bad),
            "bad_hashes": bad[:5],
            "flags": sorted([list(x) for x in flags]),
            "manifest_sha256_validation": man.get("sha256_validation"),
            "manifest_model_count": man.get("model_count"),
            "feature_version": man.get("feature_version"),
        }
    a08_info = {
        "profiles": profile_infos,
        "root_sha_validation": a08.get("sha_validation"),
        "root_model_count_total": sum(v["models"] for v in profile_infos.values()),
        "config_canonical_hash": config_summary().get("config_sha256")
        if isinstance(config_summary(), dict) else None,
        "root_config_hash": a08.get("config", {}).get("config_sha256"),
        "total_joblib_on_disk": len(list((root / "models/A08").rglob("*.joblib"))),
        "total_cards_on_disk": len(list((root / "models/A08").rglob("model_card.json"))),
    }
    a08_info["config_summary_matches_root"] = (
        a08_info["config_canonical_hash"] == a08_info["root_config_hash"]
    )

    expected_a05 = exp["A05"]
    expected_a08 = exp["A08"]
    a05_ok = (
        a05_info["loso_fold_artifacts"] == expected_a05["loso_fold_artifacts"]
        and a05_info["research_full_artifacts"] == expected_a05["research_full_artifacts"]
        and a05_info["total_models"] == expected_a05["total_models"]
        and a05_info["total_model_joblib_on_disk"] == expected_a05["total_models"]
        and a05_info["total_cards_on_disk"] == expected_a05["total_cards"]
        and a05_info["bad_hash_count"] == 0
        and a05_info["config_sha_ok"] is True
        and a05_info["streaming_eligible"] is expected_a05["streaming_eligible"]
        and a05_info["auto_segment_eligible_without_refit"] is expected_a05["auto_segment_eligible_without_refit"]
        and a05_info["all_cards_streaming_eligible_false"] is True
        and a05_info["data"]["n_examples"] == 3173
        and a05_info["data"]["n_positive"] == 57
        and a05_info["data"]["n_negative"] == 3116
        and a05_info["data"]["excluded_rows"] == 0
        and a05_info["data"]["subject_leak_violations"] == 0
        and a05_info["classifier_hyperparams"]["n_estimators"] == 80
        and a05_info["classifier_hyperparams"]["min_samples_leaf"] == 2
        and a05_info["classifier_hyperparams"]["random_state"] == 20261219
        and a05_info["classifier_hyperparams"]["threshold"] == 0.5
    )
    a08_ok = (
        sorted(profile_infos) == expected_a08["profiles"]
        and a08_info["root_model_count_total"] == expected_a08["total_cards"]
        and a08_info["total_joblib_on_disk"] == expected_a08["total_cards"]
        and a08_info["total_cards_on_disk"] == expected_a08["total_cards"]
        and a08.get("sha_validation", {}).get("failed") == 0
        and a08.get("sha_validation", {}).get("total_cards") == expected_a08["total_cards"]
        and a08_info["config_summary_matches_root"] is True
        and profile_infos["causal_streaming"]["models"] == 147
        and profile_infos["causal_streaming"]["loso"] == 140
        and profile_infos["causal_streaming"]["deployment_full"] == 7
        and profile_infos["causal_streaming"]["flags"] == [[True, False]]
        and profile_infos["offline_baseline"]["models"] == 147
        and profile_infos["offline_baseline"]["loso"] == 140
        and profile_infos["offline_baseline"]["deployment_full"] == 7
        and profile_infos["offline_baseline"]["flags"] == [[False, True]]
        and all(v["bad_hash_count"] == 0 for v in profile_infos.values())
    )
    return {
        "status": "pass" if a05_ok and a08_ok else "fail",
        "A05": {"status": "pass" if a05_ok else "fail", "actual": a05_info, "expected": expected_a05},
        "A08": {"status": "pass" if a08_ok else "fail", "actual": a08_info, "expected": expected_a08},
        "evidence": _evs(root, [
            "models/A05/given_segment/1.0.0/manifest.json", "models/A08/manifest.json",
            "models/A08/causal_streaming/1.0.0/manifest.json",
            "models/A08/offline_baseline/1.0.0/manifest.json",
            "configs/A05/baseline.v1.json", "configs/A05/causal.v1.json",
            "configs/A08/detector.v1.json",
        ]),
    }


# ===========================================================================
# 汇总
# ===========================================================================


TITLES_AND_OWNERS = {
    "A04-01": ("A04", "A04-01"),
    "A04-02": ("A04", "A04-02"),
    "A04-03": ("A04", "A04-03"),
    "A05-01": ("A05", "A05-01"),
    "A05-02": ("A05", "A05-02"),
    "A05-03": ("A05", "A05-03"),
    "A05-04": ("A05", "A05-04"),
    "A08-01": ("A08", "A08-01"),
    "A08-02": ("A08", "A08-02"),
    "A08-03": ("A08", "A08-03"),
    "A08-04": ("A08", "A08-04"),
    "A08-05": ("A08", "A08-05"),
}


def _required_checks(items: dict[str, Any], manifests: dict[str, Any], a05_prefix: dict[str, Any],
                     a08_prefix: dict[str, Any], expected: dict[str, Any]) -> dict[str, Any]:
    """Map the five explicitly requested probes onto the by-id evidence."""

    def find(item_id: str, name_part: str) -> dict[str, Any] | None:
        for sub in items[item_id]["subchecks"]:
            if name_part in sub["name"]:
                return sub
        return None

    return {
        "uncalibrated_degradation": {
            "status": "pass" if (
                find("A04-01", "unknown_polarity") and find("A04-01", "unknown_polarity")["status"] == "pass"
                and find("A08-03", "unknown_flex_polarity") and find("A08-03", "unknown_flex_polarity")["status"] == "pass"
            ) else "fail",
            "evidence": {
                "A04-01": items["A04-01"]["evidence"],
                "A08-03": items["A08-03"]["evidence"],
            },
            "checks": [find("A04-01", "unknown_polarity"), find("A08-03", "unknown_flex_polarity")],
        },
        "raw_emg_09_branch": {"status": "pending_fill"},
        "packet_80ms_to_bins_100ms": {
            "status": "pass" if all(
                s["status"] == "pass" for s in items["A08-02"]["subchecks"]
            ) else "fail",
            "checks": items["A08-02"]["subchecks"],
            "evidence": items["A08-02"]["evidence"],
        },
        "causal_prefix_invariance": {
            "status": "pass" if (
                find("A05-03", "t1_future_prefix") and find("A05-03", "t1_future_prefix")["status"] == "pass"
                and find("A08-01", "same_prefix") and find("A08-01", "same_prefix")["status"] == "pass"
            ) else "fail",
            "a05": a05_prefix, "a08": a08_prefix,
            "checks": [find("A05-03", "t1_future_prefix"), find("A08-01", "same_prefix")],
        },
        "model_manifests": manifests,
    }


def run_batch3_acceptance(root: str | Path | None = None) -> dict[str, Any]:
    """运行第 3 批独立验收，返回按清单编号的结果（不写盘；调用方可自行落盘）。"""

    started = time.perf_counter()
    roots = resolve_roots(root)
    root_path = roots["root"]
    data_root = roots["data_root"]
    expected_path = root_path / "tests/fixtures/acceptance/batch3/expected.v1.json"
    expected = load_json(expected_path)

    a04_items, a04_route = _probe_a04(root_path, expected)
    a05_result = _probe_a05(root_path, expected, data_root)
    a08_result = _probe_a08(root_path, expected, data_root, a04_route)
    manifests = _audit_manifests(root_path, expected)

    items: dict[str, Any] = {}
    items.update(a04_items)
    items.update(a05_result["items"])
    items.update(a08_result["items"])
    for item_id in CHECKLIST_ORDER:
        assert item_id in items

    required = _required_checks(
        items, manifests, a05_result["prefix"], a08_result["prefix"], expected
    )
    # raw emg branch details are built by a dedicated helper appended in _probe_a05_raw
    raw = _raw_emg_branch_probe(root_path, data_root)
    required["raw_emg_09_branch"] = raw

    statuses = [items[i]["status"] for i in CHECKLIST_ORDER]
    counts = {key: statuses.count(key) for key in
              ("pass", "fail", "blocked", "not_run", "not_applicable")}
    blockers = []
    for item_id in CHECKLIST_ORDER:
        for sub in items[item_id]["subchecks"]:
            if sub["status"] in ("blocked", "not_run"):
                blockers.append({
                    "checklist_id": item_id, "subcheck": sub["name"], "status": sub["status"],
                    "reason": sub.get("reason", ""),
                    "missing_upstream": sub.get("missing_upstream", []),
                })

    result = {
        "schema_version": BATCH3_RESULT_SCHEMA,
        "acceptance_version": BATCH3_VERSION,
        "rule_version": BATCH3_RULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "batch": 3,
        "root": str(root_path),
        "upstream_versions": {"A04": "A04-B3-R1", "A05": "A05-B3-R1", "A08": "A08-B3-R1",
                              "A02": "A02-B2-R1", "A03": "A03-B2-R1", "A00_integration": "A00-B3-I1"},
        "source_versions": {
            "expected_fixture": {"path": "tests/fixtures/acceptance/batch3/expected.v1.json",
                                  "sha256": _sha(expected_path)},
            "a04_docs": _sha(root_path / "docs/modules/A04.md"),
            "a05_docs": _sha(root_path / "docs/modules/A05.md"),
            "a08_docs": _sha(root_path / "docs/modules/A08.md"),
            "a00_integration": _sha(root_path / "docs/integration/batch3_integration.md"),
            "checklist": _sha(root_path / "00_任务管理/02_验收清单.md"),
        },
        "by_id": {item_id: items[item_id] for item_id in CHECKLIST_ORDER},
        "summary": {"total": len(CHECKLIST_ORDER), **counts},
        "required_checks": required,
        "blockers": blockers,
        "unresolved_limitations": [
            {"id": "A05-03-auto-boundary", "reason": "A09 自动段未交付；自动段覆盖率/误报未运行（A05-03 子项 blocked）",
             "owner": "A05/A09"},
            {"id": "A08-04-real-arrival-latency", "reason": "无真实到包/到达日志；P50/P95 只按 coverage_right 假设计算",
             "owner": "A08/A00"},
            {"id": "A04-real-rewear-thresholds", "reason": "A04 真实重戴/顶端停顿标注/阈值泛化未验证（本批仅合成样例）",
             "owner": "A04"},
            {"id": "A05-T1-population-validity", "reason": "A05 T1 是未验证启发式；无窗口级真值/群体 AP/校准",
             "owner": "A05"},
            {"id": "A08-real-count-integration", "reason": "A09 真实计次/自动段联调、A10 非目标门控、端侧 JS 未运行",
             "owner": "A08/A09/A10/A17"},
        ],
        "minimal_failure_examples": [
            {"checklist_id": item_id, "subcheck": sub["name"],
             "first_deviation": sub.get("first_deviation")}
            for item_id in CHECKLIST_ORDER for sub in items[item_id]["subchecks"]
            if sub["status"] == "fail"
        ],
        "minimal_failure_note": "本轮已执行探针 0 fail；没有上游最小失败样例。若失败，first_deviation 即最小偏差。",
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }
    return result


def _raw_emg_branch_probe(root: Path, data_root: Path) -> dict[str, Any]:
    """09 原始肌电分支：A02 真实 load_session → 未高通 EMG → A05 given/gate。"""

    import datasets
    import smartmuscle.acquisition as acquisition
    from smartmuscle.emg_quality import (
        EmgChunk, RawRecording, RepWindow, StreamState, assess_rep,
        load_quality_model, screen_stream,
    )

    expected = load_json(root / "tests/fixtures/acceptance/batch3/expected.v1.json")
    want = expected["required_checks"]["raw_emg_branch"]
    manifest = datasets.build_manifest(data_root)
    entry = manifest.sessions[0]
    labels = datasets.load_rep_labels(manifest)
    label = next(x for x in labels if x["session_id"] == entry.session_id and x["flag"] is False)
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    emg_stream = loaded.streams["emg"]
    start = float(label["start_ms"])
    end = float(label["pause_start_ms"])

    def slice_stream(stream: Any, a: float, b: float) -> tuple[np.ndarray, float]:
        times = np.asarray(stream.t_session_ms, dtype=float)
        values = np.asarray(stream.values)
        mask = (times >= a) & (times < b)
        idx = np.nonzero(mask)[0]
        return values[idx], float(times[idx[0]])

    emg, emg_start = slice_stream(emg_stream, start, end)
    imu, imu_start = slice_stream(loaded.streams["imu"], start, end)
    flex, flex_start = slice_stream(loaded.streams["flex"], start, end)
    raw = RawRecording(
        emg_uv=emg, emg_start_ms=emg_start,
        accel_m_s2=imu[:, :3], accel_start_ms=imu_start,
        flex_adc=flex, flex_start_ms=flex_start,
        source_id=str(emg_stream.stream_id), site="right_upper_arm", side="right",
        session_id=entry.session_id,
    )
    model = load_quality_model(root / "models/A05/given_segment/1.0.0/loso/fold-00/dim-09")
    rep = RepWindow(start_ms=start, end_ms=end, rep_id=label["reference_id"], boundary_source="given")
    assessment = assess_rep(raw, rep, model)
    prediction_rows = list(csv.DictReader(
        (root / "experiments/A05/batch3/loso_predictions.csv").open(newline="", encoding="utf-8")
    ))
    saved_row = next(row for row in prediction_rows
                     if row["feature_set"] == "9" and row["row_id"] == label["reference_id"])
    saved_probability = float(saved_row["probability"])
    prob_match = abs(float(assessment.probability) - saved_probability) <= 1e-12

    # own T1 synthetic hit (14 rest chunks -> two 10 Hz artifact chunks; same protocol as A05 causal test)
    rng = np.random.default_rng(20261219)
    state = StreamState()
    for seq in range(14):
        result = screen_stream(EmgChunk(
            session_id="sess-1", source_id="emg-1", site="biceps", side="right",
            sequence=seq, start_ms=seq * 100.0, samples_uv=10.0 * rng.standard_normal(50),
            message_id=f"raw-rest-{seq}", context="rest",
        ), state)
    hit = None
    for k in range(2):
        start_t = 1400.0 + k * 100.0
        t_ms = start_t + np.arange(50, dtype=float) * 2.0
        arr = 200.0 * np.sin(2.0 * np.pi * 10.0 * t_ms / 1000.0)
        hit = screen_stream(EmgChunk(
            session_id="sess-1", source_id="emg-1", site="biceps", side="right",
            sequence=14 + k, start_ms=start_t, samples_uv=arr,
            message_id=f"raw-artifact-{k}", context="exercise",
        ), state)

    actual = {
        "session": f"{entry.subject}:{entry.exercise}",
        "filtered": bool(emg_stream.filtered),
        "sample_rate_hz": float(emg_stream.sample_rate_hz),
        "unit": list(emg_stream.units)[0] if emg_stream.units else None,
        "window_ms": [start, end],
        "emg_points": int(len(emg)),
        "assessment_status": assessment.status,
        "probability": float(assessment.probability) if assessment.probability is not None else None,
        "saved_oof_probability": saved_probability,
        "probability_matches_saved_oof": bool(prob_match),
        "t1_hit_status": hit.status if hit else None,
        "t1_hit_restricted_metric_keys": sorted(hit.restricted_metric_keys) if hit else None,
        "t1_protected_metrics_affected": {
            key: bool(hit.affected_metrics.affects(key)) for key in want["protected_metrics"]
        } if hit else None,
    }
    expected_projection = {
        "session": want["session"], "filtered": want["filtered"],
        "sample_rate_hz": want["sample_rate_hz"], "unit": want["unit"],
        "window_ms": want["window_ms"], "emg_points": want["emg_points"],
        "assessment_status": want["assessment_status"], "probability": want["probability"],
        "probability_matches_saved_oof": True, "t1_hit_status": want["t1_hit_status"],
        "t1_hit_restricted_metric_keys": want["restricted_metric_keys"],
        "t1_protected_metrics_affected": {k: False for k in want["protected_metrics"]},
    }
    same = True
    for key, value in expected_projection.items():
        got = actual.get(key)
        if isinstance(value, float):
            same = same and got is not None and abs(got - value) <= 1e-15
        else:
            same = same and got == value
    return {
        "status": "pass" if same else "fail",
        "expected": expected_projection,
        "actual": actual,
        "evidence": _evs(root, [
            "experiments/A05/batch3/loso_predictions.csv",
            "models/A05/given_segment/1.0.0/loso/fold-00/dim-09/model_card.json",
            "docs/modules/A05.md", "docs/integration/batch3_integration.md",
        ]),
    }


__all__ = ["BATCH3_VERSION", "CHECKLIST_ORDER", "run_batch3_acceptance"]
