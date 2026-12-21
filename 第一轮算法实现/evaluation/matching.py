"""A03 事件匹配：起点绝对误差 ≤容差的候选三元组贪心一对一。

规范（任务书 §2.3）
-------------------
1. 对每一场，建立候选三元组 ``(abs(pred.start - ref.start), ref_index, pred_index)``，
   仅保留 ``<= start_tolerance_ms``（默认 500 ms，含等号）；
2. 按三元组升序排序，贪心占用参照端与预测端（一经配对不可复用）；
3. 已配对事件再核对终点：``abs(pred.end - ref.end) <= end_tolerance_ms``；
   **不按终点重新择优**；
4. 起点命中、终点超差 => ``tail``（尾部超差），不是 TP，也不是 FN/FP 之外的
   第三种独立事件——计算双边界 F1 时 tail 同时计入 FN 与 FP；
5. 联合成功还需类别正确（参考类 == 预测类）；无类别信息时 joint 显式不可用；
6. 拒判的预测（``rejected=True`` / 状态 rejected）不进候选池，单独保留一行并
   计拒绝原因；不把它们伪装成 FP 或 TP。

匹配身份与误差符号
------------------
* 每行有 ``reference_id`` / ``prediction_id`` / ``match_id``（配对时两者共享）；
* 误差 = 预测 - 参照，单位 ms；FN/FP/拒判行误差为 None，**不补零**；
* 输出顺序：先按参照索引（命中/tail/FN），再按预测索引（未匹配 FP），
  最后 rejected 预测；所有原始索引保留。
"""

from __future__ import annotations

import bisect
import math
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Sequence

MATCH_SCHEMA_VERSION = "a03.match_result.v1"
MATCH_ROW_TYPE = "a03.event_match"
DEFAULT_START_TOLERANCE_MS = 500.0
DEFAULT_END_TOLERANCE_MS = 500.0


class EvaluationError(ValueError):
    """A03 评估参数/记录错误；``code`` 稳定。"""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


START_KEYS = {
    "ref": ("start_ms", "ref_start_ms", "ref_on_ms", "on_ms", "start"),
    "pred": ("start_ms", "pred_start_ms", "pred_on_ms", "on_ms", "start"),
}
END_KEYS = {
    "ref": ("end_ms", "ref_end_ms", "ref_off_ms", "pause_start_ms", "off_ms", "stop_ms", "stop", "end"),
    "pred": ("end_ms", "pred_end_ms", "pred_off_ms", "off_ms", "stop_ms", "stop", "end"),
}
TURN_KEYS = {
    "ref": ("ecc_start_ms", "ref_ecc_start_ms", "turn_ms", "ref_turn_ms", "ecc_ms"),
    "pred": ("ecc_start_ms", "pred_ecc_start_ms", "turn_ms", "pred_turn_ms", "ecc_ms"),
}
CLASS_KEYS = {
    "ref": ("class_label", "actual_class", "true_class", "true_exercise", "label", "category", "exercise"),
    "pred": ("predicted_class", "class_label", "pred_class", "class", "prediction", "predicted"),
}
TURN_CORE = frozenset(k for keys in TURN_KEYS.values() for k in keys)

_CORE_KEYS = frozenset(
    k
    for d in (START_KEYS, END_KEYS, TURN_KEYS, CLASS_KEYS)
    for keys in d.values()
    for k in keys
) | frozenset(
    {
        "reference_id",
        "prediction_id",
        "event_id",
        "id",
        "candidate_id",
        "rejected",
        "refused",
        "abstained",
        "is_rejected",
        "reject_reason",
        "refusal_reason",
        "rejection_reason",
        "status",
        "boundary_ok",
        "start_ok",
        "end_ok",
        "start_error_ms",
        "end_error_ms",
        "turn_error_ms",
        "reference_class",
        "predicted_class",
        "class_correct",
        "class_scored",
        "joint_success",
        "reference_index",
        "prediction_index",
        "match_id",
        "record_type",
    }
)


def _first_present(mapping: Mapping[str, Any], keys: Sequence[str]) -> Any:
    for k in keys:
        if k in mapping and mapping[k] is not None and mapping[k] != "":
            return mapping[k]
    return None


