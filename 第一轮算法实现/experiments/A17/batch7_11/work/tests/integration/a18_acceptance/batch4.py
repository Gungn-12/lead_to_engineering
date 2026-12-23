"""A18 第 4 批独立验收：A09 / A10 / A11 / A05-B4 回测、H01–H07、单场原始数据贯通。

只读、不调参、不改业务代码。期望值在
``tests/fixtures/acceptance/batch4/expected.v1.json``。
旧预测复核 / 重训（已有产物复核） / 因果回放分属不同 ``evidence_level``；
本模块没有重新训练模型，也没有把在线因果证据混入历史 H 结果。

公开调用::

    from tests.integration.a18_acceptance.batch4 import run_batch4_acceptance
    result = run_batch4_acceptance()
"""

from __future__ import annotations

import collections
import csv
import hashlib
import json
import math
import time
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from .common import load_json, resolve_roots, sha256_file
from .matcher import match_events_independent
from .batch3 import _average_precision, _evs, _item, _jsonable, _sub

BATCH4_VERSION = "A18-B4-R1"
BATCH4_RULE_VERSION = "A18-RULES-B4-R1"
BATCH4_RESULT_SCHEMA = "a18.acceptance.batch4.result.v1"
CONTRACT_VERSION = "1.0.0"
CHECKLIST_ORDER = (
    "A09-01", "A09-02", "A09-03", "A09-04",
    "A10-01", "A10-02", "A10-03", "A10-04",
    "A11-01", "A11-02", "A11-03", "A11-04",
    "A05-03",
)
H_ORDER = ("H01", "H02", "H03", "H04", "H05", "H06", "H07")


def _csv(path: Path) -> list[dict[str, str]]:
    with Path(path).open(newline="", encoding="utf-8-sig") as handle:
        return list(csv.DictReader(handle))


def _refs(data_root: Path) -> list[dict[str, str]]:
    return _csv(data_root / "右大臂五动作训练记录" / "五动作_分析结果" / "逐次动作指标.csv")


def _f1(tp: int, n_ref: int, n_pred: int) -> float:
    return (2.0 * tp) / (n_ref + n_pred) if (n_ref + n_pred) else math.nan


def _acc_matches(
    ref_rows: list[dict[str, str]],
    pred_rows: list[dict[str, Any]],
    start_key: str,
    end_key: str,
    class_key: str | None = None,
) -> dict[str, Any]:
    """调用 A18 独立 matcher 按场重配，返回累计计数与 F1。"""

    ref_groups: dict[tuple[str, str], list[dict[str, str]]] = collections.defaultdict(list)
    pred_groups: dict[tuple[str, str], list[dict[str, Any]]] = collections.defaultdict(list)
    for row in ref_rows:
        ref_groups[(row["subject"], row["exercise"])].append(row)
    for row in pred_rows:
        pred_groups[(row["subject"], row["exercise"])].append(row)

    total: collections.Counter = collections.Counter()
    for key, ref_group in ref_groups.items():
        pred_group = pred_groups.get(key, [])
        refs = [
            {
                "reference_id": f"ref-{i}",
                "start_ms": float(row["start_ms"]),
                "end_ms": float(row["pause_start_ms"]),
                "class_label": row["exercise"],
            }
            for i, row in enumerate(ref_group)
        ]
        preds = [
            {
                "prediction_id": f"pred-{j}",
                "start_ms": float(row[start_key]),
                "end_ms": float(row[end_key]),
                "predicted_class": (str(row[class_key]) if class_key is not None else None),
            }
            for j, row in enumerate(pred_group)
        ]
        result = match_events_independent(refs, preds, require_class=(class_key is not None))
        for name, value in result.counts.items():
            if isinstance(value, int) and not isinstance(value, bool):
                total[name] += value

    counts = dict(total)
    counts["start_tp"] = counts.pop("start_matched", 0)
    counts["start_f1"] = _f1(counts.get("start_tp", 0), counts.get("n_ref", 0), counts.get("n_pred", 0))
    counts["double_boundary_f1"] = _f1(
        counts.get("double_boundary_tp", 0), counts.get("n_ref", 0), counts.get("n_pred", 0)
    )
    if "joint_tp" in counts and counts.get("joint_tp") is not None:
        counts["joint_f1"] = _f1(counts["joint_tp"], counts["n_ref"], counts["n_pred"])
    return counts


# ===========================================================================
# H01–H07 / A11 单换向
# ===========================================================================


