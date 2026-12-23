"""Build the frozen A09 event / counting samples for A10, A11 and later A13/A15.

Run from E (工程根):

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A09/build_samples.py

Writes only ``experiments/A09/samples/``.  All inputs are synthetic contract
shapes; no real sensor data, no model fit, no network.
"""

from __future__ import annotations

import copy
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[2]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.repetitions import RepetitionLedger  # noqa: E402

SAMPLES = Path(__file__).resolve().parent / "samples"
MODULE_VERSION = "A09-B7-R5"
CONTRACT_VERSION = "1.0.0"

# ---------------------------------------------------------------------------
# synthetic inputs (all explicitly synthetic; see _helpers-like builders below)
# ---------------------------------------------------------------------------


def cand(
    cid: str,
    start: float,
    end: float,
    *,
    side: str = "right",
    origin: str = "main",
    source: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    if source is None:
        source = {"main": "arm-ring", "flex": "flex-1", "vision": "camera-1"}[origin]
    record: dict[str, Any] = {
        "id": cid,
        "side": side,
        "start_ms": float(start),
        "end_ms": float(end),
        "event_time_ms": float(start),
        "available_at_ms": float(end + 100),
        "source_path": source,
        "source_device_id": source,
        "source_ids": [source],
        "kind": {"main": "activity", "flex": "flex_activity", "vision": "visual_repetition"}[origin],
        "score": 1.0,
    }
    record.update(overrides)
    return record


def flex_segments(
    segments: list[tuple[float, float]],
    *,
    side: str = "right",
    source: str = "flex-1",
    prefix: str = "flex",
) -> list[dict[str, Any]]:
    return [
        cand(
            f"{prefix}-{index}-{start:g}-{end:g}",
            start,
            end,
            side=side,
            origin="flex",
            source=source,
        )
        for index, (start, end) in enumerate(segments)
    ]


def flex_evidence(
    decision: str = "bottom_release",
    *,
    interval: tuple[float, float] = (600.0, 800.0),
    split_allowed: bool | None = None,
    status: str = "available",
    directional: bool = True,
    calibration_version: str | None = "A04-B3-R1",
    evidence_id: str | None = None,
    reason: str | None = None,
    **overrides: Any,
) -> dict[str, Any]:
    if split_allowed is None:
        split_allowed = decision == "bottom_release"
    if reason is None:
        reason = {
            "bottom_release": "bottom_release_confirmed",
            "top_hold": "high_plateau_low_drop",
            "pending_release": "reload_not_observed",
            "unavailable": "flex_polarity_conflict",
            "indeterminate": "shape_indeterminate",
        }.get(decision, decision)
    record: dict[str, Any] = {
        "id": evidence_id or f"flex-ev-{decision}-{interval[0]:g}-{interval[1]:g}",
        "decision": decision,
        "status": status,
        "reason": reason,
        "split_allowed": split_allowed,
        "handoff": "A09" if decision == "bottom_release" else ("A11" if decision == "top_hold" else None),
        "interval": {"start_ms": interval[0], "end_ms": interval[1]},
        "calibration": {"id": "cal-a09" if calibration_version else None, "version": calibration_version},
        "directional_features_available": directional,
        "quality": 1.0,
        "source_ids": ["flex-1"],
        "available_at_ms": float(interval[1] + 20),
        "event_time_ms": float(interval[0]),
    }
    record.update(overrides)
    return record


def direction_evidence(
    trusted: bool = True,
    *,
    interval: tuple[float, float] = (600.0, 800.0),
    evidence_id: str = "rt-ev-1",
    **overrides: Any,
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "kind": "direction_roundtrip",
        "id": evidence_id,
        "revision": 1,
        "revision_time_ms": float(interval[1] + 30),
        "status": "available",
        "event_time_ms": float(interval[0]),
        "available_at_ms": float(interval[1] + 30),
        "source_ids": ["arm-ring"],
        "interval": {"start_ms": interval[0], "end_ms": interval[1]},
        "quality": 0.9,
        "payload": {"roundtrip_trusted": trusted},
    }
    record.update(overrides)
    return record


def visual_evidence(
    evidence_id: str = "ev-visual-1",
    *,
    status: str = "available",
    reason: str | None = None,
    interval: tuple[float, float] = (1000.0, 3000.0),
) -> dict[str, Any]:
    record: dict[str, Any] = {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": evidence_id,
        "revision": 1,
        "source_ids": ["camera-1"],
        "event_time_ms": float(interval[0]),
        "available_at_ms": float(interval[1] + 100),
        "revision_time_ms": float(interval[1] + 110),
        "kind": "visual_candidate",
        "subject_ids": [],
        "interval": {"start_ms": interval[0], "end_ms": interval[1]},
        "quality": 0.9 if status == "available" else 0.0,
        "status": status,
        "payload": {"visible_frames": 12, "total_frames": 12}
        if status == "available"
        else {"visible_frames": 0, "total_frames": 12},
    }
    if reason:
        record["reason"] = reason
    return record


def bilateral_receipt(
    member_ids: tuple[str, str] | list[str] = ("rep-L", "rep-R"),
    *,
    group_event_id: str | None = "bg-1",
    roles: dict[str, str] | None = None,
    evidence_id: str = "ev-bilateral-receipt-1",
    payload_extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    members = list(member_ids)
    if roles is None:
        roles = {member: ("left" if index == 0 else "right") for index, member in enumerate(members)}
    payload: dict[str, Any] = {"member_ids": members}
    if group_event_id is not None:
        payload["group_event_id"] = group_event_id
        payload["role"] = "bilateral_parent"
        payload["member_roles"] = roles
    if payload_extra:
        payload.update(payload_extra)
    return {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": evidence_id,
        "revision": 1,
        "source_ids": [group_event_id or "bilateral"],
        "event_time_ms": 19600.0,
        "available_at_ms": 19700.0,
        "revision_time_ms": 19800.0,
        "kind": "bilateral_relation_receipt",
        "subject_ids": [],
        "quality": 0.95,
        "status": "available",
        "payload": payload,
    }


# ---------------------------------------------------------------------------
# compact result summaries
# ---------------------------------------------------------------------------


def event_brief(event) -> dict[str, Any]:
    return {
        "id": event.id,
        "revision": event.revision,
        "ordinal": event.ordinal,
        "start_ms": event.start_ms,
        "end_ms": event.end_ms,
        "side": event.side,
        "status": event.status,
        "countable": event.countable,
        "count_class": event.count_class,
        "reason": event.reason,
        "split_branch": event.split_branch,
        "split_decision": event.split_decision,
        "split_from": event.split_from,
        "rest_intervals": [list(item) for item in event.rest_intervals],
        "supersedes": list(event.supersedes),
        "replaced_by": list(event.replaced_by),
        "flags": list(event.flags),
        "handoff": event.handoff,
        "candidate_ids": list(event.candidate_ids),
        "evidence_ids": list(event.evidence_ids),
        "source_ids": list(event.source_ids),
        "available_at_ms": event.available_at_ms,
        "revision_time_ms": event.revision_time_ms,
    }


def summarize(result, ledger: RepetitionLedger) -> dict[str, Any]:
    view = ledger.active_reps()
    return {
        "changed": result.changed,
        "counts": result.counts.to_dict(),
        "events": [event_brief(event) for event in result.events],
        "repetition_records": [event.to_record() for event in result.events],
        "bilateral_groups": [group.to_dict() for group in result.bilateral_groups],
        "bilateral_group_records": [group.to_record() for group in result.bilateral_groups],
        "alternating_relations": [relation.to_dict() for relation in result.alternating_relations],
        "new_alternating_ids": list(result.new_alternating_ids),
        "handoffs": [handoff.to_dict() for handoff in result.handoffs],
        "refused_events": [event_brief(event) for event in view.refused_events],
        "history_events": [event_brief(event) for event in ledger.history_events()],
        "replacement_records": [record.to_dict() for record in result.replacement_records],
        "recompute_notices": [notice.to_dict() for notice in result.recompute_notices],
        "new_event_keys": [f"{event.id}:r{event.revision}" for event in result.new_events],
        "new_replacement_ids": [record.replacement_id for record in result.new_replacements],
        "new_notice_set_revisions": [notice.set_revision for notice in result.new_notices],
        "new_group_ids": list(result.new_group_ids),
        "accepted_candidate_ids": list(result.accepted_candidate_ids),
        "duplicate_candidate_ids": list(result.duplicate_candidate_ids),
        "accepted_evidence_ids": list(result.accepted_evidence_ids),
        "duplicate_evidence_ids": list(result.duplicate_evidence_ids),
        "refused_event_ids": list(result.refused_event_ids),
        "review_event_ids": list(result.review_event_ids),
        "receipt_results": list(result.receipt_results),
        "ledger_watermark_ms": view.applied_watermark_ms,
    }


# ---------------------------------------------------------------------------
# assertions
# ---------------------------------------------------------------------------


def _lookup(payload: dict[str, Any], dotted: str) -> Any:
    value: Any = payload
    for part in dotted.split("."):
        if isinstance(value, list):
            value = value[int(part)]
        else:
            value = value[part]
    return value


class Sample:
    def __init__(self, sample_id: str, title: str, purpose: str, branch: str = "deployment"):
        self.sample_id = sample_id
        self.title = title
        self.purpose = purpose
        self.branch = branch
        self.ledger = RepetitionLedger(
            session_id="sess-a09-sample", set_id="set-a09-sample", branch=branch
        )
        self.steps: list[dict[str, Any]] = []
        self.assertions: list[dict[str, Any]] = []
        self.extra: dict[str, Any] = {}

    def ingest(self, *, main=(), flex=(), vision=(), evidence=()) -> dict[str, Any]:
        snap = {
            "main": copy.deepcopy(list(main)),
            "flex": copy.deepcopy(list(flex)),
            "vision": copy.deepcopy(list(vision)),
            "evidence": copy.deepcopy(list(evidence)),
        }
        result = self.ledger.ingest_candidates(
            main=snap["main"], flex=snap["flex"], vision=snap["vision"], evidence=snap["evidence"]
        )
        index = len(self.steps)
        summary = summarize(result, self.ledger)
        self.steps.append(
            {
                "step": index + 1,
                "op": "ingest_candidates",
                "input": snap,
                "expected": copy.deepcopy(summary),
                "actual": summary,
            }
        )
        return summary

    def visual(self, candidates=(), evidence=()) -> dict[str, Any]:
        """Call the reserved A13-facing entry (real A13 candidates/evidence)."""

        snap = {
            "candidates": copy.deepcopy(list(candidates)),
            "evidence": copy.deepcopy(list(evidence)),
        }
        result = self.ledger.ingest_visual_candidates(
            snap["candidates"], snap["evidence"]
        )
        index = len(self.steps)
        summary = summarize(result, self.ledger)
        self.steps.append(
            {
                "step": index + 1,
                "op": "ingest_visual_candidates",
                "input": snap,
                "expected": copy.deepcopy(summary),
                "actual": summary,
            }
        )
        return summary

    def resolve(self, watermark: Any) -> dict[str, Any]:
        result = self.ledger.resolve_pending(watermark)
        index = len(self.steps)
        summary = summarize(result, self.ledger)
        self.steps.append(
            {
                "step": index + 1,
                "op": "resolve_pending",
                "input": {"watermark": watermark},
                "expected": copy.deepcopy(summary),
                "actual": summary,
            }
        )
        return summary

    def receipts(self, receipts) -> dict[str, Any]:
        result = self.ledger.ingest_pairing_receipts(receipts)
        index = len(self.steps)
        summary = summarize(result, self.ledger)
        self.steps.append(
            {
                "step": index + 1,
                "op": "ingest_pairing_receipts",
                "input": {"receipts": copy.deepcopy(list(receipts))},
                "expected": copy.deepcopy(summary),
                "actual": summary,
            }
        )
        return summary

    def assert_step(self, step: int, path: str, equals: Any) -> None:
        actual = _lookup(self.steps[step - 1]["actual"], path)
        if actual != equals:
            raise AssertionError(
                f"{self.sample_id} step {step} {path}: expected {equals!r}, got {actual!r}"
            )
        self.assertions.append({"step": step, "path": path, "equals": equals})

    def export(self) -> dict[str, Any]:
        matches = all(step["expected"] == step["actual"] for step in self.steps)
        return {
            "sample_id": self.sample_id,
            "title": self.title,
            "purpose": self.purpose,
            "module_version": MODULE_VERSION,
            "contract_version": CONTRACT_VERSION,
            "evidence_level": "synthetic_interface_sample",
            "branch": self.branch,
            "tolerance_ms": 0.0,
            "discrete_assertions": self.assertions,
            "steps": self.steps,
            "expected_equals_actual": matches,
            "upstream": self.extra,
        }


# ---------------------------------------------------------------------------
# the samples
# ---------------------------------------------------------------------------


def sample_01_single_event() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-01",
        "单次事件：一个主路候选 → 一个 confirmed/countable 叶子",
        "给 A10/A11 的最小重复事件；含 A01 repetition wire record。",
    )
    s.ingest(main=[cand("main-1", 0, 1000)])
    s.assert_step(1, "counts.completed_roundtrip", 1)
    s.assert_step(1, "counts.event_units", 1)
    s.assert_step(1, "events.0.id", "rep-main-1")
    s.assert_step(1, "events.0.status", "confirmed")
    s.assert_step(1, "events.0.countable", True)
    s.assert_step(1, "events.0.count_class", "completed_roundtrip")
    s.assert_step(1, "history_events.0.revision", 1)
    s.assert_step(1, "repetition_records.0.record_type", "repetition")
    return s


def sample_02_merged_split_historical() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-02",
        "合并段拆分（历史离线规则）：[0,3000) 两个 FLEX 间隙 → 3 个子段",
        "复算复算长段拆分.py 的 a+500≤u<v≤b−500；仅离线回归，不是部署授权。",
        branch="historical",
    )
    s.ingest(
        main=[cand("m-long", 0, 3000)],
        flex=flex_segments([(0, 600), (800, 1500), (1700, 3000)]),
    )
    s.assert_step(1, "counts.completed_roundtrip", 3)
    s.assert_step(1, "events.0.start_ms", 0.0)
    s.assert_step(1, "events.0.end_ms", 600.0)
    s.assert_step(1, "events.1.start_ms", 800.0)
    s.assert_step(1, "events.1.end_ms", 1500.0)
    s.assert_step(1, "events.2.start_ms", 1700.0)
    s.assert_step(1, "events.2.end_ms", 3000.0)
    s.assert_step(1, "history_events.0.status", "superseded")
    s.assert_step(1, "history_events.0.countable", False)
    s.assert_step(1, "history_events.0.replaced_by", ["rep-m-long-s1", "rep-m-long-s2", "rep-m-long-s3"])
    s.assert_step(1, "replacement_records.0.rest_intervals", [[600.0, 800.0], [1500.0, 1700.0]])
    return s


