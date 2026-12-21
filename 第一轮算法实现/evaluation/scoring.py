"""A03 独立评分：配对明细 -> 逐场/分组/总体指标。

支持两类记录（可混合）：
* 事件配对行（``match_events`` 的 MatchResult / 其 rows / 历史 事件匹配明细.csv）
* 逐次分类记录（actual/predicted，可选 probabilities）

所有比例都返回显式的分子、分母与不可用原因；空集/零分母返回 ``None`` +
``reason``，不把缺失伪装为 0。所有 timing 误差单位 ms，符号为
``prediction - reference``；P95 用排序绝对误差的线性插值（Hyndman–Fan 7）。

证据边界：本函数不训练模型、不读预测文件、不改任何输入。它只对给定保存
预测做算术汇总；固定模型重抽见 ``evaluation.bootstrap``。
"""

from __future__ import annotations

import math
import statistics
from collections import Counter, defaultdict
from typing import Any, Iterable, Mapping, Sequence

from .matching import EvaluationError, MATCH_ROW_TYPE, MatchResult

SCORE_SCHEMA_VERSION = "a03.score.v1"
MODULE_VERSION = "A03-B2-R1"
EVENT_ROW_TYPE = "a03.event_match"
CLASSIFICATION_ROW_TYPE = "a03.classification_record"

ACTUAL_KEYS = ("actual_class", "reference_class", "true_class", "actual", "truth", "label", "exercise")
PREDICTED_KEYS = ("predicted_class", "prediction", "predicted", "pred_class", "pred")
PROB_KEYS = ("probabilities", "class_probabilities", "scores")


def _first(row: Mapping[str, Any], keys: Sequence[str]) -> Any:
    for k in keys:
        if k in row and row[k] is not None and row[k] != "":
            return row[k]
    return None


def _float_or_none(v: Any) -> float | None:
    if v is None or v == "":
        return None
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(x):
        return None
    return x


def _ratio(num: float, den: float) -> float | None:
    if den is None or den <= 0:
        return None
    return num / den


def percentile_linear(sorted_values: Sequence[float], q: float) -> float | None:
    """线性插值百分位（numpy/pandas 默认, Hyndman–Fan 7）。values 须已排序。"""

    n = len(sorted_values)
    if n == 0:
        return None
    if n == 1:
        return float(sorted_values[0])
    pos = (n - 1) * q
    lo = int(math.floor(pos))
    hi = int(math.ceil(pos))
    if lo == hi:
        return float(sorted_values[lo])
    frac = pos - lo
    return float(sorted_values[lo] + (sorted_values[hi] - sorted_values[lo]) * frac)


def _error_stats(values: Sequence[float], *, missing_reason: str | None = None) -> dict[str, Any]:
    vals = [float(v) for v in values if v is not None and math.isfinite(float(v))]
    n = len(vals)
    if n == 0:
        return {
            "n": 0,
            "unit": "ms",
            "sign_convention": "prediction_minus_reference",
            "mae_ms": None,
            "p95_abs_ms": None,
            "bias_ms": None,
            "max_abs_ms": None,
            "median_abs_ms": None,
            "p95_method": "linear_interpolation_sorted_abs_error",
            "reason": missing_reason or "no_matched_pairs",
        }
    abs_sorted = sorted(abs(v) for v in vals)
    return {
        "n": n,
        "unit": "ms",
        "sign_convention": "prediction_minus_reference",
        "mae_ms": sum(abs_sorted) / n,
        "p95_abs_ms": percentile_linear(abs_sorted, 0.95),
        "bias_ms": sum(vals) / n,
        "max_abs_ms": max(abs_sorted),
        "median_abs_ms": percentile_linear(abs_sorted, 0.5),
        "p95_method": "linear_interpolation_sorted_abs_error",
    }