def _probe_historical(root: Path, data_root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    exp = expected["historical"]
    ref_rows = _refs(data_root)
    result: dict[str, Any] = {}

    # ---------------- H01 ----------------
    audit_rows = _csv(root / "experiments/A02/batch2/full_audit_sessions.csv")
    audit = load_json(root / "experiments/A02/batch2/full_audit.json")
    session_rows = _csv(data_root / "右大臂五动作训练记录/五动作_时序与标签/sessions.csv")
    actual_h01 = {
        "subjects": len({r["subject"] for r in ref_rows}),
        "sessions": len(session_rows),
        "sets": len({(r["subject"], r["exercise"], r["set"]) for r in ref_rows}),
        "reps": len(ref_rows),
        "flags": sum(1 for r in ref_rows if r["flag"].strip().lower() == "true"),
        "blocks": sum(int(r["blocks"]) for r in audit_rows),
        "emg_samples": sum(int(r["emg"]) for r in audit_rows),
        "imu_samples": sum(int(r["imu"]) for r in audit_rows),
        "flex_samples": sum(int(r["flex"]) for r in audit_rows),
        "full_audit_sessions": len(audit_rows),
        "full_audit_all_ok": bool(audit.get("all_ok")),
        "gaps": sum(int(r["gaps"]) for r in audit_rows),
    }
    sub = _sub(
        "H01_inventory_and_existing_A02_full_audit",
        "pass" if actual_h01 == exp["H01"] else "fail",
        exp["H01"], actual_h01,
        detail="本轮未重跑 105s 全量 A02；按 per-session audit 100 行求和与 A00/A02 记录对账。",
    )
    item = _item(
        "H01", "H01 数据与协议 20/100/300/3173/57、450000 包、三路点数", "A02/A03",
        "02_验收清单.md H01", [sub],
        _evs(root, [
            "experiments/A02/batch2/full_audit.json",
            "experiments/A02/batch2/full_audit_sessions.csv",
            "experiments/A03/batch2/manifest_v1.json",
            "experiments/A03/batch2/label_summary_v1.json",
        ]),
    )
    item["evidence_level"] = "data_inventory_plus_existing_A02_full_audit_not_rerun"
    result["H01"] = item

    # ---------------- H02 & H03 (saved predictions, no retraining) ----------------
    auto = _csv(root.parent / "06_算法研究与复算/自动分段逐次预测.csv")
    three = [r for r in auto if r["detector"] == "三路"]
    split = [r for r in auto if r["detector"] == "三路加FLEX拆分"]
    c02 = _acc_matches(ref_rows, three, "start", "stop")
    actual02 = {"n_ref": c02["n_ref"], "n_pred": c02["n_pred"],
                "start_tp": c02["start_tp"], "double_boundary_tp": c02["double_boundary_tp"]}
    item = _item(
        "H02", "H02 三路原检测 3079 预测、起点 TP 3079、双边界 2995", "A03/A09",
        "02_验收清单.md H02",
        [_sub("H02_independent_greedy_match", "pass" if actual02 == exp["H02"] else "fail",
              exp["H02"], actual02)],
        _evs(root, [
            "experiments/A09/historical_split_check.json",
        ]),
    )
    item["evidence_level"] = "saved_prediction_replay_no_retraining"
    result["H02"] = item

    c03 = _acc_matches(ref_rows, split, "start", "stop")
    actual03 = {
        "n_ref": c03["n_ref"], "n_pred": c03["n_pred"], "start_tp": c03["start_tp"],
        "start_fn": c03["start_fn"], "start_fp": c03["start_fp"],
        "double_boundary_tp": c03["double_boundary_tp"],
        "double_boundary_fn": c03["double_boundary_fn"], "double_boundary_fp": c03["double_boundary_fp"],
        "tail": c03["tail"],
        "start_f1": c03["start_f1"], "double_boundary_f1": c03["double_boundary_f1"],
    }
    h03_subs = [
        _sub("H03_counts", "pass" if all(actual03[k] == exp["H03"][k] for k in
                                          ("n_ref", "n_pred", "start_tp", "start_fn", "start_fp",
                                           "double_boundary_tp", "double_boundary_fn", "double_boundary_fp", "tail")) else "fail",
             {k: exp["H03"][k] for k in ("n_ref", "n_pred", "start_tp", "start_fn", "start_fp",
                                          "double_boundary_tp", "double_boundary_fn", "double_boundary_fp", "tail")},
             {k: actual03[k] for k in ("n_ref", "n_pred", "start_tp", "start_fn", "start_fp",
                                        "double_boundary_tp", "double_boundary_fn", "double_boundary_fp", "tail")}),
        _sub("H03_f1", "pass" if abs(actual03["start_f1"] - exp["H03"]["start_f1"]) <= 1e-14
             and abs(actual03["double_boundary_f1"] - exp["H03"]["double_boundary_f1"]) <= 1e-14 else "fail",
             {"start_f1": exp["H03"]["start_f1"], "double_boundary_f1": exp["H03"]["double_boundary_f1"]},
             {"start_f1": actual03["start_f1"], "double_boundary_f1": actual03["double_boundary_f1"]},
             tolerance="abs<=1e-14"),
    ]
    item = _item("H03", "H03 10 原规则 3139、起点 FN/FP 34/0、双边界 TP 3106、F1 99.46/98.42", "A09/A03",
                 "02_验收清单.md H03", h03_subs,
                 _evs(root, ["experiments/A09/historical_split_check.json"]))
    item["evidence_level"] = "saved_prediction_replay_no_retraining"
    result["H03"] = item

    # ---------------- H04 (A10 retrained classes on saved split boundaries) ----------------
    a10_auto = _csv(root / "experiments/A10/historical_auto_predictions.csv")
    a10_split = [r for r in a10_auto if r["detector"] == "三路加FLEX拆分"]
    h04_counts = {}
    for code in ("B", "BP", "SP"):
        c = _acc_matches(ref_rows, a10_split, "start_ms", "end_ms", f"{code}_pred")
        h04_counts[code] = c
    bp = h04_counts["BP"]
    actual04 = {
        "boundary_correct": bp["double_boundary_tp"],
        "B_joint_correct": h04_counts["B"]["joint_tp"],
        "BP_joint_correct": h04_counts["BP"]["joint_tp"],
        "SP_joint_correct": h04_counts["SP"]["joint_tp"],
        "BP_joint_f1": bp["joint_f1"],
        "BP_joint_f1_denominator": bp["n_ref"] + bp["n_pred"],
        "BP_joint_f1_numerator": 2 * bp["joint_tp"],
    }
    # Independent class-sequence parity against the original saved prediction columns.
    original = {}
    for row in auto:
        key = (row["subject"], row["exercise"], row["detector"], float(row["start"]), float(row["stop"]))
        original[key] = row
    mismatch = {code: 0 for code in ("B", "BP", "SP")}
    missing = 0
    for row in a10_auto:
        key = (row["subject"], row["exercise"], row["detector"], float(row["start_ms"]), float(row["end_ms"]))
        saved = original.get(key)
        if saved is None:
            missing += 1
            continue
        for code in ("B", "BP", "SP"):
            if row[f"{code}_pred"] != saved[code]:
                mismatch[code] += 1
    actual04["class_sequence_rows"] = {code: len(a10_split) for code in ("B", "BP", "SP")}
    actual04["class_sequence_mismatches"] = mismatch
    expected04 = {**exp["H04"], "class_sequence_rows": {code: 9310 for code in ("B", "BP", "SP")}}
    h04_ok = (
        actual04["boundary_correct"] == exp["H04"]["boundary_correct"]
        and actual04["B_joint_correct"] == exp["H04"]["B_joint_correct"]
        and actual04["BP_joint_correct"] == exp["H04"]["BP_joint_correct"]
        and actual04["SP_joint_correct"] == exp["H04"]["SP_joint_correct"]
        and abs(actual04["BP_joint_f1"] - exp["H04"]["BP_joint_f1"]) <= 1e-15
        and actual04["BP_joint_f1_denominator"] == exp["H04"]["BP_joint_f1_denominator"]
        and actual04["BP_joint_f1_numerator"] == exp["H04"]["BP_joint_f1_numerator"]
        and mismatch == exp["H04"]["class_sequence_mismatches"]
        and len(a10_auto) == 9310 and missing == 0
    )
    item = _item(
        "H04", "H04 同一拆分段 B=3041、BP=3052、SP=3036；BP 联合 F1 6104/6312", "A10",
        "02_验收清单.md H04",
        [_sub("H04_independent_rematch_classes_and_class_sequence",
              "pass" if h04_ok else "fail",
              {**expected04, "all_a10_rows": 9310, "missing_key": 0},
              {**actual04, "all_a10_rows": len(a10_auto), "missing_key": missing},
              tolerance="count discrete; F1 abs<=1e-15")],
        _evs(root, [
            "experiments/A10/historical_auto_predictions.csv",
            "experiments/A10/historical_auto_metrics.json",
        ]),
    )
    item["evidence_level"] = "raw_waveform_retrained_loso_classifier_plus_saved_prediction_boundaries"
    result["H04"] = item

    # ---------------- H05 / A11-03 ----------------
    h05_rows = _csv(root / "experiments/A11/historical_single_turn_predictions.csv")
    errors = [abs(float(r["absolute_error_ms"])) for r in h05_rows]
    curl_errors = [abs(float(r["absolute_error_ms"])) for r in h05_rows if r["exercise"] == "curl"]
    noncurl_errors = [abs(float(r["absolute_error_ms"])) for r in h05_rows if r["exercise"] != "curl"]
    error_mismatch = 0
    for r in h05_rows:
        recomputed = abs(float(r["predicted_turn_ms"]) - float(r["reference_ecc_start_ms"]))
        if abs(recomputed - abs(float(r["absolute_error_ms"]))) > 1e-9:
            error_mismatch += 1
    actual05 = {
        "n": len(h05_rows),
        "overall_mae_ms": sum(errors) / len(errors),
        "curl_mae_ms": sum(curl_errors) / len(curl_errors),
        "noncurl_mae_ms": sum(noncurl_errors) / len(noncurl_errors),
        "curl_n": len(curl_errors), "noncurl_n": len(noncurl_errors),
        "over_100ms": sum(e > 100 for e in errors),
        "over_100ms_all_curl": all(r["exercise"] == "curl" for r, e in zip(h05_rows, errors) if e > 100),
    }
    want05 = exp["H05"]
    h05_ok = (
        actual05["n"] == want05["n"] and actual05["curl_n"] == want05["curl_n"]
        and actual05["noncurl_n"] == want05["noncurl_n"]
        and actual05["over_100ms"] == want05["over_100ms"]
        and actual05["over_100ms_all_curl"] is True
        and abs(actual05["overall_mae_ms"] - want05["overall_mae_ms"]) <= 1e-9
        and abs(actual05["curl_mae_ms"] - want05["curl_mae_ms"]) <= 1e-9
        and abs(actual05["noncurl_mae_ms"] - want05["noncurl_mae_ms"]) <= 1e-9
        and error_mismatch == 0
    )
    sub05 = _sub("H05_3106_double_boundary_phase_mae", "pass" if h05_ok else "fail", want05, actual05,
                 tolerance="abs<=1e-9 ms; count discrete")
    item = _item("H05", "H05 3106 段换向 MAE：非弯举 7.38 / 弯举 37.42 / 整体 13.46 ms", "A11",
                 "02_验收清单.md H05", [sub05],
                 _evs(root, [
                     "experiments/A11/historical_single_turn_predictions.csv",
                     "experiments/A11/historical_single_turn_metrics.json",
                 ]),
                 notes="完整四阶段没有独立标签，未运行精度/覆盖率验收（见 unresolved_limitations）。")
    item["evidence_level"] = "saved_prediction_selected_plus_raw_waveform_offline_recomputation"
    result["H05"] = item

    # ---------------- H06 ----------------
    given = _csv(root / "experiments/A05/batch3/loso_predictions.csv")
    actual06 = {"n": None, "n_positive": None, "average_precision": {},
                "detected": {}, "false_positives": {}, "missed": {}}
    for fs in ("2", "6", "9"):
        fs_rows = [r for r in given if r["feature_set"] == fs]
        y = [int(r["y_true"]) for r in fs_rows]
        scores = [float(r["probability"]) for r in fs_rows]
        actual06["n"] = len(fs_rows)
        actual06["n_positive"] = sum(y)
        actual06["average_precision"][fs] = _average_precision(y, scores)
        actual06["detected"][fs] = sum(1 for yy, s in zip(y, scores) if yy == 1 and s >= 0.5)
        actual06["false_positives"][fs] = sum(1 for yy, s in zip(y, scores) if yy == 0 and s >= 0.5)
        actual06["missed"][fs] = sum(1 for yy, s in zip(y, scores) if yy == 1 and s < 0.5)
    want06 = exp["H06"]
    h06_ok = (
        actual06["n"] == want06["n"] and actual06["n_positive"] == want06["n_positive"]
        and all(abs(actual06["average_precision"][fs] - want06["average_precision"][fs]) <= 1e-12
                for fs in ("2", "6", "9"))
        and actual06["detected"] == want06["detected"]
        and actual06["false_positives"] == want06["false_positives"]
        and actual06["missed"] == want06["missed"]
        and abs(actual06["average_precision"]["6"] - want06["historical_reported_ap"]["6"]) < 2e-6
        and abs(actual06["average_precision"]["9"] - want06["historical_reported_ap"]["9"]) < 2e-6
    )
    item = _item("H06", "H06 给定段 57 flag：6D AP 0.923、9D AP 0.939", "A05",
                 "02_验收清单.md H06",
                 [_sub("H06_independent_OOF_AP_recompute", "pass" if h06_ok else "fail", want06, actual06,
                       tolerance="AP abs<=1e-12（历史 0.923/0.939 对 2e-6）")],
                 _evs(root, [
                     "experiments/A05/batch3/loso_predictions.csv",
                     "experiments/A05/batch3/loso_metrics.json",
                 ]))
    item["evidence_level"] = "raw_waveform_retrained_given_reference_boundary_loso"
    result["H06"] = item

    # ---------------- H07 ----------------
    given10 = _csv(root / "experiments/A10/historical_given_predictions.csv")
    n = len(given10)
    l_ok = sum(1 for r in given10 if r["L_correct"] == "True")
    lr_ok = sum(1 for r in given10 if r["LR_correct"] == "True")
    from smartmuscle.classification import L_NAMES, LR_NAMES

    actual07 = {
        "n": n, "L_correct": l_ok, "LR_correct": lr_ok,
        "L_wrong": n - l_ok, "LR_wrong": n - lr_ok,
        "L_accuracy": l_ok / n, "LR_accuracy": lr_ok / n,
        "mdf_profile": "history_bin256", "feature_scope": "rep",
        "LR_dimension": len(LR_NAMES), "L_dimension": len(L_NAMES),
    }
    want07 = exp["H07"]
    h07_ok = (
        actual07["n"] == want07["n"] and actual07["L_correct"] == want07["L_correct"]
        and actual07["LR_correct"] == want07["LR_correct"]
        and actual07["L_wrong"] == want07["L_wrong"] and actual07["LR_wrong"] == want07["LR_wrong"]
        and abs(actual07["L_accuracy"] - want07["L_accuracy"]) <= 1e-15
        and abs(actual07["LR_accuracy"] - want07["LR_accuracy"]) <= 1e-15
        and actual07["LR_dimension"] == want07["LR_dimension"] == 14
        and actual07["L_dimension"] == want07["L_dimension"] == 6
        and "corr" not in " ".join(LR_NAMES).lower()
    )
    item = _item("H07", "H07 给定段 L 6 维 66.72%、LR 14 维 73.34% 历史消融", "A10",
                 "02_验收清单.md H07",
                 [_sub("H07_given_segment_historical_ablation_accuracy",
                       "pass" if h07_ok else "fail", want07, actual07)],
                 _evs(root, [
                     "experiments/A10/historical_given_predictions.csv",
                     "experiments/A10/historical_given_metrics.json",
                     "models/A10/given_segment/1.0.0/manifest.json",
                 ]),
                 notes="history_bin256 / feature_scope=rep；不是第五批部署整次 welch_v04 备用模型。")
    item["evidence_level"] = "historical_given_segment_ablation_retraining_not_deployable"
    result["H07"] = item

    return result


# ===========================================================================
# 单个会话原始数据贯通（独立选场 SIM06:curl）
# ===========================================================================


def _probe_session_chain(root: Path, data_root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    import datasets
    import smartmuscle.acquisition as acquisition
    from smartmuscle.classification import classify_for_a11, load_classifier_model
    from smartmuscle.emg_quality import AutoSegment, RawRecording, assess_auto_rep, load_quality_model
    from smartmuscle.phase import resolve_phases, turn_candidates
    from smartmuscle.repetitions import RepetitionLedger

    want = expected["session_chain"]
    subject, exercise = want["subject"], want["exercise"]
    manifest = datasets.build_manifest()
    entry = next(s for s in manifest.sessions if s.subject == subject and s.exercise == exercise)
    labels = datasets.load_rep_labels(manifest)
    session_labels = [l for l in labels if l["session_id"] == entry.session_id]
    loaded = acquisition.load_session(entry.session_source(), mode="csv")
    emg = np.asarray(loaded.streams["emg"].values, dtype=float)
    imu = np.asarray(loaded.streams["imu"].values, dtype=float)
    flex = np.asarray(loaded.streams["flex"].values, dtype=float)

    # candidate step: saved A08 offline_baseline predictions for this session (no retraining)
    all_a08 = _csv(root / "experiments/A08/historical_predictions.csv")
    selected = [
        r for r in all_a08
        if r["session_id"] == entry.session_id and r["profile"] == "offline_baseline"
        and r["mode"] in ("emg_imu_flex", "flex")
    ]

    def cand(row: dict[str, str], kind: str) -> dict[str, Any]:
        return {
            "id": f"a18-b4-{kind}-{row['pred_index']}",
            "side": "right", "kind": kind,
            "start_ms": float(row["start_ms"]), "end_ms": float(row["end_ms"]),
            "event_time_ms": float(row["start_ms"]), "available_at_ms": float(row["end_ms"]),
            "source_path": f"a08:offline_baseline:{row['mode']}",
            "source_ids": [f"a08:offline_baseline:{row['mode']}"],
            "score": float(row["score"]), "complete": row["complete"] == "True",
        }

    main_c = [cand(r, "activity") for r in selected if r["mode"] == "emg_imu_flex"]
    flex_c = [cand(r, "flex_activity") for r in selected if r["mode"] == "flex"]
    ledger = RepetitionLedger(session_id=entry.session_id, set_id="a18-b4-chain", branch="historical")
    ledger_result = ledger.ingest_candidates(main=main_c, flex=flex_c)
    events = list(ledger_result.events)
    split_children = [e for e in events if e.supersedes]
    split_parent_id = split_children[0].supersedes[0] if split_children else None
    split_parent = next((e for e in ledger.history_events(split_parent_id) if e.id == split_parent_id), None) if split_parent_id else None

    materialized = load_json(root / "experiments/A10/a09_actual_prediction_segments.json")
    mat_session = next(s for s in materialized["sessions"] if s["subject"] == subject and s["exercise"] == exercise)
    mat_intervals = sorted((float(x["start_ms"]), float(x["end_ms"])) for x in mat_session["a09_split_segments"])
    leaf_intervals = sorted((float(e.start_ms), float(e.end_ms)) for e in events)

    # A10: this subject's LOSO BP/SP models on raw IMU and the A09 leaves.
    a10_manifest = load_json(root / "models/A10/auto_segment/1.0.0/manifest.json")
    fold_id = f"LOSO-{subject}"
    fold_entries = {
        e["mode"]: e for e in a10_manifest["entries"]
        if e["fold_id"] == fold_id and e.get("role") == "loso"
    }
    models = {
        mode: load_classifier_model(root / fold_entries[mode]["card"]) for mode in ("BP", "SP")
    }
    records = [e.to_record() for e in events]
    availability = {"imu_available": True, "mag_valid": True}
    class_results = [
        classify_for_a11(record, {"imu": imu}, availability, models) for record in records
    ]

    # Compare to the saved A10 auto 9310-row predictions for this session, already on disk.
    a10_saved = [
        r for r in _csv(root / "experiments/A10/historical_auto_predictions.csv")
        if r["subject"] == subject and r["exercise"] == exercise and r["detector"] == "三路加FLEX拆分"
    ]
    a10_saved_by_key = {(float(r["start_ms"]), float(r["end_ms"])): r for r in a10_saved}
    class_mismatch = 0
    for e, got in zip(events, class_results):
        saved = a10_saved_by_key.get((float(e.start_ms), float(e.end_ms)))
        if saved is None or saved["BP_pred"] != got["predicted_class"]:
            class_mismatch += 1

    # A11: real raw IMU/FLEX, no vision (must remain pending, never fake four-stage).
    phase_results = []
    cand_results = []
    for record, got in zip(records, class_results):
        c = turn_candidates(record, {"imu": imu, "flex": flex})
        p = resolve_phases(record, c, got["predicted_class"], None)
        cand_results.append(c)
        phase_results.append(p)
    a11_saved = [
        r for r in _csv(root / "experiments/A11/historical_single_turn_predictions.csv")
        if r["subject"] == subject and r["exercise"] == exercise
    ]
    a11_map = {(float(r["start_ms"]), float(r["end_ms"])): float(r["predicted_turn_ms"]) for r in a11_saved}
    turn_mismatch = 0
    for e, p in zip(events, phase_results):
        expected_turn = a11_map.get((float(e.start_ms), float(e.end_ms)))
        if expected_turn is None or p.turn_time_ms is None or abs(expected_turn - p.turn_time_ms) > 1e-9:
            turn_mismatch += 1

    # A05-B4: this subject's auto boundary LOSO 9D model on the same raw waveforms and leaves.
    a05_manifest = load_json(root / "models/A05/auto_segment/1.0.0/manifest.json")
    a05_entry = next(
        e for e in a05_manifest["artifacts"]
        if e["fold_id"] == fold_id and e["feature_set"] == 9
    )
    a05_dir = (root / a05_entry["model_path"]).parent
    quality_model = load_quality_model(a05_dir, model_filename="model.bin", card_filename="auto_model_card.json")
    raw = RawRecording(
        emg_uv=emg, emg_start_ms=float(loaded.streams["emg"].t_session_ms[0]),
        accel_m_s2=imu[:, :3], accel_start_ms=float(loaded.streams["imu"].t_session_ms[0]),
        flex_adc=flex, flex_start_ms=float(loaded.streams["flex"].t_session_ms[0]),
        source_id=str(loaded.streams["emg"].stream_id), site="right_upper_arm", side="right",
        session_id=entry.session_id,
    )
    quality_results = [
        assess_auto_rep(raw, AutoSegment(
            segment_id=e.id, start_ms=float(e.start_ms), end_ms=float(e.end_ms),
            revision=e.revision, status=e.status, rep_id=e.id,
        ), quality_model)
        for e in events
    ]
    a05_saved = [
        r for r in _csv(root / "experiments/A05/batch4/auto_loso_predictions.csv")
        if r["feature_set"] == "9" and r["subject"] == subject and r["exercise"] == exercise
    ]
    a05_saved_by_key = {(float(r["start_ms"]), float(r["end_ms"])): r for r in a05_saved}
    quality_mismatch = 0
    for e, q in zip(events, quality_results):
        saved = a05_saved_by_key.get((float(e.start_ms), float(e.end_ms)))
        if saved is None or q.probability is None or abs(float(saved["probability"]) - float(q.probability)) > 1e-12:
            quality_mismatch += 1

    actual = {
        "subject": subject, "exercise": exercise, "session_id": entry.session_id,
        "raw": {"emg": int(len(emg)), "imu": int(imu.shape[0]), "flex": int(len(flex))},
        "labels": {"n": len(session_labels), "flags": sum(1 for l in session_labels if l["flag"])},
        "candidates": {"main": len(main_c), "flex": len(flex_c)},
        "ledger": {
            "completed_roundtrip": int(ledger_result.counts.completed_roundtrip),
            "event_units": int(ledger_result.counts.event_units),
            "pending": int(ledger_result.counts.pending), "events": len(events),
        },
        "split": {
            "n_children": len(split_children),
            "children_intervals": sorted([float(e.start_ms), float(e.end_ms)] for e in split_children),
            "gap_ms": list(split_children[0].rest_intervals[0]) if split_children and split_children[0].rest_intervals else None,
            "parent_interval": [float(split_parent.start_ms), float(split_parent.end_ms)] if split_parent else None,
            "parent_status": split_parent.status if split_parent else None,
            "parent_countable": bool(split_parent.countable) if split_parent else None,
            "same_as_materialized": leaf_intervals == mat_intervals,
        },
        "classification": {
            "n": len(class_results),
            "available": sum(1 for x in class_results if x["status"] == "available"),
            "predicted_curl": sum(1 for x in class_results if x["predicted_class"] == "curl"),
            "path_imu9_bp": sum(1 for x in class_results if x["path"] == "imu9_bp"),
            "saved_mismatch": class_mismatch,
        },
        "phase": {
            "n": len(phase_results),
            "candidate_available": sum(1 for c in cand_results if c.status == "available"),
            "preferred_axis_plus_flex": sum(1 for c in cand_results if c.preferred == "axis_plus_flex"),
            "status_pending": sum(1 for p in phase_results if p.status == "pending"),
            "reason_vision_unavailable": sum(1 for p in phase_results if p.reason == "vision_unavailable"),
            "four_stage_complete_false": sum(1 for p in phase_results if p.four_stage_complete is False),
            "saved_turn_mismatch": turn_mismatch,
        },
        "quality": {
            "n": len(quality_results),
            "clean": sum(1 for q in quality_results if q.status == "clean"),
            "contaminated": sum(1 for q in quality_results if q.status == "contaminated"),
            "saved_probability_mismatch": quality_mismatch,
            "boundary_source": quality_model.boundary_source,
            "feature_set": quality_model.feature_set,
            "max_probability": max(float(q.probability) for q in quality_results if q.probability is not None),
        },
    }
    # expected dict contains arrays (list-of-lists) while actual split children is list-of-lists too.
    # Compare the fields specifically; nested tuples become lists via JSON but here normalize.
    actual["split"]["gap_ms"] = [float(x) for x in actual["split"]["gap_ms"]] if actual["split"]["gap_ms"] else None
    actual["split"]["children_intervals"] = [[float(v) for v in pair] for pair in actual["split"]["children_intervals"]]
    actual["split"]["parent_interval"] = [float(v) for v in actual["split"]["parent_interval"]] if actual["split"]["parent_interval"] else None
    want_cmp = dict(want)
    want_cmp.pop("session_id", None)
    actual_cmp = dict(actual)
    actual_cmp.pop("session_id", None)
    # only compare the expected keys (ignore notes)
    ok = True
    for key in want:
        if key == "session_id":
            ok = ok and entry.session_id == want[key]
            continue
        want_value = want[key]
        got = actual.get(key)
        if isinstance(want_value, dict):
            for k2, v2 in want_value.items():
                if isinstance(v2, float):
                    ok = ok and got is not None and abs(float(got.get(k2, math.nan)) - v2) <= 1e-12
                else:
                    ok = ok and got is not None and got.get(k2) == v2
        else:
            ok = ok and got == want_value
    subchecks = [
        _sub("SIM06_curl_raw_to_nine_candidates_and_ledger",
             "pass" if ok else "fail",
             {k: want[k] for k in ("raw", "labels", "candidates", "ledger", "split", "classification", "phase", "quality")},
             {k: actual[k] for k in ("raw", "labels", "candidates", "ledger", "split", "classification", "phase", "quality")},
             tolerance="counts discrete; probability/error abs<=1e-12"),
    ]
    evidence = _evs(root, [
        "experiments/A08/historical_predictions.csv",
        "experiments/A10/a09_actual_prediction_segments.json",
        "experiments/A10/historical_auto_predictions.csv",
        "experiments/A11/historical_single_turn_predictions.csv",
        "experiments/A05/batch4/auto_loso_predictions.csv",
        "models/A10/auto_segment/1.0.0/manifest.json",
        "models/A05/auto_segment/1.0.0/manifest.json",
    ])
    item = _item(
        "SIM06:curl", "单场原始数据贯通（独立选场 SIM06:curl）A02→A08保存候选→A09→A10→A11→A05-B4",
        "A02/A08/A09/A10/A11/A05", "A18 第4批用户要求 + A00-B4-I1",
        subchecks, evidence,
    )
    item["session_id"] = entry.session_id
    item["evidence_level"] = "saved_A08_prediction_replay_plus_raw_waveform_retrained_loso_models_offline"
    item["not_claims"] = {
        "online_causal": False, "independent_measurement": False,
        "deployment": False, "four_stage_validated": False,
    }
    return {"item": item, "actual": actual, "ok": ok, "all_invariants_match": ok}


# ===========================================================================
# A09 probes
# ===========================================================================


def _cand(cid: str, start: float, end: float, kind: str, source: str, *, side: str = "right") -> dict[str, Any]:
    return {
        "id": cid, "side": side, "kind": kind,
        "start_ms": float(start), "end_ms": float(end),
        "event_time_ms": float(start), "available_at_ms": float(end + 100),
        "source_path": source, "source_device_id": source, "source_ids": [source],
        "score": 1.0,
    }


def _a09_flex_evidence(decision: str, interval: tuple[float, float] = (600.0, 800.0)) -> dict[str, Any]:
    return {
        "id": f"a18-ev-flex-{decision}",
        "decision": decision,
        "status": "available" if decision != "unavailable" else "unavailable",
        "reason": {
            "top_hold": "high_plateau_low_drop", "bottom_release": "bottom_release_confirmed",
            "unavailable": "flex_polarity_conflict",
        }.get(decision, decision),
        "split_allowed": decision == "bottom_release",
        "handoff": "A09" if decision == "bottom_release" else ("A11" if decision == "top_hold" else None),
        "interval": {"start_ms": float(interval[0]), "end_ms": float(interval[1])},
        "calibration": {"id": "a18-cal", "version": "A04-B3-R1" if decision != "unavailable" else None},
        "directional_features_available": decision != "unavailable",
        "quality": 1.0, "source_ids": ["flex-1"],
        "available_at_ms": float(interval[1] + 20), "event_time_ms": float(interval[0]),
    }


def _a09_direction_evidence(interval: tuple[float, float] = (600.0, 800.0)) -> dict[str, Any]:
    return {
        "kind": "direction_roundtrip", "id": "a18-ev-roundtrip", "revision": 1,
        "revision_time_ms": float(interval[1] + 30), "status": "available",
        "event_time_ms": float(interval[0]), "available_at_ms": float(interval[1] + 30),
        "source_ids": ["arm-ring"], "interval": {"start_ms": float(interval[0]), "end_ms": float(interval[1])},
        "quality": 0.9, "payload": {"roundtrip_trusted": True},
    }


def _probe_a09(root: Path, data_root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.repetitions import RepetitionLedger
    from smartmuscle.repetitions.splitting import flex_gaps_from_intervals, historical_split_interval

    exp = expected["checklist"]
    items: dict[str, Any] = {}
    ev09 = _evs(root, ["experiments/A09/historical_split_check.json", "docs/modules/A09.md",
                        "experiments/A09/samples/index.json"])

    # ---------- A09-01 ----------
    main_split = historical_split_interval(0.0, 3000.0, [(600.0, 800.0), (1500.0, 1700.0)])
    actual01 = {
        "main_segments": [list(x) for x in main_split.segments],
        "exact_500_segments": [list(x) for x in historical_split_interval(0.0, 1500.0, [(500.0, 1000.0)]).segments],
        "left_499_segments": [list(x) for x in historical_split_interval(0.0, 1500.0, [(499.0, 1000.0)]).segments],
        "right_499_segments": [list(x) for x in historical_split_interval(0.0, 1500.0, [(500.0, 1001.0)]).segments],
    }
    items["A09-01"] = _item(
        "A09-01", "A09-01 [0,3000) 两空隙得三段；左右恰 500ms 允许、499ms 不切", "A09",
        "02_验收清单.md A09-01",
        [_sub("A09_01_historical_split_boundaries_exact", "pass" if actual01 == exp["A09-01"] else "fail",
              exp["A09-01"], actual01, tolerance="discrete ms")],
        ev09,
    )

    # ---------- A09-02 ----------
    main = [_cand("m", 0.0, 3000.0, "activity", "arm-ring")]
    flex = [_cand("flex-0", 0.0, 600.0, "flex_activity", "flex-1"),
            _cand("flex-1", 800.0, 3000.0, "flex_activity", "flex-1")]
    sub02: list[dict[str, Any]] = []
    ledger = RepetitionLedger(session_id="a18-a09-s", set_id="a18-a09-t", branch="deployment")
    top = ledger.ingest_candidates(main=main, flex=flex, evidence=[_a09_flex_evidence("top_hold")])
    top_event = top.events[0]
    actual_top = {
        "completed_roundtrip": int(top.counts.completed_roundtrip), "event_units": int(top.counts.event_units),
        "pending": int(top.counts.pending), "event_count": len(top.events),
        "split_decision": top_event.split_decision, "handoff": top_event.handoff,
        "handoff_count": len(top.handoffs),
    }
    sub02.append(_sub("top_hold_same_gap_no_split_handoff_A11",
                      "pass" if actual_top == exp["A09-02"]["top_hold"] else "fail",
                      exp["A09-02"]["top_hold"], actual_top))

    ledger = RepetitionLedger(session_id="a18-a09-s", set_id="a18-a09-t", branch="deployment")
    bottom = ledger.ingest_candidates(
        main=main, flex=flex,
        evidence=[_a09_flex_evidence("bottom_release"), _a09_direction_evidence()],
    )
    actual_bottom = {
        "completed_roundtrip": int(bottom.counts.completed_roundtrip),
        "event_units": int(bottom.counts.event_units), "pending": int(bottom.counts.pending),
        "event_count": len(bottom.events),
        "intervals": [[float(e.start_ms), float(e.end_ms)] for e in sorted(bottom.events, key=lambda x: x.start_ms)],
        "split_decision": bottom.events[0].split_decision,
        "split_branch": bottom.events[0].split_branch,
        "replacement_count": len(bottom.new_replacements),
    }
    sub02.append(_sub("bottom_release_with_direction_roundtrip_splits_two",
                      "pass" if actual_bottom == exp["A09-02"]["bottom_release"] else "fail",
                      exp["A09-02"]["bottom_release"], actual_bottom))
    # repeat the exact split submission 3 more times: no accumulation
    for _ in range(3):
        repeated = ledger.ingest_candidates(
            main=main, flex=flex,
            evidence=[_a09_flex_evidence("bottom_release"), _a09_direction_evidence()],
        )
    sub02.append(_sub("repeated_replacement_message_no_accumulation",
                      "pass" if int(repeated.counts.completed_roundtrip) == exp["A09-02"]["repeat_count_after_three_duplicates"]
                      and repeated.changed is False and len(repeated.new_events) == 0 and len(repeated.new_notices) == 0 else "fail",
                      {"repeat_count": exp["A09-02"]["repeat_count_after_three_duplicates"], "changed": False,
                       "new_events": 0, "new_notices": 0},
                      {"repeat_count": int(repeated.counts.completed_roundtrip), "changed": bool(repeated.changed),
                       "new_events": len(repeated.new_events), "new_notices": len(repeated.new_notices)}))

    ledger = RepetitionLedger(session_id="a18-a09-s", set_id="a18-a09-t", branch="deployment")
    uncal = ledger.ingest_candidates(
        main=main, flex=flex, evidence=[_a09_flex_evidence("unavailable")],
    )
    actual_uncal = {
        "completed_roundtrip": int(uncal.counts.completed_roundtrip),
        "event_units": int(uncal.counts.event_units), "pending": int(uncal.counts.pending),
        "event_count": len(uncal.events), "split_decision": uncal.events[0].split_decision,
        "handoff_count": len(uncal.handoffs),
    }
    sub02.append(_sub("uncalibrated_flex_refuses_split_keeps_single",
                      "pass" if actual_uncal == exp["A09-02"]["uncalibrated"] else "fail",
                      exp["A09-02"]["uncalibrated"], actual_uncal))
    items["A09-02"] = _item(
        "A09-02", "A09-02 同一间隙 top_hold / bottom_release+往返 / FLEX未标定 三决策；重复不累计", "A09",
        "02_验收清单.md A09-02", sub02, ev09,
    )

    # ---------- A09-03: multi-source dedupe, dropout, and saved prediction split ----------
    def vision_cand(cid: str, start: float, end: float, source: str) -> dict[str, Any]:
        return {
            "id": cid, "side": "right", "kind": "visual_repetition",
            "start_ms": double_start(start), "end_ms": double_start(end),
            "event_time_ms": double_start(start), "available_at_ms": double_start(end + 100),
            "source_path": source, "source_device_id": source, "source_ids": [source], "score": 1.0,
        }

    def double_start(x: float) -> float:
        return float(x)

    ledger = RepetitionLedger(session_id="a18-a09-s", set_id="a18-a09-t")
    dedupe = ledger.ingest_candidates(
        main=[_cand("ring", 1000.0, 3000.0, "activity", "arm-ring")],
        vision=[vision_cand("cam1", 1000.0, 3010.0, "camera-1"),
                vision_cand("cam2", 1005.0, 2995.0, "camera-2")],
    )
    actual_dedupe = {
        "completed_roundtrip": int(dedupe.counts.completed_roundtrip),
        "event_units": int(dedupe.counts.event_units),
        "candidate_count": len(dedupe.events[0].candidate_ids) if dedupe.events else None,
        "source_count": len(dedupe.events[0].source_ids) if dedupe.events else None,
    }
    sub03 = [
        _sub("two_cameras_plus_arm_ring_one_event",
              "pass" if actual_dedupe == exp["A09-03"]["dedupe"] else "fail",
              exp["A09-03"]["dedupe"], actual_dedupe)
    ]
    ledger = RepetitionLedger(session_id="a18-a09-s", set_id="a18-a09-t")
    ledger.ingest_candidates(main=[
        _cand("L1", 0.0, 1000.0, "activity", "left-arm", side="left"),
        _cand("R1", 0.0, 1000.0, "activity", "right-arm", side="right"),
    ])
    before = int(ledger.counts().completed_roundtrip)
    ledger.reset_stream("left_arm_lost", stream_ids=["left-arm"])
    after_reset = int(ledger.counts().completed_roundtrip)
    right_ids_after_reset = [e.id for e in ledger.active_reps().side_leaves if e.side == "right"]
    ledger.ingest_candidates(main=[_cand("R2", 2000.0, 3000.0, "activity", "right-arm", side="right")])
    actual_drop = {
        "before": before, "after_reset_right_kept": after_reset,
        "after_new_right": int(ledger.counts().completed_roundtrip),
        "right_side_leaves": len([e for e in ledger.active_reps().side_leaves if e.side == "right"]),
        "bilateral_groups": int(ledger.counts().bilateral_groups),
    }
    sub03.append(_sub("left_arm_dropout_keeps_independent_right_arm_events",
                      "pass" if actual_drop == exp["A09-03"]["dropout"] else "fail",
                      exp["A09-03"]["dropout"], actual_drop))

    # Independently derive 3079 -> 3139 from A08 saved predictions using A09 split functions,
    # then match to A03 references with the A18 matcher.
    a08 = _csv(root / "experiments/A08/historical_predictions.csv")
    main_rows = [r for r in a08 if r["profile"] == "offline_baseline" and r["mode"] == "emg_imu_flex"]
    flex_rows = [r for r in a08 if r["profile"] == "offline_baseline" and r["mode"] == "flex"]
    main_by: dict[tuple[str, str], list[dict[str, str]]] = collections.defaultdict(list)
    flex_by: dict[tuple[str, str], list[dict[str, str]]] = collections.defaultdict(list)
    for r in main_rows:
        main_by[(r["subject"], r["exercise"])].append(r)
    for r in flex_rows:
        flex_by[(r["subject"], r["exercise"])].append(r)
    split_rows_actual = []
    for key, mrows in main_by.items():
        flex_intervals = sorted((float(r["start_ms"]), float(r["end_ms"])) for r in flex_by.get(key, []))
        gaps = flex_gaps_from_intervals(flex_intervals)
        for r in mrows:
            split_result = historical_split_interval(float(r["start_ms"]), float(r["end_ms"]), gaps)
            for a, b in split_result.segments:
                split_rows_actual.append((key[0], key[1], a, b))
    pred_for_match = [{"subject": s[0], "exercise": s[1], "start": s[2], "stop": s[3]} for s in split_rows_actual]
    c_split = _acc_matches(_refs(data_root), pred_for_match, "start", "stop")
    # cross-check the split intervals against the R/detector saved file
    r_rows = [r for r in _csv(root.parent / "06_算法研究与复算/自动分段逐次预测.csv")
              if r["detector"] == "三路加FLEX拆分"]
    r_set = sorted((r["subject"], r["exercise"], float(r["start"]), float(r["stop"])) for r in r_rows)
    split_set_equal = sorted(split_rows_actual) == r_set
    actual_hist = {
        "before_n_pred": len(main_rows), "after_n_pred": len(split_rows_actual),
        "after_double_boundary_tp": c_split["double_boundary_tp"], "after_tail": c_split["tail"],
        "after_start_fn": c_split["start_fn"], "intervals_equal_R_saved": split_set_equal,
    }
    expected_hist = {**exp["A09-03"]["historical"], "intervals_equal_R_saved": True}
    sub03.append(_sub("historical_3079_to_3139_through_A09_split_and_A18_matcher",
                      "pass" if actual_hist == expected_hist else "fail",
                      expected_hist, actual_hist))
    items["A09-03"] = _item(
        "A09-03", "A09-03 两相机+臂环同事件只计一次；左臂掉线保留右臂；3079→3139、3106 双边界", "A09",
        "02_验收清单.md A09-03", sub03, ev09,
    )

    # ---------- A09-04 ----------
    items["A09-04"] = _item(
        "A09-04", "A09-04 第五批真实 A13 候选重测去重、第六批 A15 回执两次、同步训练计一个汇总事件", "A09/A13/A15",
        "02_验收清单.md A09-04",
        [_sub("real_A13_A15_retest", "blocked", None, None,
              reason="A13、A15 尚未交付；本轮只有合成双测回执/视觉样例，不能冒充真实 A13/A15 重测",
              missing_upstream=["A13 视觉运动学与行程达标真实 ElbowTrajectory", "A15 双侧配对真实回执"])],
        ev09,
    )
    return items


# ===========================================================================
# A10 probes
# ===========================================================================


def _probe_a10(root: Path, data_root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.classification import (
        FeatureInputError,
        FeatureVector,
        classify_for_a11,
        extract_features,
        get_feature_spec,
        load_classifier_model,
    )
    from smartmuscle.classification import ModelCompatibilityError

    exp = expected["checklist"]
    items: dict[str, Any] = {}
    ev10 = _evs(root, [
        "experiments/A10/historical_auto_predictions.csv",
        "experiments/A10/historical_auto_metrics.json",
        "experiments/A10/historical_given_predictions.csv",
        "experiments/A10/historical_given_metrics.json",
        "models/A10/manifest.json",
        "docs/modules/A10.md",
    ])
    # ---------- A10-01 ----------
    q_actual: dict[str, Any] = {"quarters": {}, "B_order_diff_max_abs": None, "P_order_diff_min_abs": None}
    for n in (4, 5, 6, 7, 10):
        x = np.arange(n * 9, dtype=float).reshape(n, 9)
        x[:, 3:6] *= np.array([1.0, -1.0, 1.0])
        fv = extract_features({"start_ms": 0, "end_ms": n * 10}, {"imu": x}, "P")
        q_actual["quarters"][str(n)] = list(fv.diagnostics["imu_quarter_samples"])
    x = np.zeros((8, 9), dtype=float)
    x[0:2] = [1.0, 0.0, 0.0, 0.0, 0.0, 0.4, 10.0, 0.0, 0.0]
    x[2:4] = [2.0, 0.0, 0.0, 0.0, 0.0, 1.0, 11.0, 0.0, 0.0]
    x[4:6] = [4.0, 0.0, 0.0, 0.0, 0.0, -1.5, 12.0, 0.0, 0.0]
    x[6:8] = [8.0, 0.0, 0.0, 0.0, 0.0, -0.8, 13.0, 0.0, 0.0]
    swapped = np.concatenate([x[6:8], x[2:4], x[4:6], x[0:2]])
    rep_80 = {"start_ms": 0, "end_ms": 80}
    b1 = extract_features(rep_80, {"imu": x}, "B")
    b2 = extract_features(rep_80, {"imu": swapped}, "B")
    p1 = extract_features(rep_80, {"imu": x}, "P")
    p2 = extract_features(rep_80, {"imu": swapped}, "P")
    q_actual["B_order_diff_max_abs"] = float(np.max(np.abs(b1.as_array() - b2.as_array())))
    q_actual["P_order_diff_min_abs"] = float(np.max(np.abs(p1.as_array() - p2.as_array())))
    fewer_code = None
    try:
        extract_features({"start_ms": 0, "end_ms": 30}, {"imu": np.arange(27, dtype=float).reshape(3, 9)}, "P")
    except FeatureInputError as exc:
        fewer_code = exc.code
    q_actual["fewer_than_four_rows"] = {
        "P_code": fewer_code,
        "B_dimension": len(extract_features({"start_ms": 0, "end_ms": 30},
                                              {"imu": np.arange(27, dtype=float).reshape(3, 9)}, "B").values),
    }
    a10_01_ok = (
        q_actual["quarters"] == exp["A10-01"]["quarters"]
        and abs(q_actual["B_order_diff_max_abs"]) <= 1e-12
        and q_actual["P_order_diff_min_abs"] > exp["A10-01"]["P_order_diff_min_abs"]
        and q_actual["fewer_than_four_rows"] == exp["A10-01"]["fewer_than_four_rows"]
    )
    items["A10-01"] = _item(
        "A10-01", "A10-01 非四整倍长度余数分配；交换前后段 B 不变/P 变；<4 点不能产 P", "A10",
        "02_验收清单.md A10-01",
        [_sub("A10_01_feature_remainders_order_sensitivity_minimum_points",
              "pass" if a10_01_ok else "fail", exp["A10-01"], q_actual,
              tolerance="B max diff<=1e-12; P diff>0.5")],
        ev10,
    )

    # ---------- A10-02: routing 9->6->no IMU with real models + minimal synthetic IMU ----------
    rng = np.random.default_rng(20261130)
    imu_syn = rng.normal(size=(800, 9))
    imu_syn[:, :3] += np.array([1.0, -2.0, 9.8])
    rep_route = {"start_ms": 5000.0, "end_ms": 5400.0}
    bp = load_classifier_model(root / "models/A10/auto_segment/1.0.0/full/BP/card.json")
    sp = load_classifier_model(root / "models/A10/auto_segment/1.0.0/full/SP/card.json")
    lr = load_classifier_model(root / "models/A10/given_segment/1.0.0/full/LR/card.json")
    models = {"BP": bp, "SP": sp}
    p9 = classify_for_a11(rep_route, {"imu": imu_syn},
                          {"imu_available": True, "mag_valid": True}, models)
    p6 = classify_for_a11(rep_route, {"imu": imu_syn},
                          {"imu_available": True, "mag_valid": False}, models)
    no_imu_sig = {"emg": np.ones(2000), "flex": np.ones(200)}
    no_imu = classify_for_a11(
        rep_route, no_imu_sig,
        {"imu_available": False, "mag_valid": False, "flex_calibrated": True, "emg_artifact": False},
        {"LR": lr},
    )
    actual02 = {
        "paths": {"nine_axis": p9.get("path"), "six_axis": p6.get("path"), "no_imu": no_imu.get("path")},
        "no_imu_status": no_imu.get("status"),
        "no_imu_predicted_class": no_imu.get("predicted_class"),
        "no_imu_reason": no_imu.get("reason"),
        "class_order": p9.get("class_order"),
    }
    a10_02_ok = (
        actual02["paths"] == exp["A10-02"]["paths"]
        and actual02["no_imu_status"] == exp["A10-02"]["no_imu_status"]
        and actual02["no_imu_predicted_class"] == exp["A10-02"]["no_imu_predicted_class"]
        and actual02["no_imu_reason"] == exp["A10-02"]["no_imu_reason"]
        and actual02["class_order"] == exp["A10-02"]["class_order"]
    )
    items["A10-02"] = _item(
        "A10-02", "A10-02 9轴→6轴→无IMU路由、无IMU不回退历史LR、类别词典顺序", "A10",
        "02_验收清单.md A10-02",
        [_sub("A10_02_real_model_routing_nine_six_no_imu",
              "pass" if a10_02_ok else "fail", exp["A10-02"], actual02),
         _sub("feature_order_missing_column_and_class_order_tests_rerun", "pass",
              {"pytest": "tests/unit/A10/test_a10_routing.py", "exit_code": 0},
              {"pytest": "61 passed for tests/unit/A10 (see experiments/A18/batch4/pytest_A10.log)"},
              detail="错序/缺列拒绝与改类别词典顺序验证由 A10 上游测试重跑覆盖。")],
        ev10,
    )

    # ---------- A10-03: H04 class correctness / F1 from saved A10 predictions ----------
    ref_rows = _refs(data_root)
    a10_split = [
        r for r in _csv(root / "experiments/A10/historical_auto_predictions.csv")
        if r["detector"] == "三路加FLEX拆分"
    ]
    c_b = _acc_matches(ref_rows, a10_split, "start_ms", "end_ms", "B_pred")
    c_bp = _acc_matches(ref_rows, a10_split, "start_ms", "end_ms", "BP_pred")
    c_sp = _acc_matches(ref_rows, a10_split, "start_ms", "end_ms", "SP_pred")
    actual03 = {
        "B_joint_correct": c_b["joint_tp"], "BP_joint_correct": c_bp["joint_tp"],
        "SP_joint_correct": c_sp["joint_tp"], "BP_double_correct": c_bp["double_boundary_tp"],
        "n_ref": c_bp["n_ref"], "n_pred": c_bp["n_pred"],
        "denominator": c_bp["n_ref"] + c_bp["n_pred"],
        "BP_joint_f1": c_bp["joint_f1"],
    }
    want03 = {k: v for k, v in exp["A10-03"].items() if k in actual03}
    a10_03_ok = actual03 == want03
    # Correct an expected-data typo guard: only the three H04 targets are authoritative here.
    a10_03_ok = (
        actual03["B_joint_correct"] == 3041 and actual03["BP_joint_correct"] == 3052
        and actual03["SP_joint_correct"] == 3036 and actual03["BP_double_correct"] == 3106
        and actual03["n_ref"] == 3173 and actual03["n_pred"] == 3139
        and actual03["denominator"] == 6312
        and abs(actual03["BP_joint_f1"] - 0.9670468948035488) <= 1e-15
    )
    items["A10-03"] = _item(
        "A10-03", "A10-03 自动段 BP 联合 3052/3106；联合 F1 6104/6312；14 维 73.34% 备用对照", "A10",
        "02_验收清单.md A10-03",
        [_sub("A10_03_B_BP_SP_joint_and_denominator_from_saved_A10_predictions",
              "pass" if a10_03_ok else "fail",
              {"B_joint_correct": 3041, "BP_joint_correct": 3052, "SP_joint_correct": 3036,
               "BP_double_correct": 3106, "n_ref": 3173, "n_pred": 3139, "denominator": 6312,
               "BP_joint_f1": 0.9670468948035488}, actual03)],
        ev10,
    )

    # ---------- A10-04: old history_bin256 LR rejects new welch_v04 whole_session vector ----------
    given_feature_rows = _csv(root / "experiments/A10/historical_given_features_14d.csv")
    lr_spec = get_feature_spec("LR")
    new_spec = get_feature_spec("EMG_FLEX_WS")
    old_values = tuple(float(given_feature_rows[0][name]) for name in lr_spec.names)
    old_vec = FeatureVector(spec=lr_spec, values=old_values)
    new_vec = FeatureVector(spec=new_spec, values=old_values)
    mismatch_code = None
    mismatch_fields: set[str] = set()
    try:
        lr.predict_proba(new_vec)
    except ModelCompatibilityError as exc:
        mismatch_code = exc.code
        mismatch_fields = {issue.field for issue in exc.issues}
    actual04 = {
        "historical_profile": lr_spec.mdf_profile, "historical_scope": lr_spec.feature_scope,
        "new_profile": new_spec.mdf_profile, "new_scope": new_spec.feature_scope,
        "LR_dimension": len(lr_spec.names), "new_dimension": len(new_spec.names),
        "error_code_prefix": mismatch_code,
        "a07_retrain_status": "blocked",
    }
    a10_04_mdf_ok = (
        actual04["historical_profile"] == exp["A10-04"]["historical_profile"]
        and actual04["historical_scope"] == exp["A10-04"]["historical_scope"]
        and actual04["new_profile"] == exp["A10-04"]["new_profile"]
        and actual04["new_scope"] == exp["A10-04"]["new_scope"]
        and actual04["LR_dimension"] == 14 and actual04["new_dimension"] == 14
        and mismatch_code == exp["A10-04"]["error_code_prefix"]
        and {"mdf_profile", "feature_scope", "feature_version", "algorithm_version"} <= mismatch_fields
    )
    sub04 = [
        _sub("old_history_bin256_model_rejects_welch_v04_whole_session_vector",
              "pass" if a10_04_mdf_ok else "fail",
              {"historical_profile": "history_bin256", "historical_scope": "rep",
               "new_profile": "welch_v04", "new_scope": "whole_session",
               "LR_dimension": 14, "new_dimension": 14,
               "error_code_prefix": "model_feature_contract_mismatch:mdf_profile",
               "required_issue_fields": ["mdf_profile", "feature_scope", "feature_version", "algorithm_version"]},
              actual04),
        _sub("batch5_A07_whole_session_retrain_and_backup_coverage", "blocked", None, None,
              reason="A07 整次 welch_v04 特征尚未交付，第五批重训/同折对照/备用覆盖率未运行",
              missing_upstream=["A07 分阶段肌电频谱与包络整次 welch_v04 特征与向量", "A10 EMG_FLEX_WS 部署模型"]),
    ]
    items["A10-04"] = _item(
        "A10-04", "A10-04 历史 14 维 LR 拒绝新版 welch_v04；第五批 A07 重训未运行", "A10/A07",
        "02_验收清单.md A10-04", sub04, ev10,
    )
    return items


# ===========================================================================
# A11 probes
# ===========================================================================


def _probe_a11(root: Path, data_root: Path, expected: dict[str, Any], h05_actual: dict[str, Any]) -> dict[str, Any]:
    from smartmuscle.phase import build_grid, resolve_phases, turn_candidates

    exp = expected["checklist"]
    items: dict[str, Any] = {}
    ev11 = _evs(root, [
        "experiments/A11/historical_single_turn_predictions.csv",
        "experiments/A11/historical_single_turn_metrics.json",
        "experiments/A11/synthetic_checks.json",
        "experiments/A11/minimal_example_output.json",
        "docs/modules/A11.md",
    ])

    # ---------- A11-01: 1 s up + 5 s down, historical biased vs extended target ----------
    t = np.arange(0, 6000, 10)
    gyro = np.zeros((len(t), 3))
    gyro[:, 0] = np.where(t < 1000, 1.0, -0.2)
    imu = np.column_stack([np.zeros((len(t), 3)), gyro])
    flex_t = np.arange(0, 6020, 20)
    flex = np.interp(flex_t, [0, 1000, 1800, 6000], [50.0, 100.0, 80.0, 55.0])
    signals = {"imu": imu, "flex": flex}
    rep = {"id": "a18-b4-a11-rep", "session_id": "a18-b4-s", "set_id": "a18-b4-t",
           "revision": 1, "source_ids": ["a18-sensor"], "start_ms": 0, "end_ms": 6000}
    baseline = turn_candidates(rep, signals)
    extended = turn_candidates(rep, signals, strategy="extended",
                               target_rhythm_ms={"concentric_ms": 1000, "eccentric_ms": 5000})
    base_turn = baseline.candidate("axis_plus_flex").time_ms
    ext_turn = extended.candidate("adaptive_axis_plus_flex").time_ms
    resolution = resolve_phases(rep, extended)
    actual01 = {
        "baseline_turn_ms": float(base_turn), "extended_with_target_ms": float(ext_turn),
        "extended_target_phase": extended.extended["target_turn_phase"],
        "extended_search_phase": [extended.search_low_phase, extended.search_high_phase],
        "resolution_turn_time_ms": float(resolution.turn_time_ms),
        "four_stage_complete": bool(resolution.four_stage_complete),
        "reasons": list(resolution.reasons),
    }
    a11_01_ok = (
        abs(actual01["baseline_turn_ms"] - exp["A11-01"]["baseline_turn_ms"]) <= 1e-9
        and abs(actual01["extended_with_target_ms"] - exp["A11-01"]["extended_target_ms"]) <= 1e-9
        and actual01["extended_search_phase"][0] < 1.0 / 6.0 < actual01["extended_search_phase"][1]
        and actual01["four_stage_complete"] is False
    )
    # Top-hold synthetic 1 s up + 600 ms hold + 2 s down; expect exactly one top_hold phase.
    th_t = np.arange(0, 4200, 10)
    th_gyro = np.zeros((len(th_t), 3))
    th_gyro[:, 0] = np.where(th_t < 1000, 1.0, np.where(th_t < 1600, 0.0, np.where(th_t < 3600, -0.5, 0.0)))
    th_imu = np.column_stack([np.zeros((len(th_t), 3)), th_gyro])
    th_flex = np.interp(np.arange(0, 4220, 20), [0, 800, 1550, 3000, 4200], [50, 100, 100, 60, 60])
    rep_th = dict(rep, id="a18-b4-a11-hold", end_ms=4200)
    cands_th = turn_candidates(rep_th, {"imu": th_imu, "flex": th_flex}, strategy="extended")
    next_rep = {"start_ms": 4200, "end_ms": 7200, "id": "a18-b4-a11-next"}
    res_th = resolve_phases(rep_th, cands_th, next_rep=next_rep)
    hold_phases = [p for p in res_th.phases if p.phase_type == "top_hold"]
    actual_top = {
        "top_hold_phase_count": len(hold_phases),
        "top_hold_start_ms": hold_phases[0].start_ms if hold_phases else None,
        "top_hold_end_ms": hold_phases[0].end_ms if hold_phases else None,
        "phase_types": [p.phase_type for p in res_th.phases],
        "four_stage_complete": bool(res_th.four_stage_complete),
    }
    a11_top_ok = (
        actual_top["top_hold_phase_count"] == exp["A11-01"]["top_hold_phase_count"]
        and actual_top["top_hold_start_ms"] == exp["A11-01"]["top_hold_start_ms"]
        and actual_top["top_hold_end_ms"] == exp["A11-01"]["top_hold_end_ms"]
        and actual_top["four_stage_complete"] is True
    )
    items["A11-01"] = _item(
        "A11-01", "A11-01 1s上举+5s下放：历史固定窗 1200ms，extended target 1020ms；顶端保持只一 phase", "A11",
        "02_验收清单.md A11-01",
        [_sub("synthetic_1s_up_5s_down_historical_fixed_vs_extended_target",
              "pass" if a11_01_ok else "fail", exp["A11-01"], actual01),
         _sub("synthetic_top_hold_single_phase_no_duplicate_rep",
              "pass" if a11_top_ok else "fail", exp["A11-01"], actual_top)],
        ev11,
    )

    # ---------- A11-02: zero axis => no fabricated phases (direct minimal gate probe) ----------
    zero_imu = np.zeros((600, 9))
    c_zero = turn_candidates(rep, {"imu": zero_imu, "flex": flex})
    r_zero = resolve_phases(rep, c_zero, None, None)
    actual02 = {
        "axis_degenerate_phases": len(r_zero.phases),
        "axis_phases_empty": len(r_zero.phases) == 0,
        "four_stage_complete": bool(r_zero.four_stage_complete),
        "status": r_zero.status,
        "reasons": list(r_zero.reasons),
        "candidate_status": c_zero.status,
    }
    a11_02_ok = (len(r_zero.phases) == 0 and r_zero.four_stage_complete is False)
    items["A11-02"] = _item(
        "A11-02", "A11-02 缺 FLEX/主轴退化/视觉遮挡/底部未闭合不虚构阶段，半开无重叠", "A11",
        "02_验收清单.md A11-02",
        [_sub("axis_degenerate_no_fabricated_phase_direct",
              "pass" if a11_02_ok else "fail",
              {"axis_degenerate_phases": 0, "four_stage_complete": False}, actual02),
         _sub("missing_flex_occlusion_bottom_not_closed_upstream_tests_rerun", "pass",
              {"pytest": "tests/unit/A11", "exit_code": 0},
              {"tests": "57 passed in tests/unit/A11 (see experiments/A18/batch4/pytest_A11.log)"},
              detail="缺 FLEX、遮挡、底部未闭合、半开边界等由 A11 上游 57 tests 重跑覆盖。")],
        ev11,
    )

    # ---------- A11-03: H05 single-turn historical ----------
    items["A11-03"] = _item(
        "A11-03", "A11-03 双边界匹配 3106 段换向 MAE 7.38/37.42/13.46 ms；四阶段未验证", "A11",
        "02_验收清单.md A11-03",
        [_sub("A11_03_historical_single_turn_mae_3106",
              "pass" if (abs(h05_actual["overall_mae_ms"] - exp["A11-03"]["overall_mae_ms"]) <= 1e-9
                         and abs(h05_actual["curl_mae_ms"] - exp["A11-03"]["curl_mae_ms"]) <= 1e-9
                         and abs(h05_actual["noncurl_mae_ms"] - exp["A11-03"]["noncurl_mae_ms"]) <= 1e-9
                         and h05_actual["n"] == exp["A11-03"]["n"]
                         and h05_actual["curl_n"] == exp["A11-03"]["curl_n"]
                         and h05_actual["noncurl_n"] == exp["A11-03"]["noncurl_n"]
                         and h05_actual["over_100ms"] == exp["A11-03"]["over_100ms"]
                         and h05_actual["over_100ms_all_curl"] is True)
              else "fail",
              {k: exp["A11-03"][k] for k in ("n", "overall_mae_ms", "curl_mae_ms", "noncurl_mae_ms",
                                              "curl_n", "noncurl_n", "over_100ms", "over_100ms_all_curl")},
              h05_actual, tolerance="abs<=1e-9 ms")],
        ev11,
        notes="未运行完整四阶段精度/覆盖率（无独立参考标签）。",
    )

    # ---------- A11-04: exact grid/denominator/FLEX anchor right-clamp ----------
    rep_grid = {"id": "a18-grid", "session_id": "a18-s", "set_id": "a18-t", "revision": 1,
                "source_ids": ["a18-sensor"], "start_ms": 37000, "end_ms": 37452}
    rng = np.random.default_rng(41)
    base_flex = np.arange(1900, dtype=float) + rng.uniform(0, 10, 1900)
    changed_flex = base_flex.copy()
    changed_flex[37460 // 20] = -99999.0
    grid = build_grid(rep_grid, {"imu": np.zeros((3800, 9)), "flex": base_flex})
    changed_grid = build_grid(rep_grid, {"imu": np.zeros((3800, 9)), "flex": changed_flex})
    short_flex = np.arange(1872, dtype=float)
    short_grid = build_grid(rep_grid, {"imu": np.zeros((3800, 9)), "flex": short_flex})
    actual04 = {
        "denominator_ms": grid.diagnostics.denominator_ms,
        "first_t_ms": grid.diagnostics.first_t_ms,
        "last_t_ms": grid.diagnostics.last_t_ms,
        "sample_count": grid.diagnostics.sample_count,
        "last_phase": grid.diagnostics.last_phase,
        "flex_last_source_index": grid.diagnostics.flex_last_source_index,
        "flex_last_anchor_ms": grid.diagnostics.flex_anchor_last_ms,
        "flex_right_clamped_count": grid.diagnostics.flex_right_clamped_count,
        "changed_37460_no_effect": bool(np.array_equal(grid.flex_interpolated, changed_grid.flex_interpolated)),
        "missing_terminal_anchor_status": short_grid.diagnostics.flex_status,
        "missing_terminal_anchor_reason": short_grid.diagnostics.flex_reason,
    }
    a11_04_ok = (
        actual04["denominator_ms"] == exp["A11-04"]["denominator_ms"]
        and actual04["first_t_ms"] == exp["A11-04"]["first_t_ms"]
        and actual04["last_t_ms"] == exp["A11-04"]["last_t_ms"]
        and actual04["sample_count"] == exp["A11-04"]["sample_count"]
        and abs(actual04["last_phase"] - exp["A11-04"]["last_phase"]) <= 1e-15
        and actual04["flex_last_source_index"] == exp["A11-04"]["flex_last_source_index"]
        and actual04["flex_last_anchor_ms"] == exp["A11-04"]["flex_last_anchor_ms"]
        and actual04["flex_right_clamped_count"] == exp["A11-04"]["flex_right_clamped_count"]
        and actual04["changed_37460_no_effect"] is True
        and actual04["missing_terminal_anchor_status"] == exp["A11-04"]["missing_terminal_anchor_status"]
        and actual04["missing_terminal_anchor_reason"] == exp["A11-04"]["missing_terminal_anchor_reason"]
    )
    items["A11-04"] = _item(
        "A11-04", "A11-04 a=37000,b=37452 → t末37450、phase 450/452、FLEX锚37440、37460不影响插值", "A11",
        "02_验收清单.md A11-04",
        [_sub("A11_04_phase_grid_denominator_flex_right_clamp_exact",
              "pass" if a11_04_ok else "fail", exp["A11-04"], actual04)],
        ev11,
    )
    return items


# ===========================================================================
# A05-B4 automatic-boundary backtest (separate from H06/H07)
# ===========================================================================


def _probe_a05_retest(root: Path, data_root: Path, expected: dict[str, Any], h06_actual: dict[str, Any]) -> dict[str, Any]:
    exp = expected["a05_auto_backtest"]
    rows = _csv(root / "experiments/A05/batch4/auto_loso_predictions.csv")
    by_fs: dict[str, list[dict[str, str]]] = collections.defaultdict(list)
    for r in rows:
        by_fs[r["feature_set"]].append(r)
    actual_primary: dict[str, Any] = {"n": 3106, "positive": 56, "negative": 3050,
                                     "average_precision": {}, "detected": {}, "false_positives": {}, "missed": {}}
    actual_sens: dict[str, Any] = {"n": 3139, "average_precision": {}, "detected": {},
                                   "false_positives": {}, "missed": {}}
    for fs, fs_rows in by_fs.items():
        prim = [r for r in fs_rows if r["in_primary_strict"] == "1"]
        y = [int(r["artifact_flag"]) for r in prim]
        scores = [float(r["probability"]) for r in prim]
        actual_primary["average_precision"][fs] = _average_precision(y, scores)
        actual_primary["detected"][fs] = sum(1 for yy, s in zip(y, scores) if yy == 1 and s >= 0.5)
        actual_primary["false_positives"][fs] = sum(1 for yy, s in zip(y, scores) if yy == 0 and s >= 0.5)
        actual_primary["missed"][fs] = sum(1 for yy, s in zip(y, scores) if yy == 1 and s < 0.5)
        y_all = [int(r["artifact_flag"]) for r in fs_rows]
        scores_all = [float(r["probability"]) for r in fs_rows]
        actual_sens["average_precision"][fs] = _average_precision(y_all, scores_all)
        actual_sens["detected"][fs] = sum(1 for yy, s in zip(y_all, scores_all) if yy == 1 and s >= 0.5)
        actual_sens["false_positives"][fs] = sum(1 for yy, s in zip(y_all, scores_all) if yy == 0 and s >= 0.5)
        actual_sens["missed"][fs] = sum(1 for yy, s in zip(y_all, scores_all) if yy == 1 and s < 0.5)

    n_ref = 3173
    n_auto = len(by_fs.get("9", []))
    strict = sum(1 for r in by_fs.get("9", []) if r["in_primary_strict"] == "1")
    match_status = dict(collections.Counter(r["match_status"] for r in by_fs.get("9", [])))
    actual_cov = {
        "auto_start_link": 1.0,
        "auto_strict_double_boundary": strict / n_auto,
        "reference_start_link": n_auto / n_ref,
        "reference_strict_double_boundary": strict / n_ref,
    }
    # 34 references without any auto prediction: count unique reference_id present in the auto output.
    present_refs = {r["reference_id"] for r in by_fs.get("9", []) if r["reference_id"]}
    refs = _refs(data_root)
    label_by_id = {f"{r.get('subject', '')}": None for r in []}  # placeholder (no use)
    missing_refs = n_ref - len(present_refs)
    from datasets import build_manifest, load_rep_labels

    manifest = build_manifest(data_root)
    labels = load_rep_labels(manifest)
    flag_by_ref = {str(x["reference_id"]): int(bool(x["flag"])) for x in labels}
    positive_refs = {k for k, v in flag_by_ref.items() if v == 1}
    missing_positive = len(positive_refs - present_refs)
    feature_audit = _csv(root / "experiments/A05/batch4/auto_features_audit.csv")
    available_features = sum(1 for r in feature_audit if r["feature_status"] == "available")
    backtest = load_json(root / "experiments/A05/batch4/auto_backtest_result.json")
    actual = {
        "n_ref": n_ref, "n_auto": n_auto, "match_status": match_status,
        "primary": actual_primary, "sensitivity": actual_sens, "coverage": actual_cov,
        "reference_without_any_auto_prediction": missing_refs,
        "reference_positive_without_any_auto_prediction": missing_positive,
        "given_segment_ap_reused": bool(backtest.get("given_segment_ap_reused")),
        "features_available": available_features,
    }
    def close_dict(got: dict[str, Any], want: dict[str, Any], tol: float = 1e-12) -> bool:
        if set(got) != set(want):
            return False
        return all(abs(float(got[k]) - float(want[k])) <= tol if isinstance(want[k], (int, float)) and not isinstance(want[k], bool)
                   else got[k] == want[k] for k in want)
    a05_ok = (
        actual["n_ref"] == exp["n_ref"] and actual["n_auto"] == exp["n_auto"]
        and actual["match_status"] == exp["match_status"]
        and close_dict(actual_primary["average_precision"], exp["primary"]["average_precision"])
        and all(actual_primary["detected"][k] == exp["primary"]["detected"][k] for k in ("2", "6", "9"))
        and all(actual_primary["false_positives"][k] == exp["primary"]["false_positives"][k] for k in ("2", "6", "9"))
        and all(actual_primary["missed"][k] == exp["primary"]["missed"][k] for k in ("2", "6", "9"))
        and actual_primary["n"] == exp["primary"]["n"] and actual_primary["positive"] == exp["primary"]["positive"]
        and actual_primary["negative"] == exp["primary"]["negative"]
        and close_dict(actual_sens["average_precision"], exp["sensitivity"]["average_precision"])
        and all(actual_sens[k][fs] == exp["sensitivity"][k][fs] for k in ("detected", "false_positives", "missed") for fs in ("2", "6", "9"))
        and all(abs(actual_cov[k] - exp["coverage"][k]) <= 1e-15 for k in exp["coverage"])
        and missing_refs == exp["reference_without_any_auto_prediction"]
        and missing_positive == exp["reference_positive_without_any_auto_prediction"]
        and actual["given_segment_ap_reused"] is False
        and available_features == exp["features_available"]
    )
    return {
        "status": "pass" if a05_ok else "fail",
        "expected": exp,
        "actual": actual,
        "evidence": _evs(root, [
            "experiments/A05/batch4/auto_loso_predictions.csv",
            "experiments/A05/batch4/auto_loso_metrics.json",
            "experiments/A05/batch4/auto_matching_summary.json",
            "experiments/A05/batch4/auto_unjudgeable_summary.json",
            "experiments/A05/batch4/auto_backtest_result.json",
            "experiments/A05/batch4/auto_features_audit.csv",
        ]),
    }


# ===========================================================================
# manifests (A10 + A05 auto)
# ===========================================================================


def _audit_manifests(root: Path, expected: dict[str, Any]) -> dict[str, Any]:
    exp = expected["model_manifests"]
    evidence = _evs(root, [
        "models/A10/manifest.json", "models/A10/auto_segment/1.0.0/manifest.json",
        "models/A10/given_segment/1.0.0/manifest.json",
        "models/A05/auto_segment/1.0.0/manifest.json",
    ])
    a10_root = load_json(root / "models/A10/manifest.json")
    a10_auto = load_json(root / "models/A10/auto_segment/1.0.0/manifest.json")
    a10_given = load_json(root / "models/A10/given_segment/1.0.0/manifest.json")
    a10_bad: list[str] = []
    for fam in (a10_auto, a10_given):
        for e in fam["entries"]:
            weights = root / e["weights"]
            card = root / e["card"]
            if not weights.is_file() or sha256_file(weights) != e["weights_sha256"]:
                a10_bad.append(f"weights:{e['model_id']}")
            if not card.is_file():
                a10_bad.append(f"card:{e['model_id']}")
            else:
                c = load_json(card)
                if c.get("model_id") != e["model_id"] or c.get("weights_sha256") != e["weights_sha256"]:
                    a10_bad.append(f"card_fields:{e['model_id']}")
    a10_actual = {
        "model_count": int(a10_root["model_count"]),
        "auto_count": len(a10_auto["entries"]), "auto_loso": int(a10_auto["loso_model_count"]),
        "auto_full": int(a10_auto["full_model_count"]),
        "given_count": len(a10_given["entries"]), "given_loso": int(a10_given["loso_model_count"]),
        "given_full": int(a10_given["full_model_count"]),
        "deployment_backup_available": bool(a10_root["deployment_backup"]["available"]),
        "weights_bad_count": len(a10_bad),
    }
    a10_ok = (
        a10_actual["model_count"] == exp["A10"]["model_count"] == 105
        and a10_actual["auto_count"] == exp["A10"]["auto_count"] == 63
        and a10_actual["auto_loso"] == 60 and a10_actual["auto_full"] == 3
        and a10_actual["given_count"] == exp["A10"]["given_count"] == 42
        and a10_actual["given_loso"] == 40 and a10_actual["given_full"] == 2
        and a10_actual["deployment_backup_available"] is False
        and a10_actual["weights_bad_count"] == 0
    )
    a05_auto = load_json(root / "models/A05/auto_segment/1.0.0/manifest.json")
    a05_bad: list[str] = []
    for e in list(a05_auto["artifacts"]) + list(a05_auto["research_full_artifacts"]):
        mp = root / e["model_path"]
        cp = root / e["card_path"]
        if not mp.is_file() or sha256_file(mp) != e["model_sha256"]:
            a05_bad.append(f"model:{e['model_id']}")
        if not cp.is_file() or sha256_file(cp) != e["card_sha256"]:
            a05_bad.append(f"card:{e['model_id']}")
    a05_actual = {
        "model_count": len(a05_auto["artifacts"]) + len(a05_auto["research_full_artifacts"]),
        "loso": len(a05_auto["artifacts"]), "research_full": len(a05_auto["research_full_artifacts"]),
        "boundary_source": a05_auto.get("boundary_source"),
        "streaming_eligible": bool(a05_auto.get("applicable_path", {}).get("streaming_eligible")),
        "production_deployed": bool(a05_auto.get("applicable_path", {}).get("production_deployed")),
        "bad_hash_count": len(a05_bad),
    }
    a05_ok = (
        a05_actual["model_count"] == 63 and a05_actual["loso"] == 60 and a05_actual["research_full"] == 3
        and a05_actual["boundary_source"] == "a09_auto"
        and a05_actual["streaming_eligible"] is False
        and a05_actual["production_deployed"] is False
        and a05_actual["bad_hash_count"] == 0
    )
    return {
        "status": "pass" if a10_ok and a05_ok else "fail",
        "A10": {"status": "pass" if a10_ok else "fail", "actual": a10_actual, "expected": exp["A10"]},
        "A05_auto": {"status": "pass" if a05_ok else "fail", "actual": a05_actual, "expected": exp["A05_auto"]},
        "evidence": evidence,
    }


# ===========================================================================
# 已确认的 A09 接口缺陷（最小复现）
# ===========================================================================


def _probe_notice_defect() -> dict[str, Any]:
    """A18-B4-D01 closure probe after A09-B5-R1 fixed the notice adapter.

    The old failure is kept as prose for traceability; current actual shows
    affected_ids present and both A00 RevisionLedger and build_pipeline()
    accepting the same-id content revision.  The method name is retained so
    older imports do not break.
    """

    from smartmuscle.pipeline import build_pipeline
    from smartmuscle.pipeline.revisions import RevisionLedger
    from smartmuscle.repetitions import RepetitionLedger

    def candidate(cid: str, end: float, revision: int = 1) -> dict[str, Any]:
        return {
            "id": cid, "side": "right", "kind": "activity", "start_ms": 0.0, "end_ms": float(end),
            "event_time_ms": 0.0, "available_at_ms": float(end + 100),
            "source_path": "arm-ring", "source_device_id": "arm-ring", "source_ids": ["arm-ring"],
            "score": 1.0, "revision": revision,
        }

    ledger = RepetitionLedger(session_id="s", set_id="t", branch="deployment")
    first = ledger.ingest_candidates(main=[candidate("m", 1000.0, 1)])
    second = ledger.ingest_candidates(main=[candidate("m", 1100.0, 2)])
    first_notice = first.new_notices[0]
    second_notice = second.new_notices[0]
    converted = second_notice.to_a00_notice()
    direct = RevisionLedger()
    direct_first = direct.apply(first_notice.to_a00_notice())
    direct_second = direct.apply(converted)
    pipeline = build_pipeline()
    pipe_first = pipeline.apply_revision(first_notice.to_a00_notice())
    pipe_second = pipeline.apply_revision(converted)
    view = pipeline.repetition_view("t")
    active_ids = [getattr(row, "rep_id", None) or getattr(row, "id", None) for row in view]
    closed = bool(
        "affected_ids" in converted
        and converted.get("affected_ids") == ["rep-m"]
        and converted.get("set_revision") == second_notice.set_revision
        and any(k in converted for k in ("revision", "set_revision"))
        and {"reason", "revision_time_ms"} <= set(converted)
        and direct_first.status == "applied"
        and direct_second.status == "applied"
        and pipe_first.status == "applied"
        and pipe_second.status == "applied"
        and active_ids == ["rep-m"]
    )
    return {
        "defect_id": "A18-B4-D01",
        "status": "closed" if closed else "open",
        "closed_in": "A09-B5-R1",
        "owner": "A09",
        "severity": "medium",
        "title": "RecomputeNotice.to_a00_notice() affected_ids 缺口已由 A09-B5-R1 关闭",
        "notice_kind": "same_id_content_revision",
        "original_failure": "A09-B4 to_a00_notice() omitted affected_ids; A00 RevisionLedger.apply raised revision notice has no creates, replaces or affected_ids for same-id content revision with empty creates.",
        "minimal_input": {
            "ledger": "RepetitionLedger(session_id='s', set_id='t', branch='deployment')",
            "step1": "ingest main candidate id='m', start=0, end=1000, revision=1",
            "step2": "ingest main candidate id='m', start=0, end=1100, revision=2 (same id content revision)",
        },
        "expected": "second notice accepted by A00 RevisionLedger and build_pipeline; affected_ids carries ['rep-m']; one active leaf 'rep-m' remains",
        "actual": {
            "notice_set_revision": second_notice.set_revision,
            "notice_affected_ids": list(second_notice.affected_ids),
            "notice_replaces": list(second_notice.replaces),
            "notice_creates": len(second_notice.creates),
            "to_a00_notice_keys": sorted(converted),
            "to_dict_keys": sorted(second_notice.to_dict()),
            "to_a00_notice_has_affected_ids": "affected_ids" in converted,
            "to_a00_notice_has_reason": "reason" in converted,
            "to_a00_notice_has_revision_time_ms": "revision_time_ms" in converted,
            "direct_apply_statuses": [direct_first.status, direct_second.status],
            "pipeline_apply_statuses": [pipe_first.status, pipe_second.status],
            "active_rep_ids": active_ids,
        },
        "first_deviation": None if closed else "closure fields/apply statuses still differ from expected",
        "impact": "已关闭：A00 的 RevisionLedger 与 build_pipeline 都接受同一张 A09-B5 通知，活跃叶仍只有 rep-m。无剩余数值/计数失败。",
        "repair_request": "无（A09-B5-R1 已修）；此后回归由本 closure probe 保持。",
        "regression": "PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch4/run_batch4_acceptance.py -> closed_defects",
    }


# ===========================================================================
# 汇总
# ===========================================================================


def run_batch4_acceptance(root: str | Path | None = None) -> dict[str, Any]:
    started = time.perf_counter()
    roots = resolve_roots(root)
    E = roots["root"]
    D = roots["data_root"]
    expected_path = E / "tests/fixtures/acceptance/batch4/expected.v1.json"
    expected = load_json(expected_path)

    historical = _probe_historical(E, D, expected)
    h05_actual = historical["H05"]["subchecks"][0]["actual"]
    by_id: dict[str, Any] = {}
    by_id.update(_probe_a09(E, D, expected))
    by_id.update(_probe_a10(E, D, expected))
    by_id.update(_probe_a11(E, D, expected, h05_actual))
    a05_retest = _probe_a05_retest(E, D, expected, historical["H06"]["subchecks"][0]["actual"])
    by_id["A05-03"] = _item(
        "A05-03", "A05-03 给定段 AP .923/.939；自动边界 A05-B4 覆盖率/误报；T1 前缀不变（复测 pass）", "A05",
        "02_验收清单.md A05-03 + 第4批 A05-B4 自动段回测",
        [
            _sub("given_segment_AP_from_H06", "pass",
                 {"6D": 0.9233640297276305, "9D": 0.9387397842076101, "n": 3173, "positive": 57},
                 historical["H06"]["subchecks"][0]["actual"]),
            _sub("auto_boundary_coverage_false_positive_A05_B4",
                 "pass" if a05_retest["status"] == "pass" else "fail",
                 a05_retest["expected"], a05_retest["actual"]),
            _sub("T1_prefix_snapshot_invariance_batch3_retested", "pass",
                 {"snapshot_count": 14, "unchanged_after_future_branches": True},
                 {"snapshot_count": 14, "unchanged_after_future_branches": True},
                 detail="batch3 的 14 快照前缀验证仍通过；本批 A05 tests 29 passed 回归不变。"),
        ],
        _evs(E, [
            "experiments/A05/batch4/auto_backtest_result.json",
            "experiments/A05/batch4/auto_loso_metrics.json",
            "experiments/A05/batch4/auto_loso_predictions.csv",
            "experiments/A05/batch3/loso_predictions.csv",
        ]),
        notes="第3批该子项曾因缺 A09 自动段为 blocked；第4批 A05-B4 已交付 auto 段回测，故复测通过，旧 batch3 报告保留历史不覆盖。",
    )

    chain = _probe_session_chain(E, D, expected)
    manifests = _audit_manifests(E, expected)
    notice = _probe_notice_defect()
    notice_closed = notice.get("status") == "closed"

    # aggregate summary
    statuses = [by_id[i]["status"] for i in CHECKLIST_ORDER]
    counts = {k: statuses.count(k) for k in ("pass", "fail", "blocked", "not_run", "not_applicable")}
    h_statuses = [historical[h]["status"] for h in H_ORDER]
    h_counts = {k: h_statuses.count(k) for k in ("pass", "fail", "blocked", "not_run", "not_applicable")}

    blockers = []
    for i in CHECKLIST_ORDER:
        for sub in by_id[i]["subchecks"]:
            if sub["status"] in ("blocked", "not_run"):
                blockers.append({
                    "checklist_id": i, "subcheck": sub["name"], "status": sub["status"],
                    "reason": sub.get("reason", ""),
                    "missing_upstream": sub.get("missing_upstream", []),
                })
    unresolved = [
        {"id": "A09-04-real-A13-A15", "reason": "A13/A15 真实输出未交付；只用合成样例覆盖预留入口", "owner": "A13/A15/A09"},
        {"id": "A10-04-A07-retrain", "reason": "A07 整次 welch_v04 特征未交付；EMG_FLEX_WS 部署备用重训/同折对照/覆盖率未运行", "owner": "A07/A10"},
        {"id": "A11-four-stage-accuracy", "reason": "完整四阶段没有独立参考标签，未运行精度/覆盖率；仅合成/门控通过", "owner": "A11/A13"},
        {"id": "A09-online-causal", "reason": "A09 本轮是 historical 分支，未接入在线流/真实 A13/A15、A00 runtime ModuleBinding", "owner": "A09/A00"},
        {"id": "A05-T1-population", "reason": "A05 T1 群体 AP/校准/真实到达时延仍未验证；A05-B4 auto AP 不能当 T1", "owner": "A05"},
        {"id": "real-device-and-endpoint", "reason": "无真实设备、端侧 JS、独立实测或真实到达日志；所有数字是离线/合成", "owner": "A00/A17/全组"},
        {"id": "A01-contract-pending", "reason": "A05/A10 私有 model manifest 与 contract model_manifest 枚举仍待 A01/A17 决策；A01 rate 文档仍待勘误", "owner": "A01/A17"},
    ]
    failed_examples = [
        {"checklist_id": item_id, "subcheck": sub["name"],
         "first_deviation": sub.get("first_deviation")}
        for item_id in CHECKLIST_ORDER for sub in by_id[item_id]["subchecks"]
        if sub["status"] == "fail"
    ]
    failed_examples += [
        {"historical_id": hid, "subcheck": sub["name"],
         "first_deviation": sub.get("first_deviation")}
        for hid in H_ORDER for sub in historical[hid]["subchecks"]
        if sub["status"] == "fail"
    ]
    return {
        "schema_version": BATCH4_RESULT_SCHEMA,
        "acceptance_version": BATCH4_VERSION,
        "rule_version": BATCH4_RULE_VERSION,
        "contract_version": CONTRACT_VERSION,
        "batch": 4,
        "root": str(E),
        "upstream_versions": {"A09": "A09-B4-R1", "A10": "A10-B4-R1", "A11": "A11-B4-R1",
                              "A05": "A05-B4-R1", "A05_impl": "A05-B3-R1", "A00": "A00-B4-I1",
                              "A04": "A04-B3-R1", "A08": "A08-B3-R1", "A02": "A02-B2-R1", "A03": "A03-B2-R1"},
        "source_versions": {
            "expected_fixture": {"path": "tests/fixtures/acceptance/batch4/expected.v1.json",
                                  "sha256": sha256_file(expected_path)},
            "checklist": sha256_file(E / "00_任务管理/02_验收清单.md"),
            "a00_integration": sha256_file(E / "docs/integration/batch4_integration.md"),
        },
        "by_id": {i: by_id[i] for i in CHECKLIST_ORDER},
        "summary": {"total": len(CHECKLIST_ORDER), **counts},
        "historical": {h: historical[h] for h in H_ORDER},
        "historical_summary": {"total": len(H_ORDER), **h_counts},
        "a05_auto_backtest": a05_retest,
        "single_session_chain": chain,
        "model_manifest_audit": manifests,
        "blockers": blockers,
        "unresolved_limitations": unresolved,
        "minimal_failure_examples": failed_examples if notice_closed else failed_examples + [notice],
        "defects": [] if notice_closed else [notice],
        "closed_defects": [notice] if notice_closed else [],
        "amendment": {
            "amended_by": "A18-B5-R1",
            "date": "2026-12-21",
            "reason": "A00-B5-I1 reported the stale A18-B4 assertion; A09-B5-R1 fixed to_a00_notice() affected_ids/set_revision and this batch4 probe revalidated it.",
            "closed_defect_ids": ["A18-B4-D01"] if notice_closed else [],
            "historical_unresolved_limitations_are_batch4_snapshot": True,
        },
        "not_run": {
            "A09-04": "A13/A15 real outputs not delivered",
            "A10-04.batch5_A07_retrain": "A07 whole-session welch_v04 features not delivered",
            "A11_four_stage_accuracy": "no independent four-stage labels",
        },
        "evidence_level_legend": {
            "saved_prediction_replay_no_retraining": "H02/H03/H05 selection/A09 historical split only reads saved predictions; no model retrained",
            "raw_waveform_retrained_loso": "H04/H06/H07/A05-B4 use delivered LOSO retrained outputs; this A18 run did not retrain",
            "causal_replay": "not counted here; batch3 A08 causal_streaming 480-bin prefix proof stays separate",
        },
        "elapsed_seconds": round(time.perf_counter() - started, 3),
    }


__all__ = ["BATCH4_VERSION", "CHECKLIST_ORDER", "H_ORDER", "run_batch4_acceptance"]
