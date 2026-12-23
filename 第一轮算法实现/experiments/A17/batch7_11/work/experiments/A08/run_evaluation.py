#!/usr/bin/env python3
"""A08 第三批：按 A03 LOSO 重训历史基线 + 重训因果流式版并汇总证据。

脚本只写 experiments/A08/ 与 models/A08/（专属范围）。所有模型拟合只使用
该折 ``train_rows`` 的 95 场；``test_rows`` 5 场只做逐场 3600 箱推理试听。
全局 100×240 抽样表按 sessions.csv 原序重建（含留出场的 RNG 消耗）。

运行（从 E）::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A08/run_evaluation.py

可用 ``--resume`` 读取已保存且 sha256 verified 的折模型继续；正式证据应在
删掉旧 models/A08 后完整重跑。日志/JSON 写到 experiments/A08/。
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import sys
import time
from dataclasses import asdict
from pathlib import Path
from typing import Any, Iterable, Sequence

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.detection import (  # noqa: E402
    BASELINE_OFFSETS,
    CAUSAL_STREAMING,
    MODES,
    OFFLINE_BASELINE,
    build_window_features,
    feature_columns,
    global_sample_indices,
    historical_postprocess,
    hysteresis_segments,
    load_or_build_dataset,
    mask_to_intervals,
    model_rel_dir,
    save_detector_model,
    load_detector_model,
    fit_detector,
    table_summary,
)
from smartmuscle.detection.predict import causal_candidates_from_probabilities  # noqa: E402
from smartmuscle.detection.config import load_config  # noqa: E402
from datasets import build_manifest, loso_splits  # noqa: E402
from evaluation import match_events  # noqa: E402


SAVED_MODE_NAME = {
    "emg": "EMG",
    "imu": "IMU",
    "flex": "FLEX",
    "emg_imu": "EMG+IMU",
    "emg_flex": "EMG+FLEX",
    "imu_flex": "IMU+FLEX",
    "emg_imu_flex": "EMG+IMU+FLEX",
}

OUT = ROOT / "experiments" / "A08"
MODELS = ROOT / "models" / "A08"
EVIDENCE_PRED_COLUMNS = [
    "profile", "mode", "fold_id", "subject", "exercise", "session_id", "pred_index",
    "start_ms", "end_ms", "score", "complete", "reason", "available_at_ms",
    "onset_available_at_ms", "n_bins",
]


def _pct(values: Sequence[float], q: float) -> float | None:
    if len(values) == 0:
        return None
    a = np.asarray(values, dtype=np.float64)
    return float(np.quantile(a, q, method="linear"))


def _latency_stats(values: Sequence[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "mean_ms": None, "p50_ms": None, "p95_ms": None, "max_abs_ms": None}
    a = np.abs(np.asarray(values, dtype=np.float64))
    return {
        "n": int(a.size),
        "mean_ms": float(np.mean(a)),
        "p50_ms": _pct(a, 0.50),
        "p95_ms": _pct(a, 0.95),
        "max_abs_ms": float(np.max(a)),
        "signed_bias_ms": _pct(list(np.asarray(values, dtype=np.float64)), 0.5),
    }


def _legacy_match(ref_events: Sequence[dict[str, Any]], preds: Sequence[tuple[float, float]]) -> dict[str, Any]:
    """严格对齐 D/评估/复算.py 的 start-only ±500 ms 贪心匹配（对照用）。"""

    starts = [float(e["start_ms"]) for e in ref_events]
    ref_ends = [float(e["end_ms"]) for e in ref_events]
    pairs: list[tuple[float, int, int]] = []
    for j, (a, b) in enumerate(preds):
        for i in range(len(starts)):
            err = abs(starts[i] - float(a))
            if err <= 500.0:
                pairs.append((err, i, j))
    matches: dict[int, int] = {}
    used: set[int] = set()
    for _, i, j in sorted(pairs, key=lambda t: (t[0], t[1], t[2])):
        if i not in matches and j not in used:
            matches[i] = j
            used.add(j)
    on_err = [float(preds[j][0]) - starts[i] for i, j in matches.items()]
    off_err = [float(preds[j][1]) - ref_ends[i] for i, j in matches.items()]
    tp = len(matches)
    fp = len(preds) - tp
    fn = len(ref_events) - tp
    return {
        "event_tp": int(tp), "event_fp": int(fp), "event_fn": int(fn),
        "on_error_ms": on_err, "off_error_ms": off_err,
        "n_ref": len(ref_events), "n_pred": len(preds),
    }


def _summ_legacy(acc: dict[str, Any]) -> dict[str, Any]:
    n_ref = int(acc["n_ref"]); n_pred = int(acc["n_pred"])
    tp = int(acc["event_tp"]); fp = int(acc["event_fp"]); fn = int(acc["event_fn"])
    on = list(acc["on_errors"]); off = list(acc["off_errors"])
    denom = n_ref + n_pred
    return {
        "n_ref": n_ref, "n_pred": n_pred, "event_tp": tp, "event_fp": fp, "event_fn": fn,
        "precision": (tp / n_pred) if n_pred else None,
        "recall": (tp / n_ref) if n_ref else None,
        "event_f1": (2.0 * tp / denom) if denom else None,
        "on_mae_ms": float(np.mean(np.abs(on))) if on else None,
        "off_mae_ms": float(np.mean(np.abs(off))) if off else None,
        "on_abs_p95_ms": _pct([abs(x) for x in on], 0.95),
        "off_abs_p95_ms": _pct([abs(x) for x in off], 0.95),
        "on_bias_ms": float(np.mean(on)) if on else None,
        "off_bias_ms": float(np.mean(off)) if off else None,
    }


def _empty_legacy_acc() -> dict[str, Any]:
    return {"n_ref": 0, "n_pred": 0, "event_tp": 0, "event_fp": 0, "event_fn": 0,
            "on_errors": [], "off_errors": [], "count_abs_delta": []}


def _add_a03_counts(acc: dict[str, Any], counts: dict[str, Any]) -> None:
    for k in ("n_ref", "n_pred", "n_pred_raw", "n_pred_rejected", "start_matched",
              "start_tp", "start_fn", "start_fp", "double_boundary_tp", "tail",
              "double_boundary_fn", "double_boundary_fp"):
        acc[k] = int(acc.get(k, 0)) + int(counts.get(k, 0) or 0)


def _a03_summary(acc: dict[str, Any]) -> dict[str, Any]:
    n_ref = int(acc.get("n_ref", 0)); n_pred = int(acc.get("n_pred", 0))
    st = int(acc.get("start_tp", 0)); dt = int(acc.get("double_boundary_tp", 0))
    den = n_ref + n_pred
    return {
        "n_ref": n_ref, "n_pred": n_pred,
        "start_tp": st, "start_fp": int(acc.get("start_fp", 0)), "start_fn": int(acc.get("start_fn", 0)),
        "double_boundary_tp": dt, "double_boundary_fp": int(acc.get("double_boundary_fp", 0)),
        "double_boundary_fn": int(acc.get("double_boundary_fn", 0)), "tail": int(acc.get("tail", 0)),
        "start_precision": (st / n_pred) if n_pred else None,
        "start_recall": (st / n_ref) if n_ref else None,
        "start_f1": (2.0 * st / den) if den else None,
        "double_boundary_precision": (dt / n_pred) if n_pred else None,
        "double_boundary_recall": (dt / n_ref) if n_ref else None,
        "double_boundary_f1": (2.0 * dt / den) if den else None,
        "start_coverage": (st / n_ref) if n_ref else None,
        "double_boundary_coverage": (dt / n_ref) if n_ref else None,
        "rejection_count": int(acc.get("n_pred_rejected", 0)),
    }


def _frame_counts(active: np.ndarray, labels: np.ndarray) -> dict[str, int]:
    a = np.asarray(active, dtype=bool); y = np.asarray(labels, dtype=bool)
    return {
        "tp": int(np.sum(a & y)), "fp": int(np.sum(a & ~y)),
        "fn": int(np.sum(~a & y)), "tn": int(np.sum(~a & ~y)),
    }


def _frame_summary(f: dict[str, int]) -> dict[str, Any]:
    tp, fp, fn, tn = (int(f[k]) for k in ("tp", "fp", "fn", "tn"))
    tot = tp + fp + fn + tn
    return {
        "tp": tp, "fp": fp, "fn": fn, "tn": tn,
        "frame_accuracy": (tp + tn) / tot if tot else None,
        "frame_recall": tp / (tp + fn) if (tp + fn) else None,
        "frame_specificity": tn / (tn + fp) if (tn + fp) else None,
    }


def _load_saved_metrics(root: Path) -> dict[str, dict[str, Any]]:
    """只读历史保存表（用于对照，不用于任何预测输入）。"""

    p = root / "05_训练数据与评估" / "五动作成品数据与评估" / "评估" / "七组模态指标.csv"
    if not p.exists():
        return {}
    out = {}
    with p.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            out[row["mode"]] = row
    return out


def _load_saved_three_pred(root: Path) -> Any:
    p = root / "06_算法研究与复算" / "自动分段逐次预测.csv"
    if not p.exists():
        return None
    import csv
    rows = []
    with p.open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if row.get("detector") == "三路":
                rows.append({
                    "subject": row["subject"], "exercise": row["exercise"],
                    "start": float(row["start"]), "stop": float(row["stop"]),
                })
    return rows


def _pred_rows_to_counter(rows: Iterable[dict[str, Any]]) -> dict[tuple[str, str, float, float], int]:
    out: dict[tuple[str, str, float, float], int] = {}
    for r in rows:
        start = r["start"] if "start" in r else r["start_ms"]
        stop = r["stop"] if "stop" in r else r["end_ms"]
        k = (r["subject"], r["exercise"], round(float(start), 3), round(float(stop), 3))
        out[k] = out.get(k, 0) + 1
    return out


def main(argv: Sequence[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profiles", default="offline_baseline,causal_streaming")
    ap.add_argument("--modes", default=",".join(MODES))
    ap.add_argument("--max-folds", type=int, default=20)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--no-save-models", action="store_true")
    ap.add_argument("--n-jobs", type=int, default=-1)
    args = ap.parse_args(argv)
    profiles = [x.strip() for x in args.profiles.split(",") if x.strip()]
    modes = [x.strip() for x in args.modes.split(",") if x.strip()]
    for p in profiles:
        if p not in (OFFLINE_BASELINE, CAUSAL_STREAMING):
            raise SystemExit(f"unknown profile {p}")
    for m in modes:
        if m not in MODES:
            raise SystemExit(f"unknown mode {m}")

    OUT.mkdir(parents=True, exist_ok=True)
    ds = load_or_build_dataset()
    manifest = build_manifest()
    folds = loso_splits(manifest).folds[: int(args.max_folds)]
    sample_table = global_sample_indices()
    cfg = load_config()["parameters"]
    hist_cfg = cfg["historical_postprocess"]
    t_all = time.time()
    print(f"[A08] dataset digest={getattr(ds, 'content_digest', None)} folds={len(folds)} "
          f"profiles={profiles} modes={modes}", flush=True)

    # Results sections are written per profile so a failure keeps the previous.
    for profile in profiles:
        out_json = OUT / ("historical_results.json" if profile == OFFLINE_BASELINE else "causal_results.json")
        pred_csv = OUT / ("historical_predictions.csv" if profile == OFFLINE_BASELINE else "causal_predictions.csv")
        fold_csv = OUT / ("historical_fold_metrics.csv" if profile == OFFLINE_BASELINE else "causal_fold_metrics.csv")
        thresholds_csv = OUT / "thresholds.csv" if profile == CAUSAL_STREAMING else None

        per_mode: dict[str, dict[str, Any]] = {}
        pred_rows_all: list[dict[str, Any]] = []
        fold_rows_all: list[dict[str, Any]] = []
        threshold_rows: list[dict[str, Any]] = []
        saved_metrics = _load_saved_metrics(ROOT.parent)
        saved_three = _load_saved_three_pred(ROOT.parent) if profile == OFFLINE_BASELINE else None

        for mode in modes:
            t_mode = time.time()
            acc_legacy = _empty_legacy_acc()
            a03_acc: dict[str, Any] = {}
            frame_acc = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
            thresholds_used: list[dict[str, Any]] = []
            cand_lat_available_from_start: list[float] = []
            cand_lat_available_from_end: list[float] = []
            cand_lat_onset_from_start: list[float] = []
            matched_start_err: list[float] = []
            matched_end_err: list[float] = []
            matched_confirm_from_end: list[float] = []
            fold_metrics: list[dict[str, Any]] = []
            mode_pred_count_by_fold: list[dict[str, Any]] = []

            for fi, fold in enumerate(folds):
                fold_id = str(fold["fold_id"])
                mdir = ROOT / model_rel_dir(profile, fold_id, mode)
                model = None
                if args.resume and (mdir / "model.joblib").exists():
                    try:
                        model = load_detector_model(mdir, verify=True)
                        if model.profile != profile or model.mode != mode:
                            model = None
                    except Exception as exc:
                        print(f"[skip bad stored model] {mdir}: {exc}", flush=True)
                if model is None:
                    model = fit_detector(
                        fold, mode, profile, dataset=ds, sample_table=sample_table,
                        n_jobs=args.n_jobs, save_dir=(None if args.no_save_models else mdir),
                    )
                thresholds_used.append(dict(model.thresholds or {}))
                if profile == CAUSAL_STREAMING:
                    threshold_rows.append({
                        "mode": mode, "fold_id": fold_id,
                        "enter": model.thresholds.get("enter"),
                        "exit": model.thresholds.get("exit"),
                        "confirm_frames": model.thresholds.get("confirm_frames"),
                        "source": model.thresholds.get("source"),
                        "inner_start_f1": (model.thresholds.get("inner_metrics") or {}).get("start_f1"),
                        "inner_double_boundary_f1": (model.thresholds.get("inner_metrics") or {}).get("double_boundary_f1"),
                        "inner_bin_f1": (model.thresholds.get("inner_metrics") or {}).get("bin_f1"),
                        "inner_validation_sessions": model.thresholds.get("inner_validation_session_count"),
                    })

                f_legacy = _empty_legacy_acc()
                f_a03: dict[str, Any] = {}
                f_frame = {"tp": 0, "fp": 0, "fn": 0, "tn": 0}
                for csv_line in fold["test_rows"]:
                    idx = ds.index_from_csv_line(int(csv_line))
                    sess = ds.sessions[idx]
                    F = ds.window_features(profile, mode, idx)
                    p = np.asarray(model.positive_probability(F), dtype=np.float64)
                    refs = list(sess.events)
                    labels = ds.labels(idx)
                    if profile == OFFLINE_BASELINE:
                        hard = np.asarray(model.predict_hard(F), dtype=bool)
                        active = historical_postprocess(
                            hard,
                            bridge_max_internal_negative_bins=int(hist_cfg["bridge_max_internal_negative_bins"]),
                            min_positive_bins=int(hist_cfg["min_positive_bins"]),
                        )
                        intervals = mask_to_intervals(active)
                        for j, (a, b) in enumerate(intervals):
                            pred_rows_all.append({
                                "profile": profile, "mode": mode, "fold_id": fold_id,
                                "subject": sess.subject, "exercise": sess.exercise,
                                "session_id": sess.session_id, "pred_index": j,
                                "start_ms": a, "end_ms": b,
                                "score": float(np.max(p[int(a / 100): int(b / 100)])) if b > a else 0.0,
                                "complete": True, "reason": "historical_offline_baseline",
                                "available_at_ms": None, "onset_available_at_ms": None,
                                "n_bins": int((b - a) / 100),
                            })
                        lg = _legacy_match(refs, intervals)
                        f_legacy["n_ref"] += lg["n_ref"]; f_legacy["n_pred"] += lg["n_pred"]
                        f_legacy["event_tp"] += lg["event_tp"]; f_legacy["event_fp"] += lg["event_fp"]
                        f_legacy["event_fn"] += lg["event_fn"]
                        f_legacy["on_errors"].extend(lg["on_error_ms"])
                        f_legacy["off_errors"].extend(lg["off_error_ms"])
                        f_legacy["count_abs_delta"].append(abs(len(intervals) - len(refs)))
                        fc = _frame_counts(active, labels)
                        for k in f_frame: f_frame[k] += fc[k]
                        # A03 double-boundary (class not scored) for the same intervals
                        pd = [{"prediction_id": f"{mode}:{fold_id}:{sess.session_id}:{j}",
                               "start_ms": a, "end_ms": b} for j, (a, b) in enumerate(intervals)]
                        mm = match_events(refs, pd, require_class=False)
                        _add_a03_counts(f_a03, mm.counts)
                        for row in mm.rows:
                            if row.get("start_error_ms") is not None:
                                matched_start_err.append(float(row["start_error_ms"]))
                            if row.get("end_error_ms") is not None:
                                matched_end_err.append(float(row["end_error_ms"]))
                    else:
                        active, cands = causal_candidates_from_probabilities(
                            p, model.thresholds or {}, mode=mode, warmup_bins=int(model.training.get("warmup_bins") or 50),
                            session_id=sess.session_id, model_id=model.model_id,
                        )
                        # build A03 inputs and record evidence rows
                        pd = []
                        for j, c in enumerate(cands):
                            cdict = c.to_dict()
                            pred_rows_all.append({
                                "profile": profile, "mode": mode, "fold_id": fold_id,
                                "subject": sess.subject, "exercise": sess.exercise,
                                "session_id": sess.session_id, "pred_index": j,
                                "start_ms": c.start_ms, "end_ms": c.end_ms, "score": c.score,
                                "complete": c.complete, "reason": c.reason,
                                "available_at_ms": c.available_at_ms,
                                "onset_available_at_ms": c.onset_available_at_ms,
                                "n_bins": c.n_bins,
                            })
                            pd.append({
                                "prediction_id": c.candidate_id, "start_ms": c.start_ms,
                                "end_ms": c.end_ms, "candidate_status": c.status,
                                "available_at_ms": c.available_at_ms,
                            })
                            if c.available_at_ms is not None:
                                cand_lat_available_from_start.append(float(c.available_at_ms) - c.start_ms)
                                cand_lat_available_from_end.append(float(c.available_at_ms) - c.end_ms)
                            if c.onset_available_at_ms is not None:
                                cand_lat_onset_from_start.append(float(c.onset_available_at_ms) - c.start_ms)
                        mm = match_events(refs, pd, require_class=False)
                        _add_a03_counts(f_a03, mm.counts)
                        for row in mm.rows:
                            if row.get("start_error_ms") is not None:
                                matched_start_err.append(float(row["start_error_ms"]))
                            if row.get("end_error_ms") is not None:
                                matched_end_err.append(float(row["end_error_ms"]))
                            pi = row.get("prediction_index")
                            if pi is not None and row.get("start_error_ms") is not None:
                                c = cands[int(pi)]
                                if c.available_at_ms is not None:
                                    matched_confirm_from_end.append(float(c.available_at_ms) - c.end_ms)
                        fc = _frame_counts(active, labels)
                        for k in f_frame: f_frame[k] += fc[k]
                        f_legacy["count_abs_delta"].append(abs(len(cands) - len(refs)))
                # fold-level record
                if profile == OFFLINE_BASELINE:
                    fsum = _summ_legacy(f_legacy)
                    fsum["count_mae_per_session"] = (
                        float(np.mean(f_legacy["count_abs_delta"])) if f_legacy["count_abs_delta"] else None
                    )
                    a3 = _a03_summary(f_a03)
                    fm = {**fsum, "fold_id": fold_id, "mode": mode,
                          "double_boundary_tp": a3["double_boundary_tp"],
                          "double_boundary_f1": a3["double_boundary_f1"],
                          "start_f1": a3["start_f1"], **_frame_summary(f_frame)}
                else:
                    a3 = _a03_summary(f_a03)
                    fm = {**a3, "fold_id": fold_id, "mode": mode,
                          "count_mae_per_session": (
                              float(np.mean(f_legacy["count_abs_delta"])) if f_legacy["count_abs_delta"] else None
                          ), **_frame_summary(f_frame)}
                fold_metrics.append(fm)
                fold_rows_all.append(fm)
                mode_pred_count_by_fold.append({"fold_id": fold_id, "n_pred": fm.get("n_pred")})
                # accumulate overall
                for k in ("n_ref", "n_pred", "event_tp", "event_fp", "event_fn"):
                    acc_legacy[k] += int(f_legacy[k])
                acc_legacy["on_errors"].extend(f_legacy["on_errors"])
                acc_legacy["off_errors"].extend(f_legacy["off_errors"])
                acc_legacy["count_abs_delta"].extend(f_legacy["count_abs_delta"])
                _add_a03_counts(a03_acc, f_a03)
                for k in frame_acc: frame_acc[k] += f_frame[k]
                print(f"[{profile}] {mode} {fold_id} done n_pred={fm.get('n_pred')} "
                      f"t={time.time()-t_mode:.1f}s", flush=True)

            # overall for mode
            if profile == OFFLINE_BASELINE:
                overall = _summ_legacy(acc_legacy)
            else:
                overall = _copy_num(acc_legacy)
            a3_overall = _a03_summary(a03_acc)
            fs_overall = _frame_summary(frame_acc)
            overall = dict(overall)
            overall.update({
                "n_ref": a3_overall["n_ref"], "n_pred": a3_overall["n_pred"],
                "start_tp": a3_overall["start_tp"], "start_fp": a3_overall["start_fp"],
                "start_fn": a3_overall["start_fn"],
                "start_precision": a3_overall["start_precision"],
                "start_recall": a3_overall["start_recall"],
                "start_f1": a3_overall["start_f1"],
                "double_boundary_tp": a3_overall["double_boundary_tp"],
                "double_boundary_fp": a3_overall["double_boundary_fp"],
                "double_boundary_fn": a3_overall["double_boundary_fn"],
                "double_boundary_precision": a3_overall["double_boundary_precision"],
                "double_boundary_recall": a3_overall["double_boundary_recall"],
                "double_boundary_f1": a3_overall["double_boundary_f1"],
                "tail": a3_overall["tail"],
                "start_coverage": a3_overall["start_coverage"],
                "double_boundary_coverage": a3_overall["double_boundary_coverage"],
                "count_mae_per_session": (
                    float(np.mean(acc_legacy["count_abs_delta"])) if acc_legacy["count_abs_delta"] else None
                ),
                **fs_overall,
            })
            if profile == CAUSAL_STREAMING:
                overall["latency"] = {
                    "matched_onset_error_ms": _latency_stats(matched_start_err),
                    "matched_offset_error_ms": _latency_stats(matched_end_err),
                    "all_candidate_available_from_start_ms": _latency_stats(cand_lat_available_from_start),
                    "all_candidate_available_from_end_ms": _latency_stats(cand_lat_available_from_end),
                    "all_candidate_onset_available_from_start_ms": _latency_stats(cand_lat_onset_from_start),
                    "matched_candidate_confirm_from_end_ms": _latency_stats(matched_confirm_from_end),
                    "availability_basis": "coverage_right_assumed_from_csv_no_real_arrival_log",
                }
                # aggregate threshold mode (list per fold; keep all in thresholds.csv)
                enters = [t.get("enter") for t in thresholds_used if t.get("enter") is not None]
                exits = [t.get("exit") for t in thresholds_used if t.get("exit") is not None]
                confirms = [t.get("confirm_frames") for t in thresholds_used if t.get("confirm_frames") is not None]
                overall["thresholds_summary"] = {
                    "enter_values": enters, "exit_values": exits, "confirm_values": confirms,
                    "all_folds_selected_from_training_only": all(
                        t.get("source") == "training_inner_subject_holdout" for t in thresholds_used
                    ),
                }
            else:
                # compare against saved historical 7-mode metrics (only applicable fields)
                sv = saved_metrics.get(SAVED_MODE_NAME.get(mode, mode))
                if sv:
                    comp = {}
                    for key in ("event_tp", "event_fp", "event_fn", "on_mae_ms", "off_mae_ms",
                                "on_abs_p95_ms", "off_abs_p95_ms", "on_bias_ms", "off_bias_ms",
                                "frame_accuracy", "frame_recall", "frame_specificity", "event_f1"):
                        if key in sv:
                            try:
                                svv = float(sv[key]); ours = overall.get(key)
                                comp[key] = {
                                    "saved": svv, "our_retrain": ours,
                                    "abs_diff": None if ours is None else abs(float(ours) - svv),
                                }
                            except (TypeError, ValueError):
                                pass
                    overall["saved_metric_comparison"] = comp
                    overall["saved_metric_all_close_1e-9"] = all(
                        (v["abs_diff"] is not None and v["abs_diff"] <= 1e-9) for v in comp.values()
                        if isinstance(v, dict) and "abs_diff" in v
                    )
                    # saved 七组模态指标.csv was written with pandas float_format='%.8g'
                    overall["saved_metric_all_close_within_csv_rounding"] = all(
                        (v["abs_diff"] is not None and
                         v["abs_diff"] <= max(1e-6, abs(float(v["saved"])) * 1e-7))
                        for v in comp.values() if isinstance(v, dict) and "abs_diff" in v
                    )
                if mode == "emg_imu_flex" and saved_three is not None:
                    ours_three = [r for r in pred_rows_all if r["mode"] == mode]
                    oc = _pred_rows_to_counter(ours_three)
                    sc = _pred_rows_to_counter(saved_three)
                    keys = set(oc) | set(sc)
                    exact = sum(1 for k in keys if oc.get(k) == sc.get(k))
                    overall["saved_three_prediction_comparison"] = {
                        "saved_detector": "三路",
                        "saved_n_pred": len(saved_three),
                        "our_n_pred": len(ours_three),
                        "saved_count_3079": len(saved_three) == 3079,
                        "our_count_matches_3079": len(ours_three) == 3079,
                        "exact_interval_rows": int(exact),
                        "exact_interval_total_rows": len(keys),
                        "exact_interval_match": bool(exact == len(keys)),
                        "only_in_saved": len(set(sc) - set(oc)),
                        "only_in_ours": len(set(oc) - set(sc)),
                    }
                    if not (exact == len(keys)):
                        diff_path = OUT / "historical_three_prediction_diff.json"
                        onlysaved = [list(k) for k in sorted(set(sc) - set(oc))[:50]]
                        onlyour = [list(k) for k in sorted(set(oc) - set(sc))[:50]]
                        diff_path.write_text(json.dumps({
                            "saved_n_pred": len(saved_three), "our_n_pred": len(ours_three),
                            "only_in_saved_first50": onlysaved, "only_in_ours_first50": onlyour,
                        }, ensure_ascii=False, indent=2), encoding="utf-8")
            per_mode[mode] = {
                "overall": overall,
                "n_folds": len(folds),
                "fold_metrics": fold_metrics,
                "thresholds": thresholds_used,
                "feature_dimension": int(overall_dim(profile, mode)),
            }
            print(f"[{profile}] {mode} OVERALL n_pred={overall.get('n_pred')} "
                  f"start_f1={overall.get('start_f1')} double_f1={overall.get('double_boundary_f1')} "
                  f"dt={time.time()-t_mode:.1f}s", flush=True)

        payload = {
            "schema_version": "a08.evaluation_results.v1",
            "module_version": "A08-B3-R1",
            "profile": profile,
            "dataset_manifest_digest": ds.manifest_digest,
            "dataset_content_digest": getattr(ds, "content_digest", None),
            "n_folds": len(folds),
            "modes": modes,
            "sample_table": table_summary(sample_table),
            "evidence_level": (
                "retrained_historical_offline_baseline_reproduction"
                if profile == OFFLINE_BASELINE else
                "retrained_causal_streaming_replay_coverage_right_assumed"
            ),
            "mode_results": per_mode,
        }
        out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        with pred_csv.open("w", encoding="utf-8-sig", newline="") as fh:
            w = csv.DictWriter(fh, fieldnames=EVIDENCE_PRED_COLUMNS)
            w.writeheader()
            for r in pred_rows_all:
                w.writerow({k: r.get(k) for k in EVIDENCE_PRED_COLUMNS})
        with fold_csv.open("w", encoding="utf-8-sig", newline="") as fh:
            if fold_rows_all:
                cols = sorted({k for r in fold_rows_all for k in r})
                w = csv.DictWriter(fh, fieldnames=cols)
                w.writeheader()
                for r in fold_rows_all:
                    w.writerow(r)
        if profile == CAUSAL_STREAMING:
            with thresholds_csv.open("w", encoding="utf-8-sig", newline="") as fh:
                cols = ["mode", "fold_id", "enter", "exit", "confirm_frames", "source",
                        "inner_start_f1", "inner_double_boundary_f1", "inner_bin_f1",
                        "inner_validation_sessions"]
                w = csv.DictWriter(fh, fieldnames=cols)
                w.writeheader()
                for r in threshold_rows:
                    w.writerow({k: r.get(k) for k in cols})
        print(f"[A08] wrote {out_json} ({out_json.stat().st_size} bytes), "
              f"{pred_csv} ({pred_csv.stat().st_size} bytes)", flush=True)
    print(f"[A08] ALL DONE in {time.time()-t_all:.1f}s", flush=True)
    return 0


def _copy_num(acc: dict[str, Any]) -> dict[str, Any]:
    return {
        "n_ref": int(acc["n_ref"]), "n_pred": int(acc["n_pred"]),
        "event_tp": int(acc["event_tp"]), "event_fp": int(acc["event_fp"]),
        "event_fn": int(acc["event_fn"]),
    }


def overall_dim(profile: str, mode: str) -> int:
    return len(feature_columns(profile, mode))


if __name__ == "__main__":
    raise SystemExit(main())