def _metric_triplet(tp: int, n_ref: int, n_pred: int) -> dict[str, Any]:
    """标准二分类计数 -> precision/recall/F1，显式分母。

    fn = n_ref - tp; fp = n_pred - tp.
    precision = tp / n_pred（n_pred = tp+fp）;
    recall    = tp / n_ref（n_ref = tp+fn）;
    f1        = 2*tp / (n_ref+n_pred) = 2tp/(2tp+fp+fn).
    """

    fn = n_ref - tp
    fp = n_pred - tp
    precision = _ratio(tp, tp + fp)
    recall = _ratio(tp, tp + fn)
    f1 = _ratio(2 * tp, n_ref + n_pred)
    reasons = {}
    if precision is None:
        reasons["precision"] = "zero_denominator_tp_plus_fp"
    if recall is None:
        reasons["recall"] = "zero_denominator_tp_plus_fn"
    if f1 is None:
        reasons["f1"] = "zero_denominator_n_ref_plus_n_pred"
    return {
        "tp": tp,
        "fn": fn,
        "fp": fp,
        "precision": precision,
        "recall": recall,
        "f1": f1,
        "f1_numerator": 2 * tp,
        "f1_denominator": n_ref + n_pred,
        "denominators": {
            "precision": tp + fp,
            "recall": tp + fn,
            "f1": n_ref + n_pred,
        },
        "formula_f1": "2*tp/(n_ref+n_pred)",
        "unavailable_reasons": reasons,
    }


def _bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        return v.strip().lower() in {"true", "1", "yes", "y", "t"}
    return bool(v)


def _is_event_row(row: Mapping[str, Any]) -> bool:
    rt = row.get("record_type", row.get("kind"))
    if rt in (MATCH_ROW_TYPE, EVENT_ROW_TYPE, "event", "event_match"):
        return True
    if rt in (CLASSIFICATION_ROW_TYPE, "classification", "classification_record"):
        return False
    event_keys = {"status", "boundary_ok", "start_error_ms", "reference_index", "match_id", "reference_id", "prediction_id"}
    if any(k in row for k in event_keys):
        return True
    if any(k in row for k in PREDICTED_KEYS) or any(k in row for k in ACTUAL_KEYS):
        return False
    return False


def _session_key(row: Mapping[str, Any]) -> str | None:
    sid = row.get("session_id")
    if sid is not None and sid != "":
        return str(sid)
    if row.get("subject") is not None and row.get("exercise") is not None:
        return f"{row.get('subject')}:{row.get('exercise')}"
    if row.get("session") is not None:
        return str(row["session"])
    return None