def sample_03_merged_split_deployment() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-03",
        "合并段拆分（部署保护）：底部释放 + 方向往返 → 2 个子段，旧父 superseded",
        "部署分支必须同时满足标定/极性、bottom_release(split_allowed) 与 roundtrip_trusted。",
    )
    s.ingest(
        main=[cand("m", 0, 3000)],
        flex=flex_segments([(0, 600), (800, 3000)]),
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
            direction_evidence(True, interval=(600, 800)),
        ],
    )
    s.assert_step(1, "counts.completed_roundtrip", 2)
    s.assert_step(1, "counts.event_units", 2)
    s.assert_step(1, "events.0.id", "rep-m-s1")
    s.assert_step(1, "events.1.id", "rep-m-s2")
    s.assert_step(1, "events.0.supersedes", ["rep-m"])
    s.assert_step(1, "history_events.0.status", "superseded")
    s.assert_step(1, "replacement_records.0.reason", "deployment_bottom_release_roundtrip_split")
    s.assert_step(1, "recompute_notices.0.earliest_affected_ms", 0.0)
    s.assert_step(1, "recompute_notices.0.replaces", [])
    s.assert_step(1, "new_notice_set_revisions", [0])
    return s


def sample_04_duplicate_message() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-04",
        "重复消息：同一 candidate 原样重放两次 → 不累计次数",
        "消息级幂等：同 id、同 revision、同 payload 的重复只返回 duplicate，不新增事件/通知。",
    )
    main = [cand("dup-1", 0, 1000)]
    s.ingest(main=main)
    s.ingest(main=main)
    s.assert_step(1, "counts.completed_roundtrip", 1)
    s.assert_step(2, "changed", False)
    s.assert_step(2, "duplicate_candidate_ids", ["dup-1"])
    s.assert_step(2, "counts.completed_roundtrip", 1)
    s.assert_step(2, "new_event_keys", [])
    s.assert_step(2, "new_notice_set_revisions", [])
    return s


