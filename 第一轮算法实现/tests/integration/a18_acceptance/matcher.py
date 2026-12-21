"""A18 独立事件匹配器（验收 oracle，不是 A03 的产品实现）。

本模块只依据任务书 §2.2 的口径重新实现一遍事件匹配，**不导入也不调用**
``evaluation``/``datasets``/``smartmuscle`` 中的任何配对逻辑。A18 用它独立
计算期望值和实际值；A03 的 ``match_events`` 只作为被验收对象在别处对照。

口径（任务书 §2.2 原文的机器化）::

    按场用起点误差 ≤ 500 ms 的 (误差, 参考序号, 预测序号) 排序贪心唯一配对，
    再检查终点 ≤ 500 ms 和类别。

1. 每一场独立匹配；参考与预测都用输入序列的下标作为 ``reference_index`` /
   ``prediction_index``，不重排输入（调用方按原始文件行序分组）。
2. 候选三元组为 ``(abs(pred.start - ref.start), ref_index, pred_index)``，
   只保留起点误差 ≤ ``start_tolerance_ms``（含等号），按元组升序。
3. 贪心依次占用：参考或预测任一已被占用就跳过，采用即锁定，不因终点/类别
   重新配对，也不为了最大化成功数做全局最优配对。
4. 已配对事件再判终点：``abs(pred.end - ref.end) <= end_tolerance_ms``（含等号）。
   起点中、终点不中 -> ``tail``；起点匹配但终点匹配在双边界 F1 中同时算
   FN+FP，不另造第三种事件计数。
5. 联合成功要求边界成功且类别相同（``class_correct is True``）。
6. 拒判预测（``rejected=True``、``status in {rejected, refused, abstained}`` 或
   非空 reject_reason）不进入候选池，单独记为 ``rejected``，不算 FP/TP。
7. 误差一律 ``prediction - reference``（有符号 ms）；FN/FP/拒判行的误差是
   ``None``，绝不以 0 填充。

输入是纯 Mapping 序列。字段使用 A18 的规范名字：参考 ``reference_id``、
``start_ms``、``end_ms``、``class_label``；预测 ``prediction_id``、``start_ms``、
``end_ms``、``predicted_class``、可选 ``rejected`` / ``reject_reason`` / ``status``。
本模块不读文件、不写文件、无状态、无 reset；非法输入抛 ``AcceptanceMatchError``
（带稳定 ``code``），不返回半份结果。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Iterable, Mapping, Sequence

MATCH_SCHEMA_VERSION = "a18.acceptance.match.v1"
DEFAULT_START_TOLERANCE_MS = 500.0
DEFAULT_END_TOLERANCE_MS = 500.0
ERROR_SIGN = "prediction_minus_reference_ms"
TIE_BREAK = "(abs_start_error_ms, reference_index, prediction_index) ascending; greedy one-to-one"


class AcceptanceMatchError(ValueError):
    """独立匹配器的输入/参数错误；``code`` 稳定可供缺陷记录引用。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def _is_sequence(value: Any) -> bool:
    return isinstance(value, Sequence) and not isinstance(value, (str, bytes, bytearray))


def _number(value: Any, *, field: str, where: str) -> float:
    if isinstance(value, bool) or value is None:
        raise AcceptanceMatchError("invalid_event_time", f"{where}.{field} is not a number: {value!r}")
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise AcceptanceMatchError("invalid_event_time", f"{where}.{field} is not numeric: {value!r}") from exc
    if not math.isfinite(number):
        raise AcceptanceMatchError("invalid_event_time", f"{where}.{field} is not finite: {value!r}")
    return number