def _norm_event_row(row: Mapping[str, Any], start_tol: float, end_tol: float) -> dict[str, Any]:
    raw_status = str(row.get("status", "")).strip()
    low = raw_status.lower()
    # has_ref/has_pred 有显式 reference_id/prediction_id 字段时以它为准（None 表示缺侧）。
    if "reference_id" in row:
        has_ref = row.get("reference_id") not in (None, "")
    else:
        has_ref = low in {"tp", "tail", "fn"} or bool(raw_status == "TP" or raw_status == "FN")
    if "prediction_id" in row:
        has_pred = row.get("prediction_id") not in (None, "")
    else:
        has_pred = low in {"tp", "tail", "fp"} or raw_status in {"TP", "FP"}
    rejected = low in {"rejected", "refused", "abstained", "refusal"} or _bool(row.get("rejected", False)) or _bool(row.get("refused", False))
    if "reject_reason" in row and row.get("reject_reason"):
        rejected = True
    if "reference_id" not in row and "prediction_id" not in row:
        # 历史大写状态: TP/FN 有参照；TP/FP 有预测
        has_ref = raw_status in {"TP", "FN", "tp", "tail", "fn"}
        has_pred = raw_status in {"TP", "FP", "tp", "tail", "fp", "rejected"}
    if rejected:
        has_ref = False if ("reference_id" in row and row.get("reference_id") is None) else has_ref
        has_pred = True
    if not has_ref and not has_pred:
        raise EvaluationError("unrecognized_event_row", "event row has neither reference nor prediction side")

    matched = low in {"tp", "tail"} or raw_status == "TP"
    if rejected:
        matched = False
    s_err = _float_or_none(_first(row, ("start_error_ms", "on_error_ms", "start_err_ms", "on_err_ms")))
    e_err = _float_or_none(_first(row, ("end_error_ms", "off_error_ms", "end_err_ms", "off_err_ms")))
    t_err = _float_or_none(_first(row, ("turn_error_ms", "ecc_error_ms", "turn_err_ms")))
    bfield = row.get("boundary_ok")
    if rejected:
        state = "rejected"
        boundary = None
    elif matched:
        if isinstance(bfield, bool):
            boundary = bfield
        else:
            boundary = low != "tail"
        if s_err is not None and e_err is not None:
            boundary = bool(abs(s_err) <= start_tol and abs(e_err) <= end_tol)
        state = "tp" if boundary else "tail"
    else:
        boundary = False
        state = "fn" if has_ref else "fp"
    # class_scored 是本组是否评估过联合成功；缺类别时 joint 汇总应不可用。
    if "class_scored" in row:
        cs = _bool(row.get("class_scored"))
    else:
        cs = row.get("class_correct") is not None
    cc = row.get("class_correct")
    if cc is not None:
        cc = _bool(cc) if isinstance(cc, (bool, int, str)) else cc
        if not isinstance(cc, bool):
            cc = None
    joint = row.get("joint_success")
    if joint is not None:
        joint = _bool(joint)
    if cs and cc is not None and state in {"tp", "tail"}:
        joint = bool(state == "tp" and cc is True)
    elif cs and state in {"fn", "fp"}:
        joint = False
    reason = row.get("reject_reason") or row.get("reason")
    return {
        "state": state,
        "has_ref": has_ref,
        "has_pred": has_pred,
        "rejected": rejected,
        "matched": state in {"tp", "tail"},
        "boundary_ok": boundary,
        "start_matched": state in {"tp", "tail"},
        "start_error_ms": s_err,
        "end_error_ms": e_err,
        "turn_error_ms": t_err,
        "class_scored": cs,
        "class_correct": cc,
        "joint_success": joint,
        "reason": str(reason) if reason is not None else None,
        "reject_reason": row.get("reject_reason") or (row.get("reason") if rejected else None),
        "session_key": _session_key(row),
        "reference_class": row.get("reference_class", row.get("actual_class")),
        "predicted_class": row.get("predicted_class"),
        "reference_id": row.get("reference_id"),
        "prediction_id": row.get("prediction_id"),
    }