def sample_05_parent_child_replacement() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-05",
        "父子替换：T3 证据到达后原子 revision，旧父 superseded、两个子段为有效叶",
        "先待定（T2 冻结提示），再证据到达确认拆分；历史 revision 保留。",
    )
    s.ingest(main=[cand("m", 0, 3000)], flex=flex_segments([(0, 600), (800, 3000)]))
    s.ingest(
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
            direction_evidence(True, interval=(600, 800)),
        ]
    )
    s.assert_step(1, "counts.pending", 1)
    s.assert_step(1, "events.0.status", "provisional")
    s.assert_step(1, "events.0.revision", 1)
    s.assert_step(2, "counts.completed_roundtrip", 2)
    s.assert_step(2, "counts.pending", 0)
    s.assert_step(2, "recompute_notices.1.set_revision", 1)
    s.assert_step(2, "recompute_notices.1.replaces", ["rep-m"])
    s.assert_step(2, "new_replacement_ids", ["repl-rep-m-r2"])
    s.assert_step(2, "replacement_records.0.previous_parent_revision", 1)
    s.assert_step(2, "replacement_records.0.parent_revision", 2)
    s.assert_step(2, "history_events.0.status", "provisional")
    s.assert_step(2, "history_events.1.status", "superseded")
    s.assert_step(2, "history_events.1.countable", False)
    s.assert_step(2, "history_events.2.supersedes", ["rep-m"])
    return s