def _text_or_none(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return str(value)


def _prediction_rejection(raw: Mapping[str, Any]) -> tuple[bool, str | None]:
    reason = _text_or_none(raw.get("reject_reason"))
    status = raw.get("status")
    flagged = bool(raw.get("rejected")) or (
        isinstance(status, str) and status.strip().lower() in {"rejected", "refused", "abstained", "reject", "refusal"}
    )
    if reason is not None:
        flagged = True
    if flagged and reason is None:
        reason = "prediction_rejected"
    return flagged, reason


@dataclass(frozen=True)
class _Event:
    index: int
    identifier: str
    start_ms: float
    end_ms: float
    class_label: str | None
    rejected: bool = False
    reject_reason: str | None = None


def _coerce_events(
    raw_events: Any,
    *,
    role: str,
    start_tolerance_ms: float,
) -> list[_Event]:
    if isinstance(raw_events, Mapping) and isinstance(raw_events.get("events"), (list, tuple)):
        raw_events = raw_events["events"]
    if not _is_sequence(raw_events):
        raise AcceptanceMatchError("invalid_events", f"{role} must be an iterable of event mappings")
    events: list[_Event] = []
    seen_ids: set[str] = set()
    for i, raw in enumerate(raw_events):
        where = f"{role}[{i}]"
        if not isinstance(raw, Mapping):
            raise AcceptanceMatchError("invalid_event", f"{where} must be a mapping")
        start_raw = raw.get("start_ms")
        end_raw = raw.get("end_ms")
        if start_raw is None:
            raise AcceptanceMatchError("missing_event_start", f"{where} lacks start_ms")
        if end_raw is None:
            raise AcceptanceMatchError("missing_event_end", f"{where} lacks end_ms")
        start = _number(start_raw, field="start_ms", where=where)
        end = _number(end_raw, field="end_ms", where=where)
        if end <= start:
            raise AcceptanceMatchError(
                "invalid_event_interval", f"{where} end_ms must be > start_ms; got start={start}, end={end}"
            )
        if role == "reference":
            identifier = _text_or_none(raw.get("reference_id")) or f"ref-{i:06d}"
            class_label = _text_or_none(raw.get("class_label", raw.get("exercise")))
            rejected, reject_reason = False, None
            if bool(raw.get("rejected")):
                raise AcceptanceMatchError("reference_rejected", f"{where} is marked rejected; references are truth")
        else:
            identifier = _text_or_none(raw.get("prediction_id")) or f"pred-{i:06d}"
            class_label = _text_or_none(raw.get("predicted_class"))
            rejected, reject_reason = _prediction_rejection(raw)
        if identifier in seen_ids:
            raise AcceptanceMatchError("duplicate_event_id", f"duplicate {role} id {identifier!r} in one match unit")
        seen_ids.add(identifier)
        events.append(
            _Event(
                index=i,
                identifier=identifier,
                start_ms=start,
                end_ms=end,
                class_label=class_label,
                rejected=rejected,
                reject_reason=reject_reason,
            )
        )
    return events


def _f1_block(tp: int, n_ref: int, n_pred: int) -> dict[str, Any]:
    denominator = n_ref + n_pred
    if denominator == 0:
        return {
            "tp": tp,
            "n_ref": n_ref,
            "n_pred": n_pred,
            "numerator": 0,
            "denominator": 0,
            "value": None,
            "reason": "denominator_zero",
        }
    numerator = 2 * tp
    return {
        "tp": tp,
        "n_ref": n_ref,
        "n_pred": n_pred,
        "numerator": numerator,
        "denominator": denominator,
        "value": float(Fraction(numerator, denominator)),
        "reason": None,
    }


@dataclass(frozen=True)
class IndependentMatchResult:
    """独立匹配结果：逐行明细 + 显式计数 + 精确分子分母的 F1。"""

    rows: tuple[dict[str, Any], ...]
    counts: dict[str, Any]
    f1: dict[str, Any]
    config: dict[str, Any]
    class_scored: bool

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": MATCH_SCHEMA_VERSION,
            "record_type": "a18.acceptance.match_row",
            "class_scored": self.class_scored,
            "config": dict(self.config),
            "counts": dict(self.counts),
            "f1": dict(self.f1),
            "rows": [dict(row) for row in self.rows],
        }

    def rows_as_dicts(self) -> list[dict[str, Any]]:
        return [dict(row) for row in self.rows]

    def __iter__(self):
        return iter(self.rows)

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, key):
        if isinstance(key, str):
            if key in ("rows", "counts", "f1", "config", "class_scored"):
                return getattr(self, key)
            raise KeyError(key)
        return self.rows[key]