def _as_mapping(raw: Any) -> Mapping[str, Any]:
    if isinstance(raw, Mapping):
        return raw
    # dataclass / simple object with __dict__
    if hasattr(raw, "__dataclass_fields__"):
        return {f: getattr(raw, f) for f in raw.__dataclass_fields__}
    if hasattr(raw, "__dict__"):
        return vars(raw)
    raise EvaluationError("invalid_event", f"event must be Mapping/dataclass, got {type(raw).__name__}")


def _number(value: Any, *, name: str, where: str) -> float:
    if isinstance(value, bool):
        raise EvaluationError("invalid_event_time", f"{where}: {name} is a bool, not a time")
    try:
        v = float(value)
    except (TypeError, ValueError) as exc:
        raise EvaluationError("invalid_event_time", f"{where}: {name}={value!r} is not numeric") from exc
    if not math.isfinite(v):
        raise EvaluationError("invalid_event_time", f"{where}: {name}={value!r} is not finite")
    return v


def _reject_info(raw: Mapping[str, Any]) -> tuple[bool, str | None]:
    reason = _first_present(raw, ("reject_reason", "refusal_reason", "rejection_reason"))
    status = raw.get("status")
    flag = False
    for k in ("rejected", "refused", "abstained", "is_rejected"):
        if k in raw and bool(raw[k]):
            flag = True
    if isinstance(status, str) and status.strip().lower() in {"rejected", "refused", "abstained", "reject", "refusal"}:
        flag = True
    if reason is not None and str(reason) != "":
        flag = True
    return flag, (str(reason) if reason is not None and str(reason) != "" else ("prediction_rejected" if flag else None))


def _event_fields(raw: Any, role: str, index: int) -> dict[str, Any]:
    m = _as_mapping(raw)
    start = _first_present(m, START_KEYS[role])
    end = _first_present(m, END_KEYS[role])
    if start is None:
        raise EvaluationError("missing_event_start", f"{role}[{index}] lacks start_ms")
    if end is None:
        raise EvaluationError("missing_event_end", f"{role}[{index}] lacks end_ms")
    s = _number(start, name="start", where=f"{role}[{index}]")
    e = _number(end, name="end", where=f"{role}[{index}]")
    if e <= s:
        raise EvaluationError("invalid_event_interval", f"{role}[{index}] end_ms must be > start_ms; got {s}, {e}")
    turn_raw = _first_present(m, TURN_KEYS[role])
    turn = _number(turn_raw, name="turn", where=f"{role}[{index}]") if turn_raw is not None else None
    cls = _first_present(m, CLASS_KEYS[role])
    if cls is not None and not isinstance(cls, str):
        cls = str(cls)
    if isinstance(cls, str) and cls.strip() == "":
        cls = None
    rejected, reject_reason = _reject_info(m) if role == "pred" else (False, None)
    if role == "ref":
        rid = _first_present(m, ("reference_id", "event_id", "id", "candidate_id"))
        eid = str(rid) if rid is not None else f"ref-{index:06d}"
    else:
        rid = _first_present(m, ("prediction_id", "event_id", "id", "candidate_id"))
        eid = str(rid) if rid is not None else f"pred-{index:06d}"
    meta = {k: v for k, v in m.items() if k not in _CORE_KEYS}
    return {
        "id": eid,
        "start_ms": s,
        "end_ms": e,
        "turn_ms": turn,
        "class_label": cls,
        "rejected": rejected,
        "reject_reason": reject_reason,
        "meta": meta,
        "raw": m,
    }


def _coerce_events(obj: Any, role: str) -> list[dict[str, Any]]:
    if isinstance(obj, Mapping) and "events" in obj and isinstance(obj["events"], (list, tuple)):
        obj = obj["events"]
    if isinstance(obj, (str, bytes)) or not isinstance(obj, Iterable):
        raise EvaluationError("invalid_events", f"{role} must be an iterable of event mappings")
    out = []
    for i, raw in enumerate(obj):
        out.append(_event_fields(raw, role, i))
    return out