def sample_06_top_hold_route_a11() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-06",
        "部署决策 top_hold：不拆，一个事件 + A11 交接记录",
        "顶端保持（高位平台低回落）无 split 授权；A09 不按高位空白切段。",
    )
    s.ingest(
        main=[cand("m", 0, 3000)],
        flex=flex_segments([(0, 600), (800, 3000)]),
        evidence=[flex_evidence("top_hold", interval=(600, 800))],
    )
    s.assert_step(1, "counts.completed_roundtrip", 1)
    s.assert_step(1, "events.0.split_decision", "top_hold_route_a11")
    s.assert_step(1, "events.0.handoff", "A11")
    s.assert_step(1, "handoffs.0.target", "A11")
    s.assert_step(1, "handoffs.0.start_ms", 600.0)
    s.assert_step(1, "handoffs.0.end_ms", 800.0)
    return s


def sample_07_flex_uncalibrated() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-07",
        "部署决策 FLEX 未标定：拒拆，保留原单段一个 completed_roundtrip",
        "标定/极性门关闭时不采纳 FLEX 间隙，也不把它当 pending；主段计一次并记拒拆原因。",
    )
    s.ingest(
        main=[cand("m", 0, 3000)],
        flex=flex_segments([(0, 600), (800, 3000)]),
        evidence=[
            flex_evidence(
                "unavailable",
                interval=(600, 800),
                split_allowed=False,
                status="unavailable",
                directional=False,
                calibration_version=None,
                reason="flex_polarity_conflict",
            )
        ],
    )
    s.assert_step(1, "counts.completed_roundtrip", 1)
    s.assert_step(1, "counts.pending", 0)
    s.assert_step(1, "events.0.split_decision", "no_split_uncalibrated")
    s.assert_step(1, "events.0.flags.0", "split_refused_uncalibrated")
    return s


def sample_08_conflict_pending() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-08",
        "部署决策 证据冲突：bottom_release 与 top_hold 同时存在 → pending + 冻结单次提示/参考",
        "证据冲突不猜；T2 冻结该次提示与参考更新，T3/T4 再按新证据处理。",
    )
    s.ingest(
        main=[cand("m", 0, 3000)],
        flex=flex_segments([(0, 600), (800, 3000)]),
        evidence=[
            flex_evidence("bottom_release", interval=(600, 800)),
            flex_evidence("top_hold", interval=(600, 800)),
        ],
    )
    s.assert_step(1, "counts.pending", 1)
    s.assert_step(1, "counts.completed_roundtrip", 0)
    s.assert_step(1, "events.0.status", "provisional")
    s.assert_step(1, "events.0.reason", "evidence_conflict")
    s.assert_step(1, "events.0.countable", False)
    s.assert_step(1, "events.0.flags.2", "t2_freeze_single_rep_prompt")
    s.assert_step(1, "events.0.flags.3", "t2_freeze_reference_update")
    return s


def sample_09_bilateral_sync_one_event() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-09",
        "双侧同步：A15 回执配对两个成员 → 一个汇总事件，保留原分侧边界",
        "成员仍是 confirmed/countable 叶；bilateral_group 只算 1 个 event_unit。",
    )
    s.ingest(
        main=[
            cand("L", 18000, 19500, side="left", source="left-arm"),
            cand("R", 18050, 19600, side="right", source="right-arm"),
        ]
    )
    s.receipts([bilateral_receipt(("rep-L", "rep-R"))])
    s.assert_step(1, "counts.completed_roundtrip", 2)
    s.assert_step(1, "counts.event_units", 2)
    s.assert_step(2, "counts.completed_roundtrip", 2)
    s.assert_step(2, "counts.event_units", 1)
    s.assert_step(2, "counts.bilateral_groups", 1)
    s.assert_step(2, "bilateral_groups.0.member_ids", ["rep-L", "rep-R"])
    s.assert_step(2, "bilateral_groups.0.start_ms", 18000.0)
    s.assert_step(2, "bilateral_groups.0.end_ms", 19600.0)
    s.assert_step(2, "events.0.start_ms", 18000.0)
    s.assert_step(2, "events.0.end_ms", 19500.0)
    s.assert_step(2, "events.1.start_ms", 18050.0)
    s.assert_step(2, "events.1.end_ms", 19600.0)
    s.assert_step(2, "replacement_records", [])
    return s