def _event_metrics(rows: Sequence[Mapping[str, Any]], *, start_tol: float, end_tol: float) -> dict[str, Any]:
    norm = [_norm_event_row(r, start_tol, end_tol) for r in rows]
    n_ref = sum(1 for r in norm if r["has_ref"])
    n_pred_raw = sum(1 for r in norm if r["has_pred"])
    n_rej = sum(1 for r in norm if r["state"] == "rejected")
    n_pred = n_pred_raw - n_rej
    matched = sum(1 for r in norm if r["matched"])
    boundary_tp = sum(1 for r in norm if r["state"] == "tp")
    tail = sum(1 for r in norm if r["state"] == "tail")
    class_scored = any(r["class_scored"] for r in norm)
    if class_scored:
        joint_tp = sum(1 for r in norm if r["state"] == "tp" and r["class_correct"] is True)
    else:
        joint_tp = None

    counts = {
        "n_ref": n_ref,
        "n_pred": n_pred,
        "n_pred_raw": n_pred_raw,
        "n_pred_rejected": n_rej,
        "start_matched": matched,
        "start_tp": matched,
        "start_fn": n_ref - matched,
        "start_fp": n_pred - matched,
        "double_boundary_tp": boundary_tp,
        "tail": tail,
        "double_boundary_fn": n_ref - boundary_tp,
        "double_boundary_fp": n_pred - boundary_tp,
        "class_scored": class_scored,
        "joint_tp": joint_tp,
        "joint_fn": None if not class_scored else n_ref - joint_tp,
        "joint_fp": None if not class_scored else n_pred - joint_tp,
    }

    start = _metric_triplet(matched, n_ref, n_pred)
    boundary = _metric_triplet(boundary_tp, n_ref, n_pred)
    if class_scored:
        joint = _metric_triplet(joint_tp, n_ref, n_pred)
        joint["available"] = True
    else:
        joint = {
            "tp": None,
            "fn": None,
            "fp": None,
            "precision": None,
            "recall": None,
            "f1": None,
            "f1_numerator": None,
            "f1_denominator": n_ref + n_pred,
            "denominators": {"precision": None, "recall": None, "f1": n_ref + n_pred},
            "formula_f1": "2*tp/(n_ref+n_pred)",
            "unavailable_reasons": {"joint": "class_not_scored"},
            "available": False,
        }
    start["available"] = True
    boundary["available"] = True

    # timing 在起点匹配成功的已配对事件上计算（含 tail; 不按终点重新择优）
    couple = [r for r in norm if r["matched"]]
    timing = {
        "onset": _error_stats([r["start_error_ms"] for r in couple], missing_reason="no_matched_pairs"),
        "turn": _error_stats(
            [r["turn_error_ms"] for r in couple],
            missing_reason="turn_timestamp_not_provided" if couple else "no_matched_pairs",
        ),
        "offset": _error_stats([r["end_error_ms"] for r in couple], missing_reason="no_matched_pairs"),
    }
    timing["scope"] = "all start-matched pairs, including tail; not re-selected by offset"
    timing["phases"] = {"onset": "向心起点 start_ms", "turn": "换向 ecc_start_ms (仅评分)", "offset": "离心终点 pause_start_ms"}

    # 每场计数 MAE
    by_sess: dict[str, dict[str, int]] = defaultdict(lambda: {"n_ref": 0, "n_pred": 0, "rejected": 0})
    missing_sess = 0
    for r in norm:
        sk = r["session_key"]
        if sk is None:
            missing_sess += 1
            continue
        d = by_sess[sk]
        if r["has_ref"]:
            d["n_ref"] += 1
        if r["has_pred"]:
            if r["rejected"]:
                d["rejected"] += 1
            else:
                d["n_pred"] += 1
    if by_sess:
        per_session = []
        for sk in sorted(by_sess):
            d = by_sess[sk]
            per_session.append(
                {
                    "session_id": sk,
                    "n_ref": d["n_ref"],
                    "n_pred": d["n_pred"],
                    "count_error": d["n_pred"] - d["n_ref"],
                    "count_abs_error": abs(d["n_pred"] - d["n_ref"]),
                    "rejected_predictions": d["rejected"],
                }
            )
        sum_abs = sum(x["count_abs_error"] for x in per_session)
        count_mae = {
            "value": sum_abs / len(per_session),
            "numerator": sum_abs,
            "denominator": len(per_session),
            "unit": "events_per_session",
            "definition": "mean over sessions of abs(n_pred_committed - n_ref)",
            "n_sessions": len(per_session),
            "sessions": per_session,
        }
    else:
        count_mae = {
            "value": None,
            "numerator": None,
            "denominator": 0,
            "unit": "events_per_session",
            "reason": "no_session_identifier",
            "n_sessions": 0,
            "sessions": [],
        }

    coverage_value = _ratio(n_pred, n_pred_raw)
    coverage = {
        "valid_prediction_coverage": {
            "value": coverage_value,
            "numerator": n_pred,
            "denominator": n_pred_raw,
            "reason": None if coverage_value is not None else "zero_denominator",
        },
        "start_matched_share_of_references": {
            "value": _ratio(matched, n_ref),
            "numerator": matched,
            "denominator": n_ref,
            "reason": None if n_ref > 0 else "zero_denominator",
        },
        "matched_with_class_correct": {
            "value": _ratio(joint_tp, n_ref) if class_scored else None,
            "numerator": joint_tp,
            "denominator": n_ref,
            "reason": None if class_scored and n_ref > 0 else ("class_not_scored" if not class_scored else "zero_denominator"),
        },
    }
    rejections = Counter(r.get("reject_reason") or "prediction_rejected" for r in norm if r["rejected"])
    rejection_rate = {
        "value": _ratio(n_rej, n_pred_raw),
        "numerator": n_rej,
        "denominator": n_pred_raw,
        "reason": None if n_pred_raw > 0 else "zero_denominator",
        "definition": "rejected predictions / all raw predictions",
    }

    return {
        "kind": "event",
        "available": True,
        "counts": counts,
        "start": start,
        "double_boundary": boundary,
        "joint": joint,
        "timing_ms": timing,
        "count_mae_per_session": count_mae,
        "coverage": coverage,
        "rejection_rate": rejection_rate,
        "rejected_predictions": {"count": n_rej, "by_reason": dict(sorted(rejections.items()))},
        "error_sign_convention": "prediction_minus_reference",
        "units": {"time": "ms", "count": "events"},
    }


