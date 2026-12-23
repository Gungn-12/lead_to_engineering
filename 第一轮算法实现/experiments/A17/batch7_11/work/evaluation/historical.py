"""A03 保存预测离线复核（不重训、不依赖历史汇总值反推预测）。

只读取已有逐次文件：
* ``逐次动作指标.csv``：参照（终点 = pause_start_ms, turn = ecc_start_ms）
* ``自动分段逐次预测.csv``：detector ∈ {三路, FLEX, 三路加FLEX拆分}，
  每行一个预测段与 B/BP/SP 三套已保存的类别预测
* ``随机森林逐次预测.csv``：给定段逐次分类的保存预测
* 历史汇总表（``自动分段与分类对照.csv`` 等）只用于**核对**，不用于产生预测。

独立流程：先逐场建立起点候选三元组、贪心配对、再核对终点/类别，最后才
汇总并与历史表比较。检查保存的 ``boundary_ok`` 是否与重新配对一致，不把
该布尔标志当作真值。全部证据级别：``saved_prediction_offline_audit``。
本模块不读原脚本、不运行原脚本、不训练模型、不联网。
"""

from __future__ import annotations

import csv
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from datasets.labels import load_rep_labels
from datasets.manifest import DatasetManifest, build_manifest

from .bootstrap import (
    DEFAULT_DRAWS,
    DEFAULT_SEED,
    FIXED_MODEL_SCOPE,
    counts_from_score_groups,
    paired_bootstrap_f1_difference,
)
from .matching import match_events
from .scoring import score_classification, score_predictions

AUDIT_SCHEMA_VERSION = "a03.saved_prediction_audit.v1"
MODULE_VERSION = "A03-B2-R1"

E_ROOT = Path(__file__).resolve().parents[1]
LEAD_ROOT = E_ROOT.parent
DEFAULT_DATA_ROOT = LEAD_ROOT / "05_训练数据与评估" / "五动作成品数据与评估"
DEFAULT_RESEARCH_ROOT = LEAD_ROOT / "06_算法研究与复算"

AUTO_PREDICTIONS_REL = Path("自动分段逐次预测.csv")
AUTO_SUMMARY_REL = Path("自动分段与分类对照.csv")
BOOTSTRAP_HISTORY_REL = Path("联合F1差值区间.csv")
GIVEN_PREDICTIONS_REL = Path("评估") / "随机森林逐次预测.csv"
GIVEN_SUMMARY_REL = Path("评估") / "七组模态指标.csv"
CONFUSION_REL = Path("评估") / "五动作混淆矩阵.csv"
EVENT_DETAIL_REL = Path("评估") / "事件匹配明细.csv"

DETECTOR_ORDER = ("三路", "FLEX", "三路加FLEX拆分")
CLASSIFIER_CODES = ("B", "BP", "SP")
HISTORICAL_MODES = ("EMG", "IMU", "FLEX", "EMG+IMU", "EMG+FLEX", "IMU+FLEX", "EMG+IMU+FLEX")

DETAIL_COLUMNS = (
    "detector",
    "code",
    "session_id",
    "subject",
    "exercise",
    "set",
    "rep",
    "sessions_csv_line",
    "status",
    "match_id",
    "reference_id",
    "prediction_id",
    "reference_index",
    "prediction_index",
    "start_error_ms",
    "end_error_ms",
    "turn_error_ms",
    "start_ok",
    "end_ok",
    "boundary_ok",
    "tail_out_of_tolerance",
    "class_scored",
    "reference_class",
    "predicted_class",
    "class_correct",
    "joint_success",
    "reason",
    "reject_reason",
)