def sample_10_alternating_per_side() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-10",
        "交替训练：无配对回执，按侧分别计数",
        "没有 A15 回执时不自行配对；by_side 左 2 右 1。",
    )
    s.ingest(
        main=[
            cand("L1", 0, 1000, side="left", source="left-arm"),
            cand("R1", 1200, 2200, side="right", source="right-arm"),
            cand("L2", 2400, 3400, side="left", source="left-arm"),
        ]
    )
    s.assert_step(1, "counts.completed_roundtrip", 3)
    s.assert_step(1, "counts.event_units", 3)
    s.assert_step(1, "counts.bilateral_groups", 0)
    s.assert_step(1, "counts.by_side.left.completed_roundtrip", 2)
    s.assert_step(1, "counts.by_side.right.completed_roundtrip", 1)
    return s


def sample_11_left_dropout_right_event() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-11",
        "左臂掉线：右臂独立合格事件仍保留计数；随后断流重置拒绝 pending",
        "掉线后不复用旧左臂状态，不为右臂补造配对；已确认叶子保留。",
    )
    s.ingest(
        main=[
            cand("L1", 0, 1000, side="left", source="left-arm"),
            cand("R1", 0, 1000, side="right", source="right-arm"),
        ]
    )
    # a new merged left segment with no evidence -> pending leaf (left only)
    s.ingest(
        main=[cand("L2", 2000, 5000, side="left", source="left-arm")],
        flex=flex_segments([(2000, 2600), (2800, 5000)], side="left", source="flex-left"),
    )
    reset = s.ledger.reset_stream("left_arm_lost", stream_ids=["left-arm"])
    summary = summarize(reset, s.ledger)
    s.steps.append(
        {
            "step": len(s.steps) + 1,
            "op": "reset_stream",
            "input": {"reason": "left_arm_lost", "stream_ids": ["left-arm"]},
            "expected": copy.deepcopy(summary),
            "actual": summary,
        }
    )
    s.assert_step(1, "counts.completed_roundtrip", 2)
    s.assert_step(2, "counts.pending", 1)
    s.assert_step(3, "counts.refused", 1)
    s.assert_step(3, "counts.pending", 0)
    s.assert_step(3, "counts.completed_roundtrip", 2)
    s.assert_step(3, "counts.event_units", 2)
    s.assert_step(3, "counts.bilateral_groups", 0)
    return s


def sample_12_vision_optional_candidate() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-12",
        "预留第五批：两相机视觉候选 + 臂环主候选融合为同一事件",
        "A13 真实候选将走 ingest_candidates(vision=...) / ingest_visual_candidates。",
    )
    s.ingest(
        main=[
            cand(
                "arm-ring-1",
                1000,
                3000,
                source="arm-ring",
                measurement_point="right_upper_arm",
                start_uncertainty_ms=15.0,
                end_uncertainty_ms=20.0,
                evidence_ids=["ev-main-1"],
            )
        ],
        vision=[
            cand("cam1-1", 1000, 3010, origin="vision", source="camera-1"),
            cand("cam2-1", 1005, 2995, origin="vision", source="camera-2"),
        ],
    )
    s.assert_step(1, "counts.completed_roundtrip", 1)
    s.assert_step(1, "counts.event_units", 1)
    s.assert_step(1, "events.0.candidate_ids", ["arm-ring-1", "cam1-1", "cam2-1"])
    s.assert_step(1, "events.0.source_ids", ["arm-ring", "camera-1", "camera-2"])
    return s


def sample_13_vision_occluded() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-13",
        "预留第五批：视觉遮挡证据（unavailable, visual_occluded）不产生候选/计数",
        "遮挡是显式缺失证据，不是零检测；A13 不编候选，A09 也不计次。",
    )
    s.ingest(evidence=[visual_evidence("ev-visual-occluded-1", status="unavailable", reason="visual_occluded")])
    s.assert_step(1, "counts.completed_roundtrip", 0)
    s.assert_step(1, "events", [])
    return s


def sample_14_pairing_receipt_replay() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-14",
        "预留第六批：A15 配对回执重放两次 → 仍只一个汇总事件",
        "重复回执幂等；成员边界与 by_side 保持。",
    )
    s.ingest(
        main=[
            cand("L", 18000, 19500, side="left", source="left-arm"),
            cand("R", 18050, 19600, side="right", source="right-arm"),
        ]
    )
    receipt = bilateral_receipt(("rep-L", "rep-R"))
    s.receipts([receipt])
    s.receipts([receipt])
    s.assert_step(2, "counts.event_units", 1)
    s.assert_step(3, "changed", False)
    s.assert_step(3, "counts.event_units", 1)
    s.assert_step(3, "counts.bilateral_groups", 1)
    s.assert_step(3, "new_group_ids", [])
    return s