def _norm_class_row(row: Mapping[str, Any]) -> dict[str, Any]:
    actual = _first(row, ACTUAL_KEYS)
    pred = _first(row, PREDICTED_KEYS)
    rejected_flag = False
    for k in ("rejected", "refused", "abstained", "is_rejected"):
        if k in row and _bool(row[k]):
            rejected_flag = True
    if isinstance(pred, str) and pred.strip().lower() in {"rejected", "refused", "abstained", "reject", "refusal", "拒判", "弃权"}:
        rejected_flag = True
    reason = _first(row, ("reject_reason", "refusal_reason", "rejection_reason", "reason")) if rejected_flag else None
    if pred is None or (isinstance(pred, str) and pred.strip() == ""):
        rejected_flag = True
        if reason is None:
            reason = "missing_prediction"
        if row.get("_classification_predicted_missing") is not True:
            pass
    probs = _first(row, PROB_KEYS)
    if not isinstance(probs, Mapping):
        probs = None
    return {
        "actual": None if actual is None or str(actual).strip() == "" else str(actual),
        "pred": None if pred is None or str(pred).strip() == "" else str(pred),
        "rejected": bool(rejected_flag),
        "reject_reason": str(reason) if reason is not None else ("prediction_rejected" if rejected_flag else None),
        "probabilities": dict(probs) if probs is not None else None,
        "session_key": _session_key(row),
    }


def _average_precision(y_true: Sequence[bool], scores: Sequence[float]) -> float | None:
    """One-vs-rest AP（step AP，ties 作为同一阈值组），等于 average_precision_score。"""

    n = len(y_true)
    if n == 0:
        return None
    n_pos = sum(1 for y in y_true if y)
    if n_pos == 0:
        return None
    order = sorted(range(n), key=lambda i: -float(scores[i]))
    tp = fp = 0
    prev_recall = 0.0
    ap = 0.0
    i = 0
    while i < n:
        j = i
        sc = float(scores[order[i]])
        while j < n and float(scores[order[j]]) == sc:
            idx = order[j]
            if y_true[idx]:
                tp += 1
            else:
                fp += 1
            j += 1
        precision = tp / (tp + fp) if tp + fp > 0 else 0.0
        recall = tp / n_pos
        ap += (recall - prev_recall) * precision
        prev_recall = recall
        i = j
    return ap