@dataclass(frozen=True)
class MatchResult:
    """配对明细 + 显式计数。可迭代行（list(result)）也可用 ``.rows``。

    ``counts`` 的 F1 分母恒为 ``n_ref + n_pred``（n_pred 为未拒判预测数）。
    """

    rows: tuple[dict[str, Any], ...]
    counts: Mapping[str, Any]
    config: Mapping[str, Any]
    class_scored: bool

    def __iter__(self):
        return iter(self.rows)

    def __len__(self) -> int:
        return len(self.rows)

    def __getitem__(self, key):
        if isinstance(key, str):
            if key in ("rows", "counts", "config", "class_scored"):
                return getattr(self, key)
            raise KeyError(key)
        return self.rows[key]

    def to_dict(self) -> dict[str, Any]:
        return {
            "schema_version": MATCH_SCHEMA_VERSION,
            "record_type": MATCH_ROW_TYPE,
            "class_scored": self.class_scored,
            "config": dict(self.config),
            "counts": dict(self.counts),
            "rows": [dict(r) for r in self.rows],
        }

    def rows_as_dicts(self) -> list[dict[str, Any]]:
        return [dict(r) for r in self.rows]


def _make_meta(ref: dict[str, Any] | None, pred: dict[str, Any] | None, context: Mapping[str, Any] | None) -> dict[str, Any]:
    meta: dict[str, Any] = {}
    if ref is not None:
        for k, v in ref["meta"].items():
            meta[k] = v
        # ``exercise`` 同时可作为参照真实类别（CLASS_KEYS），也作为分组元数据保留。
        if "exercise" in ref["raw"] and "exercise" not in meta:
            meta["exercise"] = ref["raw"]["exercise"]
    if pred is not None:
        for k, v in pred["meta"].items():
            if k not in meta:
                meta[k] = v
    if context:
        # context 可带 exercise 等元数据（它同时可能被自动当作 ref 的 class_label）；
        # 核心输出字段在 base_row 里最后 update，不会被 context 覆盖。
        for k, v in context.items():
            meta[k] = v
    return meta