def _sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _read_csv(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with path.open("r", encoding="utf-8-sig", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames is None:
            raise ValueError(f"empty CSV: {path}")
        fields = [h.strip() for h in reader.fieldnames]
        rows = []
        for raw in reader:
            rows.append({k.strip(): ("" if v is None else v.strip()) for k, v in raw.items() if k is not None})
    return fields, rows


def _b(v: str) -> bool:
    return str(v).strip().lower() in {"true", "1", "yes", "y"}


def _num(v: Any) -> float | int | None:
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if x.is_integer():
        return int(x)
    return x


def _close(a: Any, b: Any, tol: float = 1e-6) -> bool:
    if a is None or b is None:
        return a is None and b is None
    try:
        return abs(float(a) - float(b)) <= tol
    except (TypeError, ValueError):
        return False


def _session_reference_events(manifest: DatasetManifest) -> dict[tuple[str, str], list[dict[str, Any]]]:
    labels = load_rep_labels(manifest)
    out: dict[tuple[str, str], list[dict[str, Any]]] = defaultdict(list)
    for r in labels:
        out[(r["subject"], r["exercise"])].append(
            {
                "reference_id": r["reference_id"],
                "start_ms": r["start_ms"],
                "end_ms": r["pause_start_ms"],  # 运动终点 = pause_start_ms, NOT raw end_ms
                "turn_ms": r["ecc_start_ms"],
                "class_label": r["exercise"],
                "set": r["set"],
                "rep": r["rep"],
                "sessions_csv_line": r["sessions_csv_line"],
            }
        )
    for key in out:
        out[key].sort(key=lambda x: (x["set"], x["rep"]))
    return out


def _build_pred_events(rows: Sequence[Mapping[str, str]], *, detector: str, code: str, session_id: str, j_offset: int = 0):
    out = []
    for k, r in enumerate(rows):
        out.append(
            {
                "prediction_id": f"auto:{detector}:{session_id}:{j_offset + k:04d}",
                "start_ms": float(r["start"]),
                "end_ms": float(r["stop"]),
                "predicted_class": r.get(code) or None,
            }
        )
    return out


def _group_auto(rows: Sequence[Mapping[str, str]]) -> dict[tuple[str, str, str], list[dict[str, str]]]:
    g: dict[tuple[str, str, str], list[dict[str, str]]] = defaultdict(list)
    for r in rows:
        g[(r["subject"], r["exercise"], r["detector"])].append(dict(r))
    return g


def _compact_event_metrics(score_block: Mapping[str, Any]) -> dict[str, Any]:
    ev = score_block["event"]
    return {
        "counts": dict(ev["counts"]),
        "start_f1": ev["start"]["f1"],
        "start_precision": ev["start"]["precision"],
        "start_recall": ev["start"]["recall"],
        "double_boundary_f1": ev["double_boundary"]["f1"],
        "double_boundary_precision": ev["double_boundary"]["precision"],
        "double_boundary_recall": ev["double_boundary"]["recall"],
        "joint_f1": ev["joint"]["f1"],
        "joint_precision": ev["joint"]["precision"],
        "joint_recall": ev["joint"]["recall"],
        "timing_ms": {
            k: {kk: vv for kk, vv in v.items() if kk in ("n", "mae_ms", "p95_abs_ms", "bias_ms", "max_abs_ms", "reason")}
            for k, v in ev["timing_ms"].items()
            if isinstance(v, Mapping) and k in ("onset", "turn", "offset")
        },
        "count_mae_per_session": {
            k: v
            for k, v in ev["count_mae_per_session"].items()
            if k in ("value", "numerator", "denominator", "n_sessions", "reason")
        },
        "coverage": ev["coverage"],
    }


def _add_check(checks: list[dict[str, Any]], name: str, ok: bool, detail: Any = None) -> None:
    item: dict[str, Any] = {"check": name, "pass": bool(ok)}
    if detail is not None:
        item["detail"] = detail
    checks.append(item)


def _auto_segment_audit(
    manifest: DatasetManifest,
    auto_rows: Sequence[Mapping[str, str]],
    summary_rows: Sequence[Mapping[str, str]],
    checks: list[dict[str, Any]],
    *,
    collect_details: bool,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    refs_by_session = _session_reference_events(manifest)
    grouped = _group_auto(auto_rows)
    detectors = sorted({r["detector"] for r in auto_rows})
    for d in DETECTOR_ORDER:
        if d in {r["detector"] for r in auto_rows} and d not in detectors:
            detectors.append(d)
    # 用固定 DETECTOR_ORDER 排序，未知值附后
    detectors = [d for d in DETECTOR_ORDER if d in detectors] + [d for d in detectors if d not in DETECTOR_ORDER]

    summary_by_key = {(r["检测"], r["分类"]): r for r in summary_rows}
    saved_boundary: dict[tuple[str, str, str], dict[int, bool]] = defaultdict(dict)
    for det in detectors:
        for sess in manifest.sessions:
            rows = grouped.get((sess.subject, sess.exercise, det), [])
            for j, r in enumerate(rows):
                saved_boundary[(det, sess.subject, sess.exercise)][j] = _b(r.get("boundary_ok", ""))

    boundary_compare = {
        "checked_predictions": 0,
        "missing_in_recompute": 0,
        "mismatches": 0,
        "first_mismatches": [],
    }
    results: list[dict[str, Any]] = []
    all_details: list[dict[str, Any]] = []
    for det in detectors:
        for code in CLASSIFIER_CODES:
            per_code_rows: list[dict[str, Any]] = []
            subject_groups_cache = None
            for sess in manifest.sessions:
                refs = refs_by_session.get((sess.subject, sess.exercise), [])
                prows = grouped.get((sess.subject, sess.exercise, det), [])
                preds = _build_pred_events(prows, detector=det, code=code, session_id=sess.session_id)
                ctx = {
                    "session_id": sess.session_id,
                    "subject": sess.subject,
                    "exercise": sess.exercise,
                    "detector": det,
                    "code": code,
                    "sessions_csv_line": sess.sessions_csv_line,
                }
                mr = match_events(refs, preds, context=ctx, require_class=True)
                rows_here = [dict(r) for r in mr.rows]
                # 与保存的 boundary_ok 比较（每个 detector 只统计一次，用 code=B 的匹配结果）
                if code == CLASSIFIER_CODES[0]:
                    by_j: dict[int, bool] = {}
                    for r in rows_here:
                        if r.get("prediction_index") is not None:
                            by_j[int(r["prediction_index"])] = bool(r.get("boundary_ok"))
                    sb = saved_boundary[(det, sess.subject, sess.exercise)]
                    for j, saved in sb.items():
                        boundary_compare["checked_predictions"] += 1
                        if j not in by_j:
                            boundary_compare["missing_in_recompute"] += 1
                            continue
                        got = bool(by_j[j])
                        if got != saved:
                            boundary_compare["mismatches"] += 1
                            if len(boundary_compare["first_mismatches"]) < 5:
                                boundary_compare["first_mismatches"].append(
                                    {
                                        "detector": det,
                                        "subject": sess.subject,
                                        "exercise": sess.exercise,
                                        "prediction_index": j,
                                        "saved_boundary_ok": saved,
                                        "recomputed_boundary_ok": got,
                                    }
                                )
                per_code_rows.extend(rows_here)
            sc = score_predictions(per_code_rows, group_by=["subject"])
            ev = sc["overall"]["event"]
            subject_counts = counts_from_score_groups(sc["groups"])
            sc_ex = score_predictions(per_code_rows, group_by=["exercise"])
            by_exercise = []
            for g in sc_ex["groups"]:
                ge = g["metrics"]["event"]
                by_exercise.append(
                    {
                        "exercise": g["key"]["exercise"],
                        "n_ref": ge["counts"]["n_ref"],
                        "n_pred": ge["counts"]["n_pred"],
                        "double_boundary_tp": ge["counts"]["double_boundary_tp"],
                        "joint_tp": ge["counts"]["joint_tp"],
                        "double_boundary_f1": ge["double_boundary"]["f1"],
                        "joint_f1": ge["joint"]["f1"],
                        "count_mae_per_session": ge["count_mae_per_session"]["value"],
                    }
                )
            c = ev["counts"]
            results.append(
                {
                    "detector": det,
                    "code": code,
                    "n_ref": c["n_ref"],
                    "n_pred": c["n_pred"],
                    "n_pred_raw": c["n_pred_raw"],
                    "start_matched": c["start_matched"],
                    "start_f1": ev["start"]["f1"],
                    "double_boundary_tp": c["double_boundary_tp"],
                    "double_boundary_f1": ev["double_boundary"]["f1"],
                    "tail": c["tail"],
                    "joint_tp": c["joint_tp"],
                    "joint_f1": ev["joint"]["f1"],
                    "joint_precision": ev["joint"]["precision"],
                    "joint_recall": ev["joint"]["recall"],
                    "count_mae_per_session": ev["count_mae_per_session"]["value"],
                    "timing_ms": _compact_event_metrics(sc["overall"])["timing_ms"],
                    "subject_counts": subject_counts,
                    "by_exercise": by_exercise,
                    "rejection_rate": ev["rejection_rate"],
                    "counts": c,
                }
            )
            # 与历史汇总表（只核对，不用来生成预测）
            sr = summary_by_key.get((det, code))
            if sr is not None:
                diffs = {
                    "预测次数": int(sr["预测次数"]) - c["n_pred"],
                    "双边界正确": int(sr["双边界正确"]) - c["double_boundary_tp"],
                    "双边界及类别正确": int(sr["双边界及类别正确"]) - c["joint_tp"],
                    "边界正确但类别错": int(sr["边界正确但类别错"]) - (c["double_boundary_tp"] - c["joint_tp"]),
                }
                ok_counts = all(v == 0 for v in diffs.values())
                f1_saved = float(sr["联合F1"])
                ok_f1 = _close(ev["joint"]["f1"], f1_saved, 1e-6)
                _add_check(
                    checks,
                    f"auto_segment_summary[{det},{code}]",
                    ok_counts and ok_f1,
                    {
                        "count_diffs": diffs,
                        "recomputed_joint_f1": ev["joint"]["f1"],
                        "saved_joint_f1": f1_saved,
                        "f1_abs_diff": abs((ev["joint"]["f1"] or 0.0) - f1_saved),
                    },
                )
            else:
                _add_check(checks, f"auto_segment_summary[{det},{code}]", False, "missing saved summary row")

            if collect_details:
                for row in per_code_rows:
                    d = {k: row.get(k) for k in DETAIL_COLUMNS}
                    # metadata is already context; normalize scalar strings for CSV
                    for k, v in list(d.items()):
                        if v is None or isinstance(v, (str, int, float, bool)):
                            continue
                        d[k] = json.dumps(v, ensure_ascii=False)
                    d["detector"] = det
                    d["code"] = code
                    d["session_id"] = row.get("session_id")
                    d["subject"] = row.get("subject")
                    d["exercise"] = row.get("exercise")
                    d["set"] = row.get("set")
                    d["rep"] = row.get("rep")
                    d["sessions_csv_line"] = row.get("sessions_csv_line")
                    all_details.append(d)
        # per-detector result count sanity
    _add_check(
        checks,
        "saved_boundary_ok_vs_recomputed",
        boundary_compare["mismatches"] == 0 and boundary_compare["missing_in_recompute"] == 0,
        boundary_compare,
    )
    return {"detectors": detectors, "results": results, "boundary_compare": boundary_compare}, all_details


def _required_numbers(results: Sequence[Mapping[str, Any]], checks: list[dict[str, Any]]) -> dict[str, Any]:
    target = next((r for r in results if r["detector"] == "三路加FLEX拆分" and r["code"] == "BP"), None)
    if target is None:
        _add_check(checks, "required_numbers_present", False, "missing (三路加FLEX拆分,BP)")
        return {}
    nref = int(target["n_ref"])
    npred = int(target["n_pred"])
    start_tp = int(target["start_matched"])
    btp = int(target["double_boundary_tp"])
    jtp = int(target["joint_tp"])
    den = nref + npred
    f_start = 2 * start_tp / den if den else None
    f_bound = 2 * btp / den if den else None
    f_joint = 2 * jtp / den if den else None
    assert f_start is not None and f_bound is not None and f_joint is not None
    nums = {
        "3173": {
            "value": nref,
            "meaning": "计划参照重复总数 Nref（逐次动作指标.csv 的 3,173 行；F1 分母项）",
            "source": "逐次动作指标.csv",
            "is_tp": False,
            "f1": None,
        },
        "3139": {
            "value": npred,
            "meaning": "三路加FLEX拆分 detector 的预测段数 Npred（全部进入配对；F1 分母项）",
            "source": "自动分段逐次预测.csv detector=三路加FLEX拆分",
            "is_tp": False,
            "f1": None,
        },
        "3106": {
            "value": btp,
            "meaning": "起点 ≤500ms 已配对且终点 ≤500ms 的双边界 TP（不要求类别正确）",
            "source": "独立 match_events + score_predictions 复核",
            "is_tp": True,
            "tp_level": "double_boundary",
            "f1": f_bound,
            "formula": "2*3106/(3173+3139) = 6212/6312",
        },
        "3052": {
            "value": jtp,
            "meaning": "双边界 TP 中且 BP 分类器预测类别正确的联合 TP（三路加FLEX拆分+BP）",
            "source": "独立 match_events + score_predictions 复核",
            "is_tp": True,
            "tp_level": "joint_BP",
            "f1": f_joint,
            "formula": "2*3052/(3173+3139) = 6104/6312",
        },
    }
    f1s = {
        "start_match": {
            "tp": start_tp,
            "numerator": 2 * start_tp,
            "denominator": den,
            "f1": f_start,
            "note": "起点配对成功即 TP（含 tail）；历史 99.46%",
        },
        "double_boundary": {
            "tp": btp,
            "numerator": 2 * btp,
            "denominator": den,
            "f1": f_bound,
            "note": "起终点均 ≤500ms；历史 98.42%",
        },
        "joint_BP": {
            "tp": jtp,
            "numerator": 2 * jtp,
            "denominator": den,
            "f1": f_joint,
            "note": "双边界 + BP 类别正确；历史 96.70%",
        },
    }
    _add_check(checks, "required_numbers_relation", nref == 3173 and npred == 3139 and btp == 3106 and jtp == 3052,
               {"3173": nref, "3139": npred, "3106": btp, "3052": jtp})
    _add_check(checks, "required_f1_formulas",
               _close(f_bound, 0.984157, 1e-6) and _close(f_joint, 0.967047, 1e-6) and _close(f_start, 0.994613, 1e-6),
               {"start": f_start, "double_boundary": f_bound, "joint": f_joint})
    return {"numbers": nums, "f1": f1s}


def _given_segment_audit(
    given_rows: Sequence[Mapping[str, str]],
    given_summary_rows: Sequence[Mapping[str, str]],
    confusion_rows: Sequence[Mapping[str, str]],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    classes = sorted({r["exercise"] for r in given_rows})
    for r in given_rows:
        if r["prediction"] not in classes:
            classes.append(r["prediction"])
    classes = sorted(set(classes))
    sc = score_classification(given_rows, classes=classes, group_by=["mode"])
    by_mode = {g["key"]["mode"]: g["metrics"]["classification"] for g in sc["groups"]}
    summary_by_mode = {r["mode"]: r for r in given_summary_rows}
    results = []
    conf_map = {(r["mode"], r["actual"], r["predicted"]): int(r["count"]) for r in confusion_rows}
    for mode in HISTORICAL_MODES:
        cm = by_mode.get(mode)
        sr = summary_by_mode.get(mode)
        if cm is None:
            _add_check(checks, f"given_segment[{mode}]", False, "missing predictions")
            continue
        if sr is None:
            _add_check(checks, f"given_segment[{mode}]", False, "missing historical summary")
            continue
        acc_ok = _close(cm["accuracy"], float(sr["rf_accuracy"]), 1e-6)
        f1_ok = _close(cm["macro_f1"], float(sr["rf_macro_f1"]), 1e-6)
        labels = cm["confusion_matrix"]["labels"]
        matrix = cm["confusion_matrix"]["matrix"]
        mat_ok = True
        diffs = []
        for i, a in enumerate(labels):
            for j, p in enumerate(labels):
                got = matrix[i][j]
                want = conf_map.get((mode, a, p), 0)
                if got != want:
                    mat_ok = False
                    if len(diffs) < 5:
                        diffs.append({"actual": a, "predicted": p, "got": got, "saved": want})
        _add_check(checks, f"given_segment[{mode}]", acc_ok and f1_ok and mat_ok, {
            "recomputed_accuracy": cm["accuracy"],
            "saved_accuracy": float(sr["rf_accuracy"]),
            "recomputed_macro_f1": cm["macro_f1"],
            "saved_macro_f1": float(sr["rf_macro_f1"]),
            "confusion_matrix_matches": mat_ok,
            "confusion_mismatches": diffs[:5],
        })
        results.append(
            {
                "mode": mode,
                "n": cm["counts"]["n_total"],
                "accuracy": cm["accuracy"],
                "macro_f1": cm["macro_f1"],
                "coverage": cm["coverage"],
                "ap_macro": cm["ap"]["macro"],
                "ap_macro_reason": cm["ap"]["macro_reason"],
                "confusion_matrix": cm["confusion_matrix"],
                "per_class": {
                    c: {k: v for k, v in d.items() if k in ("support", "predicted", "tp", "fp", "fn", "precision", "recall", "f1")}
                    for c, d in cm["per_class"].items()
                },
            }
        )
    # AP 不可用是所有模式一致的事实（保存文件只有硬类别）。
    ap_unavailable_all = all(r["ap_macro"] is None and r["ap_macro_reason"] == "no_probability_scores" for r in results)
    _add_check(checks, "given_segment_ap_unavailable_without_probabilities", ap_unavailable_all,
               {"reason": "no_probability_scores", "note": "保存的随机森林逐次预测.csv 只有硬类别，无概率列；AP 不伪造"})
    return {"classes": classes, "results": results, "overall_macro_f1_ap_unavailable": True}


def _historical_event_detail_audit(
    detail_rows: Sequence[Mapping[str, str]],
    summary_rows: Sequence[Mapping[str, str]],
    checks: list[dict[str, Any]],
) -> dict[str, Any]:
    sc = score_predictions(detail_rows, group_by=["mode"])
    by_mode = {g["key"]["mode"]: g["metrics"]["event"] for g in sc["groups"]}
    summary_by_mode = {r["mode"]: r for r in summary_rows}
    fields_to_check = (
        ("event_tp", "start_tp"),
        ("event_fp", "start_fp"),
        ("event_fn", "start_fn"),
    )
    rows_out = []
    for mode in HISTORICAL_MODES:
        ev = by_mode.get(mode)
        sr = summary_by_mode.get(mode)
        if ev is None or sr is None:
            _add_check(checks, f"historical_event_detail[{mode}]", False, "missing")
            continue
        c = ev["counts"]
        diff = {}
        ok = True
        for sf, kf in fields_to_check:
            want = int(sr[sf])
            got = int(c[kf])
            diff[sf] = got - want
            if got != want:
                ok = False
        if not _close(ev["start"]["f1"], float(sr["event_f1"]), 5e-7):
            ok = False
            diff["event_f1"] = (ev["start"]["f1"], float(sr["event_f1"]))
        for sf, tk, kk in (
            ("on_mae_ms", "onset", "mae_ms"),
            ("off_mae_ms", "offset", "mae_ms"),
            ("on_abs_p95_ms", "onset", "p95_abs_ms"),
            ("off_abs_p95_ms", "offset", "p95_abs_ms"),
            ("on_bias_ms", "onset", "bias_ms"),
            ("off_bias_ms", "offset", "bias_ms"),
        ):
            got = ev["timing_ms"][tk][kk]
            want = float(sr[sf])
            if not _close(got, want, 1e-4):
                ok = False
                diff[sf] = (got, want)
        got_cnt = ev["count_mae_per_session"]["value"]
        want_cnt = float(sr["count_mae_per_session"])
        if not _close(got_cnt, want_cnt, 1e-6):
            ok = False
            diff["count_mae_per_session"] = (got_cnt, want_cnt)
        _add_check(checks, f"historical_event_detail[{mode}]", ok, diff or None)
        rows_out.append(
            {
                "mode": mode,
                "n_ref": c["n_ref"],
                "n_pred": c["n_pred"],
                "start_tp": c["start_tp"],
                "start_f1": ev["start"]["f1"],
                "double_boundary_tp": c["double_boundary_tp"],
                "double_boundary_f1": ev["double_boundary"]["f1"],
                "tail": c["tail"],
                "count_mae_per_session": got_cnt,
                "on_mae_ms": ev["timing_ms"]["onset"]["mae_ms"],
                "off_mae_ms": ev["timing_ms"]["offset"]["mae_ms"],
                "ok": ok,
            }
        )
    return {"results": rows_out}


def _bootstrap_audit(
    auto_result: Mapping[str, Any],
    history_rows: Sequence[Mapping[str, str]],
    checks: list[dict[str, Any]],
    *,
    seed: int,
    draws: int,
) -> dict[str, Any]:
    results = {(r["detector"], r["code"]): r for r in auto_result["results"]}
    base = results.get(("三路加FLEX拆分", "BP"))
    if base is None:
        return {"available": False, "reason": "missing_base"}
    comparisons = []
    hist_by_key = {(r["与之比较的检测器"], r["分类器"]): r for r in history_rows}
    for other_det, other_code in (("三路", "B"), ("三路加FLEX拆分", "B"), ("FLEX", "BP")):
        other = results.get((other_det, other_code))
        if other is None:
            continue
        out: dict[str, Any] = {
            "base": {"detector": "三路加FLEX拆分", "code": "BP"},
            "compared": {"detector": other_det, "code": other_code},
            "scope": FIXED_MODEL_SCOPE,
            "retraining_performed": False,
        }
        try:
            res = paired_bootstrap_f1_difference(
                base["subject_counts"], other["subject_counts"], seed=seed, draws=draws, engine="numpy_pcg64"
            )
            out["numpy_pcg64"] = res
            out["interval"] = res
            hist = hist_by_key.get((other_det, other_code))
            if hist is not None:
                hl, hh = float(hist["差值下限"]), float(hist["差值上限"])
                ok = _close(res["ci_low"], hl, 1e-9) and _close(res["ci_high"], hh, 1e-9)
                out["historical_interval"] = {"ci_low": hl, "ci_high": hh, "matches": ok}
                _add_check(
                    checks,
                    f"bootstrap_history_match[{other_det},{other_code}]",
                    ok,
                    {"recomputed": [res["ci_low"], res["ci_high"]], "historical": [hl, hh]},
                )
        except Exception as exc:  # numpy 可选缺失等
            out["numpy_pcg64_error"] = f"{type(exc).__name__}: {exc}"
        # 纯标准库引擎也计算一遍（独立于 numpy 的可复现结果）
        try:
            out["stdlib"] = paired_bootstrap_f1_difference(
                base["subject_counts"], other["subject_counts"], seed=seed, draws=draws, engine="stdlib"
            )
        except Exception as exc:  # pragma: no cover
            out["stdlib_error"] = f"{type(exc).__name__}: {exc}"
        comparisons.append(out)
    # 绝对 F1 的固定模型区间（base 的 joint F1）
    abs_ci = None
    try:
        from .bootstrap import bootstrap_f1

        abs_ci = bootstrap_f1(base["subject_counts"], seed=seed, draws=draws, engine="numpy_pcg64")
    except Exception as exc:  # pragma: no cover
        abs_ci = {"error": f"{type(exc).__name__}: {exc}"}
    return {
        "scope": FIXED_MODEL_SCOPE,
        "retraining_performed": False,
        "unit": "subject",
        "seed": seed,
        "draws": draws,
        "paired_comparisons": comparisons,
        "base_joint_f1_interval": abs_ci,
        "retraining_interval": {
            "performed": False,
            "reason": "本批只做已有逐次记录的离线复核；重训练需逐次重拟合 A08/A10，本批未执行，不把固定模型区间当作重训区间",
            "scope": "retraining_not_run",
        },
    }


def run_saved_prediction_audit(
    data_root: str | Path | None = None,
    *,
    research_root: str | Path | None = None,
    bootstrap_seed: int = DEFAULT_SEED,
    bootstrap_draws: int = DEFAULT_DRAWS,
    collect_details: bool = False,
) -> dict[str, Any]:
    """复核保存预测（不重训），返回可 JSON 化报告；可选附带完整配对明细。

    这是 A18 可独立调用的无副作用函数（只读文件）。``collect_details=True``
    时返回 dict 中多一个 ``details`` list（~29k 行）。不写任何文件。
    """

    d = Path(data_root).resolve() if data_root is not None else DEFAULT_DATA_ROOT.resolve()
    r = Path(research_root).resolve() if research_root is not None else DEFAULT_RESEARCH_ROOT.resolve()
    manifest = build_manifest(d)
    auto_path = r / AUTO_PREDICTIONS_REL
    auto_summary_path = r / AUTO_SUMMARY_REL
    bootstrap_history_path = r / BOOTSTRAP_HISTORY_REL
    given_path = d / GIVEN_PREDICTIONS_REL
    given_summary_path = d / GIVEN_SUMMARY_REL
    confusion_path = d / CONFUSION_REL
    old_detail_path = d / EVENT_DETAIL_REL

    for p in (auto_path, auto_summary_path, bootstrap_history_path, given_path, given_summary_path, confusion_path, old_detail_path):
        if not p.is_file():
            raise FileNotFoundError(p)

    _, auto_rows = _read_csv(auto_path)
    _, auto_summary_rows = _read_csv(auto_summary_path)
    _, bootstrap_history = _read_csv(bootstrap_history_path)
    _, given_rows = _read_csv(given_path)
    _, given_summary = _read_csv(given_summary_path)
    _, confusion_rows = _read_csv(confusion_path)
    _, old_detail_rows = _read_csv(old_detail_path)

    checks: list[dict[str, Any]] = []
    auto_result, details = _auto_segment_audit(
        manifest, auto_rows, auto_summary_rows, checks, collect_details=collect_details
    )
    required = _required_numbers(auto_result["results"], checks)
    given = _given_segment_audit(given_rows, given_summary, confusion_rows, checks)
    old = _historical_event_detail_audit(old_detail_rows, given_summary, checks)
    boot = _bootstrap_audit(auto_result, bootstrap_history, checks, seed=bootstrap_seed, draws=bootstrap_draws)

    # 结构性数据事实（独立于历史数字）
    labels = load_rep_labels(manifest)
    n_ref = len(labels)
    n_flagged = sum(1 for x in labels if x["flag"])
    _add_check(checks, "reference_row_count", n_ref == 3173, {"n_ref": n_ref})
    _add_check(checks, "artifact_flag_count", n_flagged == 57, {"flagged": n_flagged})
    _add_check(checks, "auto_prediction_total_rows", len(auto_rows) == 9310, {"rows": len(auto_rows)})
    _add_check(checks, "given_prediction_total_rows", len(given_rows) == 22211, {"rows": len(given_rows)})
    _add_check(checks, "given_prediction_rows_per_mode", all(v == 3173 for v in
        {m: sum(1 for x in given_rows if x["mode"] == m) for m in HISTORICAL_MODES}.values()),
        {m: sum(1 for x in given_rows if x["mode"] == m) for m in HISTORICAL_MODES})

    passed = sum(1 for c in checks if c["pass"])
    report: dict[str, Any] = {
        "schema_version": AUDIT_SCHEMA_VERSION,
        "module_version": MODULE_VERSION,
        "evidence_level": "saved_prediction_offline_audit",
        "evidence_statement": "已有逐次保存预测的离线复核；不是重训、不是因果实时回放、不是端侧、不是独立实测",
        "retraining": {
            "performed": False,
            "scope": "retraining_not_run",
            "reason": "本批只复核已有逐次记录；未重新拟合 A08/A10 模型，固定模型区间不能当作重训区间",
        },
        "inputs": {
            "data_root": str(d),
            "research_root": str(r),
            "sessions_csv": str(manifest.sessions_csv),
            "sessions_csv_sha256": manifest.source_sha256["sessions.csv"],
            "auto_predictions": str(auto_path),
            "auto_predictions_sha256": _sha256(auto_path),
            "given_predictions": str(given_path),
            "given_predictions_sha256": _sha256(given_path),
            "reps_csv": str(d / "右大臂五动作训练记录" / "五动作_分析结果" / "逐次动作指标.csv"),
            "reps_csv_sha256": _sha256(d / "右大臂五动作训练记录" / "五动作_分析结果" / "逐次动作指标.csv"),
            "historical_summaries_are_compared_not_used_as_predictions": True,
        },
        "required_numbers": required,
        "auto_segment": {
            "detectors": auto_result["detectors"],
            "results": auto_result["results"],
            "boundary_flag_agreement": auto_result["boundary_compare"],
        },
        "given_segment": given,
        "historical_event_detail_check": old,
        "bootstrap": boot,
        "bootstrap_scope": FIXED_MODEL_SCOPE,
        "retraining_scope": "retraining_not_run",
        "checks": checks,
        "checks_summary": {"total": len(checks), "passed": passed, "failed": len(checks) - passed},
        "ok": passed == len(checks),
    }
    if collect_details:
        report["details"] = details
    return report


def write_details_csv(details: Iterable[Mapping[str, Any]], path: str | Path) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(DETAIL_COLUMNS), extrasaction="ignore")
        w.writeheader()
        for d in details:
            w.writerow(d)
    return out


def write_bootstrap_history_ci(report: Mapping[str, Any], path: str | Path) -> Path:
    """把按人重抽的结果写成可读 CSV。"""

    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    rows = []
    for comp in report.get("bootstrap", {}).get("paired_comparisons", []):
        for engine in ("numpy_pcg64", "stdlib"):
            res = comp.get(engine)
            if not res:
                continue
            rows.append(
                {
                    "comparison": f"{comp['base']['detector']}:{comp['base']['code']} minus {comp['compared']['detector']}:{comp['compared']['code']}",
                    "engine": engine,
                    "scope": res.get("scope"),
                    "unit": res.get("unit"),
                    "seed": res.get("seed"),
                    "draws": res.get("draws"),
                    "point": res.get("point"),
                    "ci_low": res.get("ci_low"),
                    "ci_high": res.get("ci_high"),
                    "retraining_performed": res.get("retraining_performed", False),
                }
            )
    fields = ["comparison", "engine", "scope", "unit", "seed", "draws", "point", "ci_low", "ci_high", "retraining_performed"]
    with out.open("w", encoding="utf-8-sig", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    return out


__all__ = [
    "AUTO_PREDICTIONS_REL",
    "AUDIT_SCHEMA_VERSION",
    "DEFAULT_DATA_ROOT",
    "DEFAULT_RESEARCH_ROOT",
    "run_saved_prediction_audit",
    "write_bootstrap_history_ci",
    "write_details_csv",
]