def _classification_metrics(rows: Sequence[Mapping[str, Any]], classes: Sequence[str] | None) -> dict[str, Any]:
    norm = [_norm_class_row(r) for r in rows]
    n_total = len(norm)
    invalid = sum(1 for r in norm if r["actual"] is None)
    valid = [r for r in norm if r["actual"] is not None]
    answered = [r for r in valid if not r["rejected"] and r["pred"] is not None]
    rejected = [r for r in valid if r["rejected"] or r["pred"] is None]

    observed = set()
    for r in valid:
        observed.add(r["actual"])
        if r["pred"] is not None and not r["rejected"]:
            observed.add(r["pred"])
    if classes is None:
        labels = sorted(observed)
    else:
        labels = list(dict.fromkeys(str(c) for c in classes))
        for c in sorted(observed):
            if c not in labels:
                labels.append(c)
    labels = [c for c in labels if c is not None]

    cm = {a: {p: 0 for p in labels} for a in labels}
    correct = 0
    for r in answered:
        a, p = r["actual"], r["pred"]
        if a not in cm:
            cm[a] = {q: 0 for q in labels}
        if p not in cm[a]:
            # 预测了标签集合外类别：补列
            for aa in cm:
                cm[aa].setdefault(p, 0)
            labels.append(p)
        cm[a][p] += 1
        if a == p:
            correct += 1
    matrix = [[cm[a].get(p, 0) for p in labels] for a in labels]

    support = Counter(r["actual"] for r in answered)
    predicted = Counter(r["pred"] for r in answered)
    total_support = Counter(r["actual"] for r in valid)

    per_class: dict[str, Any] = {}
    f1_defined = []
    for c in labels:
        tp_c = cm.get(c, {}).get(c, 0)
        sup = support.get(c, 0)
        pred_c = predicted.get(c, 0)
        fn_c = sup - tp_c
        fp_c = pred_c - tp_c
        p = _ratio(tp_c, tp_c + fp_c)
        rec = _ratio(tp_c, tp_c + fn_c)
        f1 = _ratio(2 * tp_c, 2 * tp_c + fp_c + fn_c)
        if f1 is not None:
            f1_defined.append(f1)
        per_class[c] = {
            "support": sup,
            "support_total_including_refused": total_support.get(c, 0),
            "predicted": pred_c,
            "tp": tp_c,
            "fp": fp_c,
            "fn": fn_c,
            "precision": p,
            "recall": rec,
            "f1": f1,
            "precision_denominator": tp_c + fp_c,
            "recall_denominator": tp_c + fn_c,
            "f1_denominator": 2 * tp_c + fp_c + fn_c,
        }
    if f1_defined:
        macro_f1 = sum(f1_defined) / len(f1_defined)
    else:
        macro_f1 = None

    # 拒判记作错误时（把 refusal 当漏判）的 macro F1; 只在有效 actual 上。
    refused_as_miss_f1 = []
    for c in labels:
        sup_total = total_support.get(c, 0)
        tp_c = cm.get(c, {}).get(c, 0)
        pred_c = predicted.get(c, 0)
        fn_c = sup_total - tp_c
        fp_c = pred_c - tp_c
        val = _ratio(2 * tp_c, 2 * tp_c + fp_c + fn_c)
        if val is not None:
            refused_as_miss_f1.append(val)
    macro_f1_refusal_as_miss = (
        sum(refused_as_miss_f1) / len(refused_as_miss_f1) if refused_as_miss_f1 else None
    )

    coverage_num = len(answered)
    coverage_den = n_total if n_total > 0 else 0
    coverage_val = _ratio(coverage_num, coverage_den)

    accuracy = _ratio(correct, len(answered))
    if accuracy is None:
        acc_reason = "no_evaluated_predictions" if n_total > 0 else "empty_records"
    else:
        acc_reason = None

    # AP — 缺概率时显式不可用，不伪造。
    ap_per_class: dict[str, Any] = {}
    ap_defined = []
    answered_all_have_probs = len(answered) > 0 and all(r["probabilities"] is not None for r in answered)
    for c in labels:
        if len(answered) == 0:
            ap_per_class[c] = {"ap": None, "n_positive": 0, "reason": "no_evaluated_predictions"}
            continue
        y = [r["actual"] == c for r in answered]
        n_pos = sum(y)
        if n_pos == 0:
            ap_per_class[c] = {"ap": None, "n_positive": 0, "reason": "no_positive_reference"}
            continue
        if not answered_all_have_probs:
            ap_per_class[c] = {"ap": None, "n_positive": n_pos, "reason": "no_probability_scores"}
            continue
        missing_key = any(r["probabilities"] is None or c not in r["probabilities"] for r in answered)
        if missing_key:
            ap_per_class[c] = {"ap": None, "n_positive": n_pos, "reason": "missing_probability_for_class"}
            continue
        scores = [float(r["probabilities"][c]) for r in answered]
        apv = _average_precision(y, scores)
        ap_per_class[c] = {"ap": apv, "n_positive": n_pos, "reason": None if apv is not None else "undefined"}
        if apv is not None:
            ap_defined.append(apv)
    macro_ap = sum(ap_defined) / len(ap_defined) if ap_defined else None
    if len(answered) == 0:
        macro_ap_reason = "no_evaluated_predictions"
    elif not answered_all_have_probs:
        macro_ap_reason = "no_probability_scores"
    elif macro_ap is None:
        macro_ap_reason = "no_class_with_positive_reference"
    else:
        macro_ap_reason = None

    rejections = Counter(r["reject_reason"] or "prediction_rejected" for r in rejected)
    rejection_rate = {
        "value": _ratio(len(rejected), n_total),
        "numerator": len(rejected),
        "denominator": n_total,
        "reason": None if n_total > 0 else "zero_denominator",
        "definition": "rejected (or missing predicted class) records / all records",
    }

    return {
        "kind": "classification",
        "available": True,
        "counts": {
            "n_total": n_total,
            "n_valid_actual": len(valid),
            "n_invalid_actual": invalid,
            "n_answered": len(answered),
            "n_rejected": len(rejected),
            "n_correct": correct,
        },
        "coverage": {
            "value": coverage_val,
            "numerator": coverage_num,
            "denominator": coverage_den,
            "reason": None if coverage_val is not None else "zero_denominator",
            "definition": "non-rejected predictions with a predicted class / all records",
        },
        "accuracy": accuracy,
        "accuracy_reason": acc_reason,
        "accuracy_denominator": len(answered),
        "macro_f1": macro_f1,
        "macro_f1_denominator": {"n_classes_with_f1": len(f1_defined), "labels": labels},
        "macro_f1_refusal_as_miss": macro_f1_refusal_as_miss,
        "per_class": per_class,
        "confusion_matrix": {"labels": labels, "matrix": matrix},
        "ap": {
            "macro": macro_ap,
            "macro_reason": macro_ap_reason,
            "per_class": ap_per_class,
            "definition": "one-vs-rest average precision on answered predictions (step AP, ties grouped)",
            "probability_source": "records[].probabilities[class]",
        },
        "rejection_rate": rejection_rate,
        "rejected_predictions": {"count": len(rejected), "by_reason": dict(sorted(rejections.items()))},
        "error_sign_convention": "not_applicable",
    }