def match_events_independent(
    references: Iterable[Mapping[str, Any]],
    predictions: Iterable[Mapping[str, Any]],
    *,
    start_tolerance_ms: float = DEFAULT_START_TOLERANCE_MS,
    end_tolerance_ms: float = DEFAULT_END_TOLERANCE_MS,
    require_class: bool | None = None,
) -> IndependentMatchResult:
    """按任务书 §2.2 的贪心规则独立匹配一段（通常是一场）事件。

    参数
    ----
    references, predictions:
        事件 Mapping 的可迭代对象；时间单位毫秒（会话 ms），不能是 bool/NaN/Inf，
        ``end_ms > start_ms``。重复 id 报错。预测可带 ``rejected`` /
        ``reject_reason`` / ``status``。
    start_tolerance_ms, end_tolerance_ms:
        非负毫秒容差，默认 500.0，含等号。
    require_class:
        ``None`` 默认：任一事件带类别即评联合；``True`` 强制评联合（缺类别
        视为不成功）；``False`` 仅评边界、joint 字段为 None。

    返回 ``IndependentMatchResult``：``rows`` / ``counts`` / ``f1`` / ``config`` /
    ``class_scored``。无状态、无 reset、不改输入。非法输入抛
    ``AcceptanceMatchError``（``code``: invalid_tolerance / invalid_events /
    missing_event_start / missing_event_end / invalid_event_time /
    invalid_event_interval / duplicate_event_id / reference_rejected）。
    """
    if (
        isinstance(start_tolerance_ms, bool)
        or isinstance(end_tolerance_ms, bool)
        or not isinstance(start_tolerance_ms, (int, float))
        or not isinstance(end_tolerance_ms, (int, float))
        or not math.isfinite(float(start_tolerance_ms))
        or not math.isfinite(float(end_tolerance_ms))
        or start_tolerance_ms < 0
        or end_tolerance_ms < 0
    ):
        raise AcceptanceMatchError("invalid_tolerance", "tolerances must be finite numbers >= 0 ms")
    start_tolerance_ms = float(start_tolerance_ms)
    end_tolerance_ms = float(end_tolerance_ms)

    refs = _coerce_events(references, role="reference", start_tolerance_ms=start_tolerance_ms)
    preds = _coerce_events(predictions, role="prediction", start_tolerance_ms=start_tolerance_ms)

    eligible = [p for p in preds if not p.rejected]
    rejected = [p for p in preds if p.rejected]

    any_class = any(r.class_label is not None for r in refs) or any(p.class_label is not None for p in eligible)
    class_scored = bool(require_class) if require_class is not None else any_class

    # 候选三元组 (abs start error, ref index, pred index)，只保留 ≤ 起点容差者。
    candidates: list[tuple[float, int, int]] = []
    for ref in refs:
        for pred in eligible:
            error = abs(pred.start_ms - ref.start_ms)
            if error <= start_tolerance_ms:
                candidates.append((error, ref.index, pred.index))
    candidates.sort(key=lambda item: (item[0], item[1], item[2]))

    ref_to_pred: dict[int, int] = {}
    used_pred: set[int] = set()
    for _error, ref_index, pred_index in candidates:
        if ref_index in ref_to_pred or pred_index in used_pred:
            continue
        ref_to_pred[ref_index] = pred_index
        used_pred.add(pred_index)
    pred_by_index = {pred.index: pred for pred in preds}

    rows: list[dict[str, Any]] = []

    def base_row(
        *, status: str, ref: _Event | None = None, pred: _Event | None = None, reason: str | None = None
    ) -> dict[str, Any]:
        return {
            "record_type": "a18.acceptance.match_row",
            "status": status,
            "reference_id": ref.identifier if ref else None,
            "prediction_id": pred.identifier if pred else None,
            "reference_index": ref.index if ref else None,
            "prediction_index": pred.index if pred else None,
            "ref_class": ref.class_label if ref else None,
            "pred_class": pred.class_label if pred else None,
            "start_error_ms": None,
            "end_error_ms": None,
            "start_ok": None,
            "end_ok": None,
            "boundary_ok": None,
            "class_correct": None,
            "joint_success": None if not class_scored else False,
            "reason": reason,
            "reject_reason": pred.reject_reason if pred and pred.rejected else None,
        }

    for ref in refs:
        pred_index = ref_to_pred.get(ref.index)
        if pred_index is None:
            row = base_row(status="fn", ref=ref, reason="no_matching_prediction_start_within_tolerance")
            rows.append(row)
            continue
        pred = pred_by_index[pred_index]
        start_error = pred.start_ms - ref.start_ms
        end_error = pred.end_ms - ref.end_ms
        start_ok = abs(start_error) <= start_tolerance_ms
        end_ok = abs(end_error) <= end_tolerance_ms
        boundary_ok = bool(start_ok and end_ok)
        row = base_row(status="tp" if boundary_ok else "tail", ref=ref, pred=pred)
        row.update(
            {
                "start_error_ms": start_error,
                "end_error_ms": end_error,
                "start_ok": bool(start_ok),
                "end_ok": bool(end_ok),
                "boundary_ok": boundary_ok,
            }
        )
        if class_scored:
            if ref.class_label is None or pred.class_label is None:
                class_correct: bool | None = None
                if boundary_ok:
                    row["reason"] = "missing_class"
            else:
                class_correct = ref.class_label == pred.class_label
                if boundary_ok and not class_correct:
                    row["reason"] = "wrong_class"
            row["class_correct"] = class_correct
            row["joint_success"] = bool(boundary_ok and class_correct is True)
        if not boundary_ok:
            row["reason"] = "end_out_of_tolerance"
        rows.append(row)

    for pred in eligible:
        if pred.index in used_pred:
            continue
        rows.append(
            base_row(status="fp", pred=pred, reason="no_matching_reference_start_within_tolerance")
        )
    for pred in rejected:
        row = base_row(status="rejected", pred=pred, reason=pred.reject_reason)
        row["joint_success"] = None
        rows.append(row)

    n_ref = len(refs)
    n_pred = len(eligible)
    n_pred_raw = len(preds)
    start_matched = sum(1 for row in rows if row["status"] in ("tp", "tail"))
    double_boundary_tp = sum(1 for row in rows if row["status"] == "tp")
    tail = sum(1 for row in rows if row["status"] == "tail")
    joint_tp = sum(1 for row in rows if row["status"] == "tp" and row["class_correct"] is True) if class_scored else None

    counts: dict[str, Any] = {
        "n_ref": n_ref,
        "n_pred": n_pred,
        "n_pred_raw": n_pred_raw,
        "n_pred_rejected": len(rejected),
        "start_matched": start_matched,
        "start_fn": n_ref - start_matched,
        "start_fp": n_pred - start_matched,
        "double_boundary_tp": double_boundary_tp,
        "tail": tail,
        "double_boundary_fn": n_ref - double_boundary_tp,
        "double_boundary_fp": n_pred - double_boundary_tp,
        "class_scored": class_scored,
        "joint_tp": joint_tp,
        "joint_fn": None if not class_scored else n_ref - joint_tp,
        "joint_fp": None if not class_scored else n_pred - joint_tp,
        "class_correct_on_boundary": (
            None
            if not class_scored
            else sum(1 for row in rows if row["status"] == "tp" and row["class_correct"] is True)
        ),
    }

    f1: dict[str, Any] = {
        "start": _f1_block(start_matched, n_ref, n_pred),
        "double_boundary": _f1_block(double_boundary_tp, n_ref, n_pred),
        "joint": _f1_block(joint_tp, n_ref, n_pred) if class_scored else None,
    }

    config = {
        "start_tolerance_ms": start_tolerance_ms,
        "end_tolerance_ms": end_tolerance_ms,
        "tie_break": TIE_BREAK,
        "error_sign": ERROR_SIGN,
        "greedy": True,
        "class_scored": class_scored,
        "independent_implementation": "A18 tests/integration/a18_acceptance/matcher.py",
    }
    return IndependentMatchResult(
        rows=tuple(rows), counts=counts, f1=f1, config=config, class_scored=class_scored
    )


__all__ = [
    "AcceptanceMatchError",
    "DEFAULT_END_TOLERANCE_MS",
    "DEFAULT_START_TOLERANCE_MS",
    "ERROR_SIGN",
    "IndependentMatchResult",
    "MATCH_SCHEMA_VERSION",
    "TIE_BREAK",
    "match_events_independent",
]