def sample_15_single_side_empty_pair() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-15",
        "预留第六批：单侧缺失的空配回执 → 不建组，保留独立合格右臂事件",
        "空配不是失败计零；右臂独立事件仍为 1 个 completed event_unit。",
    )
    s.ingest(main=[cand("R", 0, 1500, side="right", source="right-arm")])
    s.receipts(
        [
            bilateral_receipt(
                ["rep-R"],
                group_event_id=None,
                payload_extra={"pairing_status": "unpaired", "reason": "second_side_missing"},
            )
        ]
    )
    s.assert_step(1, "counts.completed_roundtrip", 1)
    s.assert_step(2, "counts.event_units", 1)
    s.assert_step(2, "counts.bilateral_groups", 0)
    s.assert_step(2, "receipt_results.0.status", "unpaired")
    s.assert_step(2, "events.0.id", "rep-R")
    return s


def sample_16_one_long_two_short_review() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-16",
        "多源一长对两短：需复核，不把视角数累加 → 一个 pending 审核叶",
        "同一侧一个长候选桥接两个互不重叠的短候选 = ambiguous；不是 1 次也不是 2 次。",
    )
    s.ingest(
        main=[cand("long", 0, 3000, source="arm-ring")],
        vision=[
            cand("v1", 0, 1000, origin="vision", source="camera-1"),
            cand("v2", 1500, 2500, origin="vision", source="camera-1"),
        ],
    )
    s.assert_step(1, "counts.completed_roundtrip", 0)
    s.assert_step(1, "counts.pending", 1)
    s.assert_step(1, "review_event_ids", ["rep-long"])
    s.assert_step(1, "events.0.reason", "one_to_many_candidate_review")
    s.assert_step(1, "events.0.flags.0", "ambiguous_one_to_many")
    return s


def sample_17_count_classes() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-17",
        "统一计次四分类：completed_roundtrip / attempt / non_target / pending",
        "四类互斥；只有 completed_roundtrip 进入 event_units。",
    )
    s.ingest(
        main=[
            cand("ok", 0, 1000),
            cand("att", 1200, 2000, complete=False),
            cand("nt", 2200, 3000, kind="non_target"),
        ],
        flex=flex_segments([(3600, 3900), (4100, 5000)]),
    )
    s.ingest(main=[cand("pend", 3400, 5000)])
    # pend at [3400,5000): flex gap is 3900-4100 -> a+500 = 3900 <= 3900, right = 5000-4100=900 >= 500 -> pending
    s.assert_step(1, "counts.completed_roundtrip", 1)
    s.assert_step(1, "counts.attempts", 1)
    s.assert_step(1, "counts.non_target", 1)
    s.assert_step(1, "counts.event_units", 1)
    s.assert_step(2, "counts.pending", 1)
    s.assert_step(2, "counts.completed_roundtrip", 1)
    s.assert_step(2, "counts.attempts", 1)
    s.assert_step(2, "counts.non_target", 1)
    return s


def sample_18_pending_timeout_and_set_end() -> Sample:
    s = Sample(
        "A09-B4-SAMPLE-18",
        "待定→拒判：水位超时或组末无更多证据时 pending 转 retracted，不计次",
        "resolve_pending(watermark) 使用会话 ms 水位；resolve_pending(None) 是组末拒判。",
    )
    s.ingest(
        main=[cand("m", 0, 3000)],
        flex=flex_segments([(0, 600), (800, 3000)]),
    )
    s.assert_step(1, "counts.pending", 1)
    s.resolve(6000)
    s.assert_step(2, "counts.pending", 0)
    s.assert_step(2, "counts.refused", 1)
    s.assert_step(2, "events", [])
    s.assert_step(2, "refused_events.0.status", "retracted")
    return s