def _empty_block(n_classes: int | None = None) -> dict[str, Any]:
    ev = _event_metrics([], start_tol=500.0, end_tol=500.0)
    cl = _classification_metrics([], classes=[] if n_classes is None else [])
    return {
        "record_count": 0,
        "kinds": [],
        "event": ev,
        "classification": cl,
    }


def _block_for(rows: Sequence[Mapping[str, Any]], *, classes: Sequence[str] | None, start_tol: float, end_tol: float) -> dict[str, Any]:
    ev_rows = [r for r in rows if _is_event_row(r)]
    cl_rows = [r for r in rows if not _is_event_row(r)]
    if not rows:
        b = _empty_block()
        return b
    known_class_keys = ACTUAL_KEYS + PREDICTED_KEYS + PROB_KEYS + ("rejected", "refused", "abstained")
    for r in cl_rows:
        if not any(k in r for k in known_class_keys):
            raise EvaluationError(
                "unrecognized_record",
                f"row has neither event-match fields nor classification fields: keys={sorted(map(str, r))[:10]}",
            )
    block: dict[str, Any] = {
        "record_count": len(rows),
        "kinds": sorted(k for k, v in (("event", ev_rows), ("classification", cl_rows)) if v),
        "event": _event_metrics(ev_rows, start_tol=start_tol, end_tol=end_tol) if ev_rows else None,
        "classification": _classification_metrics(cl_rows, classes) if cl_rows else None,
    }
    return block