def match_events(
    ref: Sequence[Any],
    pred: Sequence[Any],
    *,
    start_tolerance_ms: float = DEFAULT_START_TOLERANCE_MS,
    end_tolerance_ms: float = DEFAULT_END_TOLERANCE_MS,
    require_class: bool | None = None,
    context: Mapping[str, Any] | None = None,
) -> MatchResult:
    """一场（或任意一个配对单元）事件一对一匹配。

    参数
    ----
    ref, pred : 事件 mapping 序列（也可含 ``events`` 键的 mapping）
        必需字段：起点、终点，单位 ms。
        可识别别名：ref start_ms/ref_on_ms/on_ms/start；
        end_ms/ref_off_ms/pause_start_ms/...；pred start_ms/pred_on_ms/...；
        class_label/actual_class/exercise (ref) 与 predicted_class/class_label/
        prediction (pred)；ecc_start_ms/turn_ms（仅换向评分，不参与命中）。
        可选的 rejected/refused/refuse_reason 等。
    start_tolerance_ms : float, 默认 500 ms，含等号。
    end_tolerance_ms : float, 默认 500 ms，含等号。
    require_class : bool | None
        None = 若输入带任何类别字段则评联合（带缺失类别按失败记）；
        False = 只评边界（joint 不可用）；True = 强制联合（缺类别 = 失败）。
    context : Mapping | None
        附加到每行的元数据（如 session_id/detector/code），不覆盖核心字段。

    返回 MatchResult（见上）。``rows`` 的 status 枚举：
    ``tp``（起点+终点均通过）、``tail``（起点通过终点超差）、``fn``、
    ``fp``、``rejected``。``boundary_ok`` 对未配对/拒判为 None。
    """

    if start_tolerance_ms < 0 or end_tolerance_ms < 0:
        raise EvaluationError("invalid_tolerance", "tolerances must be >= 0 ms")
    refs = _coerce_events(ref, "ref")
    preds = _coerce_events(pred, "pred")
    for role, evs in (("ref", refs), ("pred", preds)):
        ids = [e["id"] for e in evs]
        if len(set(ids)) != len(ids):
            raise EvaluationError("duplicate_event_id", f"duplicate {role} id in one match unit")
    for i, r in enumerate(refs):
        if r["rejected"]:
            raise EvaluationError("reference_rejected", f"reference[{i}] marked rejected; references are ground truth")

    any_class = any(r["class_label"] is not None for r in refs) or any(p["class_label"] is not None for p in preds)
    class_scored = bool(require_class) if require_class is not None else any_class

    eligible: list[tuple[int, dict[str, Any]]] = [(j, p) for j, p in enumerate(preds) if not p["rejected"]]
    rejected: list[tuple[int, dict[str, Any]]] = [(j, p) for j, p in enumerate(preds) if p["rejected"]]
    n_ref = len(refs)
    n_pred = len(eligible)

    # 候选三元组：(abs start error, ref_index, pred_index)，按元组排序。
    sorted_ref_idx = sorted(range(n_ref), key=lambda i: (refs[i]["start_ms"], i))
    sorted_starts = [refs[i]["start_ms"] for i in sorted_ref_idx]
    candidates: list[tuple[float, int, int]] = []
    for j, p in eligible:
        a = p["start_ms"]
        lo = bisect.bisect_left(sorted_starts, a - start_tolerance_ms)
        hi = bisect.bisect_right(sorted_starts, a + start_tolerance_ms)
        for k in range(lo, hi):
            i = sorted_ref_idx[k]
            err = abs(a - refs[i]["start_ms"])
            if err <= start_tolerance_ms:
                candidates.append((err, i, j))
    candidates.sort(key=lambda t: (t[0], t[1], t[2]))

    ref_to_pred: dict[int, int] = {}
    used_pred: set[int] = set()
    for _err, i, j in candidates:
        if i in ref_to_pred or j in used_pred:
            continue
        ref_to_pred[i] = j
        used_pred.add(j)

    # 按预测索引查 eligible 的位置
    eligible_pos = {j: k for k, (j, _) in enumerate(eligible)}
    matched_by_pred = {j: i for i, j in ref_to_pred.items()}

    rows: list[dict[str, Any]] = []

    def base_row(*, status: str, ref_i: int | None, pred_i: int | None) -> dict[str, Any]:
        r = dict(_make_meta(refs[ref_i] if ref_i is not None else None, preds[pred_i] if pred_i is not None else None, context))
        r.update(
            {
                "record_type": MATCH_ROW_TYPE,
                "status": status,
                "match_id": None,
                "reference_id": None,
                "prediction_id": None,
                "reference_index": None,
                "prediction_index": None,
                "start_error_ms": None,
                "end_error_ms": None,
                "turn_error_ms": None,
                "start_ok": None,
                "end_ok": None,
                "boundary_ok": None,
                "tail_out_of_tolerance": False,
                "class_scored": class_scored,
                "reference_class": None,
                "predicted_class": None,
                "class_correct": None,
                "joint_success": None if not class_scored else False,
                "reason": None,
                "reject_reason": None,
            }
        )
        return r

    def class_compare(rc: str | None, pc: str | None) -> tuple[bool | None, str | None]:
        if rc is None or pc is None:
            if rc is None and pc is None:
                return None, "missing_reference_and_predicted_class"
            if rc is None:
                return None, "missing_reference_class"
            return None, "missing_predicted_class"
        if rc == pc:
            return True, None
        return False, "wrong_class"

    for i in range(n_ref):
        r = refs[i]
        if i in ref_to_pred:
            j = ref_to_pred[i]
            p = preds[j]
            se = p["start_ms"] - r["start_ms"]
            ee = p["end_ms"] - r["end_ms"]
            te = None
            if r["turn_ms"] is not None and p["turn_ms"] is not None:
                te = p["turn_ms"] - r["turn_ms"]
            start_ok = abs(se) <= start_tolerance_ms
            end_ok = abs(ee) <= end_tolerance_ms
            boundary_ok = bool(start_ok and end_ok)
            status = "tp" if boundary_ok else "tail"
            row = base_row(status=status, ref_i=i, pred_i=j)
            row.update(
                {
                    "match_id": f"{r['id']}->{p['id']}",
                    "reference_id": r["id"],
                    "prediction_id": p["id"],
                    "reference_index": i,
                    "prediction_index": j,
                    "start_error_ms": se,
                    "end_error_ms": ee,
                    "turn_error_ms": te,
                    "start_ok": start_ok,
                    "end_ok": end_ok,
                    "boundary_ok": boundary_ok,
                    "tail_out_of_tolerance": (not end_ok),
                    "reference_class": r["class_label"],
                    "predicted_class": p["class_label"],
                }
            )
            if class_scored:
                ok, why = class_compare(r["class_label"], p["class_label"])
                row["class_correct"] = ok
                row["joint_success"] = bool(boundary_ok and ok is True)
                if boundary_ok:
                    row["reason"] = why
                else:
                    row["reason"] = "end_out_of_tolerance"
            else:
                row["reason"] = "end_out_of_tolerance" if not boundary_ok else None
            rows.append(row)
        else:
            row = base_row(status="fn", ref_i=i, pred_i=None)
            row.update(
                {
                    "reference_id": r["id"],
                    "reference_index": i,
                    "reference_class": r["class_label"],
                    "reason": "no_matching_prediction_start_within_tolerance",
                }
            )
            if class_scored:
                row["joint_success"] = False
            rows.append(row)

    # 未被占用的 eligible 预测 -> FP（按预测索引）
    for j, p in eligible:
        if j in used_pred:
            continue
        row = base_row(status="fp", ref_i=None, pred_i=j)
        row.update(
            {
                "prediction_id": p["id"],
                "prediction_index": j,
                "predicted_class": p["class_label"],
                "reason": "no_matching_reference_start_within_tolerance",
            }
        )
        if class_scored:
            row["joint_success"] = False
        rows.append(row)

    # 拒判预测：单独状态，不进候选池，也不算 FP。
    for j, p in rejected:
        row = base_row(status="rejected", ref_i=None, pred_i=j)
        row.update(
            {
                "prediction_id": p["id"],
                "prediction_index": j,
                "predicted_class": p["class_label"],
                "reject_reason": p["reject_reason"],
                "reason": p["reject_reason"],
                "joint_success": None,
            }
        )
        rows.append(row)

    # counts
    matched_rows = [r for r in rows if r["status"] in ("tp", "tail")]
    boundary_tp = sum(1 for r in rows if r["status"] == "tp")
    tail = sum(1 for r in rows if r["status"] == "tail")
    n_pred_raw = len(preds)
    n_rej = len(rejected)
    if class_scored:
        joint_tp = sum(1 for r in rows if r["status"] == "tp" and r["class_correct"] is True)
    else:
        joint_tp = None
    counts: dict[str, Any] = {
        "n_ref": n_ref,
        "n_pred": n_pred,
        "n_pred_raw": n_pred_raw,
        "n_pred_rejected": n_rej,
        "start_matched": len(matched_rows),
        "start_tp": len(matched_rows),
        "start_fn": n_ref - len(matched_rows),
        "start_fp": n_pred - len(matched_rows),
        "double_boundary_tp": boundary_tp,
        "tail": tail,
        "double_boundary_fn": n_ref - boundary_tp,
        "double_boundary_fp": n_pred - boundary_tp,
        "class_scored": class_scored,
        "joint_tp": joint_tp,
        "joint_fn": None if not class_scored else n_ref - joint_tp,
        "joint_fp": None if not class_scored else n_pred - joint_tp,
        "class_correct_on_boundary": None
        if not class_scored
        else sum(1 for r in rows if r["status"] == "tp" and r["class_correct"] is True),
    }
    config = {
        "start_tolerance_ms": float(start_tolerance_ms),
        "end_tolerance_ms": float(end_tolerance_ms),
        "tie_break": "(abs_start_error, reference_index, prediction_index) ascending; greedy one-to-one",
        "error_sign": "prediction_minus_reference_ms",
        "class_scored": class_scored,
    }
    return MatchResult(rows=tuple(rows), counts=counts, config=config, class_scored=class_scored)


__all__ = [
    "DEFAULT_END_TOLERANCE_MS",
    "DEFAULT_START_TOLERANCE_MS",
    "EvaluationError",
    "MATCH_ROW_TYPE",
    "MATCH_SCHEMA_VERSION",
    "MatchResult",
    "match_events",
]