def _load_a13_helpers():
    path = E / "tests" / "unit" / "A13" / "a13_helpers.py"
    spec = importlib.util.spec_from_file_location("a09_build_samples_a13_helpers", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _a13_found(amplitudes, **kwargs):
    """Run the REAL A13 public entries on A13's deterministic synthetic frames."""

    from smartmuscle.vision import extract_trajectory, visual_candidates

    helpers = _load_a13_helpers()
    frames = helpers.curl_series(amplitudes, **kwargs)
    trajectory = extract_trajectory(frames, "side", "right")
    return visual_candidates(trajectory)


def _a13_meta(amplitudes, **kwargs):
    return {
        "producer": "smartmuscle.vision.extract_trajectory -> visual_candidates",
        "evidence_level": "A13 deterministic synthetic keypoints (no real video data exists in E)",
        "frame_helper": "tests/unit/A13/a13_helpers.curl_series",
        "amplitudes_deg": [list(item) for item in amplitudes],
        "view": "side",
        "side": "right",
        "kwargs": kwargs,
        "a13_algorithm_version": "A13-B5-R1",
    }


def sample_19_a13_vision_multisource_dedupe() -> Sample:
    s = Sample(
        "A09-B5-SAMPLE-19",
        "第五批回接：真实 A13 两相机候选 + 臂环主候选同一次 → 1 个事件",
        "调用 A13 的 extract_trajectory/visual_candidates 实际输出（A01 candidate/evidence）经 ingest_visual_candidates 进 A09；source_ids 区分两相机。",
    )
    first = _a13_found([(45.0, 165.0)], source_id="video-cam-1")
    second = _a13_found([(45.0, 165.0)], source_id="video-cam-2")
    s.extra = _a13_meta([(45.0, 165.0)])
    s.ingest(main=[cand("main-candidate-1", 0, 1200, source="arm-ring", available_at_ms=1200.0)])
    s.visual(
        list(first.candidates) + list(second.candidates),
        list(first.evidence) + list(second.evidence),
    )
    s.assert_step(1, "counts.completed_roundtrip", 1)
    s.assert_step(2, "counts.completed_roundtrip", 1)
    s.assert_step(2, "counts.event_units", 1)
    s.assert_step(2, "counts.bilateral_groups", 0)
    s.assert_step(2, "events.0.source_ids", ["arm-ring", "video-cam-1", "video-cam-2"])
    return s


def sample_20_a13_occlusion_main_independent() -> Sample:
    s = Sample(
        "A09-B5-SAMPLE-20",
        "第五批回接：A13 全遮挡只给 unavailable/visual_occluded，主路独立计数不受影响",
        "遮挡不是零检测：A13 不编候选；没有候选进来时，已存在的主路叶仍是唯一有效叶。",
    )
    found = _a13_found([(45.0, 165.0)], occluded_cycles=[0])
    s.extra = _a13_meta([(45.0, 165.0)], occluded_cycles=[0])
    s.ingest(main=[cand("main-1", 0, 1200, source="arm-ring")])
    s.visual(list(found.candidates), list(found.evidence))
    s.assert_step(2, "counts.completed_roundtrip", 1)
    s.assert_step(2, "counts.event_units", 1)
    s.assert_step(2, "counts.pending", 0)
    s.assert_step(2, "events.0.id", "rep-main-1")
    s.assert_step(2, "new_event_keys", [])
    return s


def sample_21_a13_no_vision_and_vision_only() -> Sample:
    s = Sample(
        "A09-B5-SAMPLE-21",
        "第五批回接：无视觉时主路独立计数；有视觉无主路时视觉独立成为一个 A09 事件",
        "第一步只有 main（完全无 vision 输入）→ 1；第二步加入 A13 第二个可见循环的视觉候选 → 2。",
    )
    found = _a13_found([(45.0, 165.0), (75.0, 165.0)])
    s.extra = _a13_meta([(45.0, 165.0), (75.0, 165.0)])
    second = found.candidates[1]
    second_evidence = [item for item in found.evidence if item["id"] in second["evidence_ids"]]
    assert second["start_ms"] == 1200.0 and second["end_ms"] == 2400.0
    s.ingest(main=[cand("main-1", 0, 1200, source="arm-ring")])
    s.visual([second], second_evidence)
    s.assert_step(1, "counts.completed_roundtrip", 1)
    s.assert_step(2, "counts.completed_roundtrip", 2)
    s.assert_step(2, "counts.event_units", 2)
    s.assert_step(2, "events.0.start_ms", 0.0)
    s.assert_step(2, "events.1.start_ms", 1200.0)
    s.assert_step(2, "events.1.end_ms", 2400.0)
    return s


def _enrich_for_a15(sample):
    """Attach the A15-required node context to copies of actual A09 side leaves."""

    enriched = []
    for event in sample.ledger.active_reps().side_leaves:
        payload = event.to_dict()
        payload.update(
            body_site="upper_arm",
            clock_group_id="clock-group-a09-sample",
            calibration_id=f"cal-{event.side}-upper-arm",
            calibration_version="cal-synth-v1",
            reference_id=f"ref-{event.side}-upper-arm",
        )
        enriched.append(payload)
    return enriched


def _a15_pairing(sample, mode="synchronous"):
    from smartmuscle.coordination import pair_bilateral

    enriched = _enrich_for_a15(sample)
    left = [item for item in enriched if item["side"] == "left"]
    right = [item for item in enriched if item["side"] == "right"]
    pairing = pair_bilateral(left, right, mode)
    sample.extra = {
        "producer": "real smartmuscle.coordination.pair_bilateral (A15-B6-R1)",
        "a15_module_version": "A15-B6-R1",
        "evidence_level": "synthetic_records_with_real_A15_and_real_A09",
        "mode": mode,
        "pairing_status": pairing.status,
        "pairing_version": pairing.pairing_version,
        "match_count": len(pairing.matches),
        "unpaired_count": len(pairing.unpaired),
        "receipt_count": len(pairing.receipts),
        "leaf_enrichment": "copies of real A09 side_leaves + body_site/calibration/reference/clock context (A15 requires caller wrapper)",
    }
    return pairing


def sample_22_a15_sync_pairs() -> Sample:
    s = Sample(
        "A09-B6-SAMPLE-22",
        "第六批回接：A15 真实同步配对回执 → 2 个汇总事件，成员边界/计数分离；重放不重计",
        "真实 pair_bilateral(left,right,'synchronous') 的 A01 bilateral_relation_receipt；A09 唯一写组与计数。",
    )
    s.ingest(
        main=[
            cand("L1", 1000, 2200, side="left", source="left-arm"),
            cand("R1", 1020, 2220, side="right", source="right-arm"),
            cand("L2", 3000, 4200, side="left", source="left-arm"),
            cand("R2", 3020, 4220, side="right", source="right-arm"),
        ]
    )
    pairing = _a15_pairing(s, "synchronous")
    assert pairing.status == "matched" and len(pairing.matches) == 2
    s.receipts(pairing.receipts)
    s.receipts(pairing.receipts)
    s.assert_step(1, "counts.event_units", 4)
    s.assert_step(2, "counts.completed_roundtrip", 4)
    s.assert_step(2, "counts.event_units", 2)
    s.assert_step(2, "counts.bilateral_groups", 2)
    s.assert_step(2, "events.0.id", "rep-L1")
    s.assert_step(2, "events.0.start_ms", 1000.0)
    s.assert_step(2, "events.0.end_ms", 2200.0)
    s.assert_step(2, "events.1.id", "rep-R1")
    s.assert_step(2, "events.1.start_ms", 1020.0)
    s.assert_step(2, "events.1.end_ms", 2220.0)
    s.assert_step(2, "bilateral_groups.0.counts_as_single_event", True)
    s.assert_step(2, "bilateral_groups.0.pairing_version", pairing.pairing_version)
    s.assert_step(3, "changed", False)
    s.assert_step(3, "counts.event_units", 2)
    s.assert_step(3, "new_group_ids", [])
    return s


def sample_23_a15_alternating_side_counts() -> Sample:
    s = Sample(
        "A09-B6-SAMPLE-23",
        "第六批回接：A15 交替配对回执 → 不折成一个汇总；按侧 2+2 / event_units=4",
        "alternating 关系只记录，不进入 bilateral_group，不改变 event_units/by_side。",
    )
    s.ingest(
        main=[
            cand("L1", 0, 500, side="left", source="left-arm"),
            cand("R1", 1000, 1500, side="right", source="right-arm"),
            cand("L2", 2000, 2500, side="left", source="left-arm"),
            cand("R2", 3000, 3500, side="right", source="right-arm"),
        ]
    )
    pairing = _a15_pairing(s, "alternating")
    assert pairing.status == "matched" and len(pairing.matches) == 2
    s.receipts(pairing.receipts)
    s.assert_step(2, "counts.completed_roundtrip", 4)
    s.assert_step(2, "counts.event_units", 4)
    s.assert_step(2, "counts.bilateral_groups", 0)
    s.assert_step(2, "counts.alternating_relations", 2)
    s.assert_step(2, "counts.by_side.left.completed_roundtrip", 2)
    s.assert_step(2, "counts.by_side.right.completed_roundtrip", 2)
    s.assert_step(2, "bilateral_groups", [])
    s.assert_step(2, "alternating_relations.0.counts_as_single_event", False)
    s.assert_step(2, "receipt_results.0.status", "alternating_side_counts")
    return s


def sample_24_a15_unpaired_empty_side() -> Sample:
    s = Sample(
        "A09-B6-SAMPLE-24",
        "第六批回接：A15 单侧空配回执 → 无 group、无补造，unpaired 留痕且独立叶仍 1",
        "真实 pair_bilateral(left, []) 的 unpaired 回执（payload.member_ids 单成员，reason=counterpart_side_empty）。",
    )
    s.ingest(main=[cand("L1", 0, 1200, side="left", source="left-arm")])
    pairing = _a15_pairing(s, "synchronous")
    assert pairing.status == "unpaired" and len(pairing.receipts) == 1
    s.receipts(pairing.receipts)
    s.assert_step(2, "counts.completed_roundtrip", 1)
    s.assert_step(2, "counts.event_units", 1)
    s.assert_step(2, "counts.bilateral_groups", 0)
    s.assert_step(2, "receipt_results.0.status", "unpaired")
    s.assert_step(2, "receipt_results.0.reason", "counterpart_side_empty")
    s.assert_step(2, "receipt_results.0.member_ids.0", "rep-L1")
    s.assert_step(2, "events.0.id", "rep-L1")
    return s


def build_all() -> list[dict[str, Any]]:
    builders = [
        sample_01_single_event,
        sample_02_merged_split_historical,
        sample_03_merged_split_deployment,
        sample_04_duplicate_message,
        sample_05_parent_child_replacement,
        sample_06_top_hold_route_a11,
        sample_07_flex_uncalibrated,
        sample_08_conflict_pending,
        sample_09_bilateral_sync_one_event,
        sample_10_alternating_per_side,
        sample_11_left_dropout_right_event,
        sample_12_vision_optional_candidate,
        sample_13_vision_occluded,
        sample_14_pairing_receipt_replay,
        sample_15_single_side_empty_pair,
        sample_16_one_long_two_short_review,
        sample_17_count_classes,
        sample_18_pending_timeout_and_set_end,
        sample_19_a13_vision_multisource_dedupe,
        sample_20_a13_occlusion_main_independent,
        sample_21_a13_no_vision_and_vision_only,
        sample_22_a15_sync_pairs,
        sample_23_a15_alternating_side_counts,
        sample_24_a15_unpaired_empty_side,
    ]
    samples = [builder() for builder in builders]
    return samples


def main() -> int:
    SAMPLES.mkdir(parents=True, exist_ok=True)
    names = [
        "single_event",
        "merged_split_historical",
        "merged_split_deployment",
        "duplicate_message",
        "parent_child_replacement",
        "top_hold_route_a11",
        "flex_uncalibrated",
        "conflict_pending",
        "bilateral_sync_one_event",
        "alternating_per_side",
        "left_dropout_right_event",
        "vision_optional_candidate",
        "vision_occluded",
        "pairing_receipt_replay",
        "single_side_empty_pair",
        "one_long_two_short_review",
        "count_classes",
        "pending_timeout_and_set_end",
        "a13_vision_multisource_dedupe",
        "a13_occlusion_main_independent",
        "a13_no_vision_and_vision_only",
        "a15_sync_pairs",
        "a15_alternating_side_counts",
        "a15_unpaired_empty_side",
    ]
    samples = build_all()
    assert len(names) == len(samples)
    manifest = []
    for index, (sample, slug) in enumerate(zip(samples, names), start=1):
        payload = sample.export()
        name = f"{index:02d}_{slug}.json"
        path = SAMPLES / name
        path.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        manifest.append(
            {
                "sample_id": sample.sample_id,
                "file": name,
                "title": sample.title,
                "purpose": sample.purpose,
                "branch": sample.branch,
                "steps": len(sample.steps),
            }
        )
    (SAMPLES / "index.json").write_text(
        json.dumps(
            {
                "module_version": MODULE_VERSION,
                "contract_version": CONTRACT_VERSION,
                "evidence_level": "synthetic_interface_sample",
                "samples": manifest,
            },
            ensure_ascii=False,
            indent=1,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"wrote {len(samples)} samples to {SAMPLES}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