def _coerce_records(records: Any) -> list[Mapping[str, Any]]:
    if records is None:
        return []
    if isinstance(records, MatchResult):
        return list(records.rows)
    if isinstance(records, Mapping):
        if "records" in records and isinstance(records["records"], (list, tuple)):
            return list(records["records"])
        if "rows" in records and isinstance(records["rows"], (list, tuple)):
            return list(records["rows"])
        if "pairs" in records and isinstance(records["pairs"], (list, tuple)):
            return list(records["pairs"])
        return [records]
    if isinstance(records, (list, tuple)):
        return list(records)
    if isinstance(records, Iterable):
        return list(records)
    raise EvaluationError("invalid_records", f"records must be a sequence or mapping, got {type(records).__name__}")


def _sort_key(pair: tuple[Any, ...]) -> tuple[str, ...]:
    return tuple("" if v is None else str(v) for v in pair)


def score_predictions(
    records: Any,
    *,
    group_by: Sequence[str] | None = None,
    classes: Sequence[str] | None = None,
    start_tolerance_ms: float = 500.0,
    end_tolerance_ms: float = 500.0,
) -> dict[str, Any]:
    """对保存的配对/分类记录独立评分；不训练、不读文件、无全局状态。

    ``records`` 可为：MatchResult、其 ``rows``、匹配明细的 list[dict]、
    分类记录 list[dict]，或 ``{"rows":[...]}`` / ``{"records":[...]}``。
    分类记录至少含 actual/predicted（别名见 docs/modules/A03.md），可选
    probabilities/class -> float。事件记录来自 ``match_events``。

    ``group_by`` 例：("detector",)、("subject",)、("detector","code")。组按键
    的字符串稳定排序；``overall`` 永远存在。返回值显式包含分母与不可用原因。
    """

    rows = _coerce_records(records)
    group_fields = list(group_by or ())
    block_all = _block_for(rows, classes=classes, start_tol=start_tolerance_ms, end_tol=end_tolerance_ms)
    groups_out: list[dict[str, Any]] = []
    if group_fields:
        buckets: dict[tuple[Any, ...], list[Mapping[str, Any]]] = defaultdict(list)
        for r in rows:
            m = r if isinstance(r, Mapping) else {}
            key = tuple(m.get(f) for f in group_fields)
            buckets[key].append(r)
        for key in sorted(buckets, key=_sort_key):
            sub = buckets[key]
            groups_out.append(
                {
                    "key": {f: (None if v is None else v) for f, v in zip(group_fields, key)},
                    "record_count": len(sub),
                    "metrics": _block_for(sub, classes=classes, start_tol=start_tolerance_ms, end_tol=end_tolerance_ms),
                }
            )
    return {
        "schema_version": SCORE_SCHEMA_VERSION,
        "module_version": MODULE_VERSION,
        "record_count": len(rows),
        "group_by": group_fields,
        "class_order": list(classes) if classes is not None else None,
        "overall": block_all,
        "groups": groups_out,
        "tolerances_ms": {"start": float(start_tolerance_ms), "end": float(end_tolerance_ms)},
        "error_sign_convention": "prediction_minus_reference",
        "units": {"time": "ms"},
    }


def score_classification(
    records: Any,
    *,
    classes: Sequence[str] | None = None,
    group_by: Sequence[str] | None = None,
) -> dict[str, Any]:
    """分类记录专用便捷入口（与 score_predictions 的 classification 块相同）。"""

    rows = _coerce_records(records)
    # 转成 classification 记录类型，避免含 exercise/prediction 的旧表被误判为事件。
    forced = []
    for r in rows:
        d = dict(r)
        d["record_type"] = CLASSIFICATION_ROW_TYPE
        forced.append(d)
    return score_predictions(forced, group_by=group_by, classes=classes)


__all__ = [
    "CLASSIFICATION_ROW_TYPE",
    "EVENT_ROW_TYPE",
    "MODULE_VERSION",
    "SCORE_SCHEMA_VERSION",
    "percentile_linear",
    "score_classification",
    "score_predictions",
]
