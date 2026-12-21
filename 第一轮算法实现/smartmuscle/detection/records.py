"""A08 → A09 / 契约的只读适配器（candidate / watermark 记录）。

A08 只交**候选**：contract ``candidate`` 永远是 ``countable=False``，
``status`` 默认 ``tentative``；最终确认/计数仅 A09 有权写。
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping, Sequence
import math

from .state import Candidate, DetectorState


class RecordAdapterError(ValueError):
    def __init__(self, code: str, message: str):
        self.code = code
        super().__init__(f"[{code}] {message}")


def candidate_to_contract(
    candidate: Candidate | Mapping[str, Any],
    *,
    record_id: str | None = None,
    revision: int = 1,
    status: str = "tentative",
    side: str = "right",
    kind: str = "activity",
    source_ids: Sequence[str] | None = None,
    evidence_ids: Sequence[str] | None = None,
    reason: str | None = None,
) -> dict[str, Any]:
    """把 A08 Candidate 转成 contract 1.0.0 ``candidate`` 记录（可 validate_record）。"""

    if isinstance(candidate, Candidate):
        c = candidate.to_dict()
    else:
        c = dict(candidate)
    if c.get("available_at_ms") is None:
        raise RecordAdapterError(
            "no_causal_availability",
            "offline_baseline candidates have no causal available_at_ms and cannot be contract T1 candidates",
        )
    src = list(source_ids if source_ids is not None else c.get("source_ids") or ())
    if not src:
        raise RecordAdapterError("missing_source_ids", "candidate needs at least one source id")
    rid = str(record_id or c.get("candidate_id") or c.get("id"))
    if not rid or rid == "None":
        raise RecordAdapterError("missing_candidate_id", "candidate lacks id")
    available = float(c["available_at_ms"])
    event_time = float(c.get("event_time_ms", c["start_ms"]))
    rec = {
        "schema_version": "1.0.0",
        "record_type": "candidate",
        "id": rid,
        "revision": int(revision),
        "source_ids": src,
        "event_time_ms": event_time,
        "available_at_ms": max(available, event_time),
        "revision_time_ms": max(available, event_time),
        "kind": str(kind),
        "side": str(side),
        "source_path": str(c.get("source_path") or c.get("path_id")),
        "start_ms": float(c["start_ms"]),
        "end_ms": float(c["end_ms"]),
        "score": float(max(0.0, min(1.0, float(c.get("score", 0.0))))),
        "status": str(status),
        "countable": False,
    }
    if evidence_ids:
        rec["evidence_ids"] = [str(x) for x in evidence_ids]
    rs = reason if reason is not None else c.get("reason")
    if rs:
        rec["reason"] = str(rs)
    # A08 never writes countable=True, even for complete closed candidates.
    return rec


def candidates_to_contract(
    candidates: Iterable[Candidate | Mapping[str, Any]],
    *,
    source_ids: Sequence[str] | None = None,
    side: str = "right",
    kind: str = "activity",
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for i, c in enumerate(candidates):
        d = c.to_dict() if isinstance(c, Candidate) else dict(c)
        out.append(
            candidate_to_contract(
                d,
                record_id=d.get("candidate_id") or f"a08-candidate-{i:04d}",
                source_ids=source_ids or d.get("source_ids"),
                side=side,
                kind=kind,
            )
        )
    return out


def watermark_record(
    *,
    record_id: str,
    session_id: str,
    path_id: str,
    source_ids: Sequence[str],
    required_stream_ids: Sequence[str],
    coverage_ids: Sequence[str],
    watermark_ms: float,
    available_at_ms: float,
    revision: int = 1,
    revision_time_ms: float | None = None,
    note: str | None = None,
) -> dict[str, Any]:
    """构造 A01 ``watermark`` 记录（供 A08 路径水位记录使用；调用方负责 id）。"""

    avail = float(available_at_ms)
    rec: dict[str, Any] = {
        "schema_version": "1.0.0",
        "record_type": "watermark",
        "id": record_id,
        "revision": int(revision),
        "source_ids": list(source_ids),
        "session_id": session_id,
        "path_id": path_id,
        "required_stream_ids": list(required_stream_ids),
        "coverage_ids": list(coverage_ids),
        "watermark_ms": float(watermark_ms),
        "available_at_ms": avail,
        "revision_time_ms": float(revision_time_ms if revision_time_ms is not None else avail),
    }
    if note:
        rec["note"] = str(note)
    return rec


__all__ = [
    "RecordAdapterError", "candidate_to_contract", "candidates_to_contract",
    "watermark_record",
]
