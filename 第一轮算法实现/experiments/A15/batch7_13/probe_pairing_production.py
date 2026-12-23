"""A15 batch7_13 production-side pairing trace and assertions.

All ledgers are fresh in-memory instances per case.  The shared input vector is
the synthetic vector from R/history_probe.py: R1 [1000,2200), R2
[3000,4200), L1 v1 [1020,2220), messages r1/r2/l1, watermark 5000 ms, then
L1 v2 [3020,4220), message l1-rev2, seq 10.  No real sensor/video input is
used.  This script never writes to source, config, tests or formal outputs.
"""

from __future__ import annotations

import copy
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]  # experiments/A15/batch7_13 -> E
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coordination import CoordinationLedger  # noqa: E402
from smartmuscle.repetitions import RepetitionLedger  # noqa: E402

SESSION = "sess-a15-integration"
SET = "set-a15-integration"
CLOCK = "clock-a15-integration"
T3_WAIT_MS = 500.0
WATERMARK_MS = 5000.0

# Observed deterministic values for this common vector, kept as expectations
# only (never imported by production code).
V1 = "A15-B6-R1:3454530ffa93245567c7e6bf"
V2 = "A15-B6-R1:8ef0558f55f2bbe43851e9cb"
V_WM2700 = "A15-B6-R1:f722a461d3967149d0d086b2"
V_WM2720 = "A15-B6-R1:09ec513a3b7e131c46725955"
RECEIPT_OLD_PAIR = "ev-a15-bil-72d584b471db8a008d1ffb15"
RECEIPT_OLD_R2_UNPAIRED = "ev-a15-bil-a4b3168c5527ac371f4e4660"
RECEIPT_NEW_PAIR = "ev-a15-bil-6f9e99a2c5161e175cac5cbd"
RECEIPT_NEW_R1_UNPAIRED = "ev-a15-bil-23e3aea52dd91d26a701c074"
RECEIPT_PAIR_AT_2720 = "ev-a15-bil-1f60357c6bc2185ed534f77c"
RECEIPT_R1_UNPAIRED_AT_2700 = "ev-a15-bil-3dc15f81999f5f8837c6885d"
OLD_GROUP_ID = "bil-bg-a15-72d584b471db8a008d1ffb15"
NEW_GROUP_ID = "bil-bg-a15-6f9e99a2c5161e175cac5cbd"
REPLAY_NOTE = "requires_replay: prior matched receipt membership changed"


def now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def event(
    side: str,
    index: int,
    start: float,
    length: float = 1200.0,
    revision: int = 1,
    prefix: str | None = None,
) -> dict[str, Any]:
    """Synthetic enriched side event, same scalar context as old probe."""

    prefix = prefix or side[0].upper()
    return {
        "id": f"{prefix}{index}",
        "revision": revision,
        "side": side,
        "body_site": "upper_arm",
        "start_ms": float(start),
        "end_ms": float(start + length),
        "countable": True,
        "status": "confirmed",
        "session_id": SESSION,
        "set_id": SET,
        "clock_group_id": CLOCK,
        "calibration_id": f"cal-{side}-upper-arm",
        "calibration_version": "synthetic-v1",
        "reference_id": f"ref-{side}-upper-arm",
    }


def candidate(
    side: str, cid: str, start: float, end: float, revision: int = 1
) -> dict[str, Any]:
    """Synthetic A09 candidate matching the common old-probe vector."""

    return {
        "id": cid,
        "side": side,
        "kind": "activity",
        "start_ms": float(start),
        "end_ms": float(end),
        "event_time_ms": float(end),
        "available_at_ms": float(end + 100.0),
        "source_path": "arm-ring",
        "source_ids": [f"stream-{side}-arm"],
        "score": 1.0,
        "revision": revision,
    }


def first_difference(expected: Any, actual: Any, path: str = "$") -> dict[str, Any]:
    if type(expected) is not type(actual) and not (
        isinstance(expected, (int, float))
        and isinstance(actual, (int, float))
        and not isinstance(expected, bool)
        and not isinstance(actual, bool)
    ):
        return {"path": path, "expected": expected, "actual": actual}
    if isinstance(expected, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in expected:
                return {
                    "path": f"{path}.{key}",
                    "expected": "<absent>",
                    "actual": actual[key],
                }
            if key not in actual:
                return {
                    "path": f"{path}.{key}",
                    "expected": expected[key],
                    "actual": "<absent>",
                }
            diff = first_difference(expected[key], actual[key], f"{path}.{key}")
            if diff is not None:
                return diff
        return None
    if isinstance(expected, (list, tuple)):
        if len(expected) != len(actual):
            return {
                "path": f"{path}.length",
                "expected": len(expected),
                "actual": len(actual),
            }
        for index, (left, right) in enumerate(zip(expected, actual)):
            diff = first_difference(left, right, f"{path}[{index}]")
            if diff is not None:
                return diff
        return None
    if expected != actual:
        return {"path": path, "expected": expected, "actual": actual}
    return None


class Recorder:
    def __init__(self) -> None:
        self.started_at = now()
        self.cases: list[dict[str, Any]] = []
        self.current: dict[str, Any] | None = None
        self.receipt_catalog: dict[str, dict[str, Any]] = {}
        self.checks: list[dict[str, Any]] = []
        self.observations: list[dict[str, Any]] = []
        self._step = 0

    def start_case(self, case: str, description: str) -> None:
        self.current = {"case": case, "description": description, "steps": []}
        self.cases.append(self.current)
        self._step = 0

    def _register_receipts(self, receipts: Any) -> None:
        if receipts is None:
            return
        for receipt in receipts:
            self.receipt_catalog[receipt["id"]] = copy.deepcopy(receipt)

    def _group_revision_map(self, group: Any) -> dict[str, int] | None:
        for evidence_id in group.evidence_ids:
            receipt = self.receipt_catalog.get(evidence_id)
            if not receipt:
                continue
            payload = receipt.get("payload", {})
            if payload.get("pairing_status") != "paired":
                continue
            if set(payload.get("member_ids", [])) != set(group.member_ids):
                continue
            mapping: dict[str, int] = {}
            for side in ("left", "right"):
                member_id = payload.get(f"{side}_id")
                member_revision = payload.get(f"{side}_revision")
                if isinstance(member_id, str) and isinstance(member_revision, int):
                    mapping[member_id] = member_revision
            if set(mapping) == set(group.member_ids):
                return mapping
        return None

    def _group(self, group: Any) -> dict[str, Any]:
        revisions = self._group_revision_map(group)
        return {
            "id": group.id,
            "revision": group.revision,
            "group_event_id": group.group_event_id,
            "member_ids": list(group.member_ids),
            "member_roles": group.roles_mapping(),
            "member_revisions_from_evidence": revisions,
            "pairing_version": group.pairing_version,
            "status": group.status,
            "counts_as_single_event": group.counts_as_single_event,
            "evidence_ids": list(group.evidence_ids),
            "source_ids": list(group.source_ids),
        }

    @staticmethod
    def _match(match: Any) -> dict[str, Any]:
        return {
            "left_id": match.left_id,
            "left_revision": match.left_revision,
            "right_id": match.right_id,
            "right_revision": match.right_revision,
            "group_event_id": match.group_event_id,
            "pairing_version": match.pairing_version,
            "cost": match.cost,
            "lag_ms": match.lag_ms,
            "overlap_ms": match.overlap_ms,
            "iou": match.iou,
        }

    @staticmethod
    def _notice(notice: Any) -> dict[str, Any]:
        return {
            "notice_id": notice.notice_id,
            "set_revision": notice.set_revision,
            "reason": notice.reason,
            "earliest_affected_ms": notice.earliest_affected_ms,
            "affected_ids": list(notice.affected_ids),
            "replaces": list(notice.replaces),
            "creates": copy.deepcopy(notice.creates),
            "revision_time_ms": notice.revision_time_ms,
        }

    def record(
        self,
        state: CoordinationLedger,
        ledger: RepetitionLedger,
        *,
        step_name: str,
        operation: str,
        a15_update: Any = None,
        a09_result: Any = None,
        input_receipts: Any = None,
    ) -> dict[str, Any]:
        assert self.current is not None
        self._step += 1
        snapshot = state.snapshot()
        view = ledger.active_reps()
        self._register_receipts(snapshot.finalized_receipts)
        self._register_receipts(input_receipts)
        if a15_update is not None:
            self._register_receipts(a15_update.new_receipts)
        finalized = snapshot.finalized_pairing
        null_reasons: dict[str, str] = {}
        if snapshot.watermark_ms is None:
            null_reasons["watermark_ms"] = (
                "no watermark has been set yet (or reset_stream cleared it); "
                "null is the domain state, not an unobserved measurement"
            )
        if finalized is None:
            null_reasons["finalized_matches"] = (
                "no finalized pairing yet: snapshot.finalized_pairing is None"
            )
            null_reasons["finalized_pairing_version"] = (
                "no finalized pairing yet: snapshot.finalized_pairing is None"
            )
        if a15_update is None:
            null_reasons["new_receipt_ids"] = (
                "not observed: this step has no A15 update return object"
            )
            null_reasons["accepted.a15"] = "not observed: no A15 update in this step"
        if a09_result is None:
            null_reasons["new_group_ids"] = (
                "not observed: no A09 mutator result in this step"
            )
            null_reasons["superseded_group_ids"] = (
                "not observed: no A09 mutator result in this step"
            )
            null_reasons["new_notices"] = (
                "not observed: no A09 mutator result in this step"
            )
        if input_receipts is None:
            null_reasons["input_receipt_ids"] = (
                "not applicable: this step passed no receipt list to A09"
            )

        a15_accept = None
        if a15_update is not None:
            a15_accept = {
                "action": a15_update.action,
                "changed": a15_update.changed,
                "duplicate_message": a15_update.duplicate_message,
                "out_of_order": a15_update.out_of_order,
                "revision_updated": a15_update.revision_updated,
                "new_receipt_ids": list(a15_update.new_receipt_ids),
                "pending_event_ids": list(a15_update.pending_event_ids),
                "notes": list(a15_update.notes),
            }
        a09_accept = None
        rejected: list[dict[str, Any]] = []
        if a09_result is not None:
            a09_accept = {
                "operation": a09_result.operation,
                "changed": a09_result.changed,
                "accepted_candidate_ids": list(a09_result.accepted_candidate_ids),
                "accepted_evidence_ids": list(a09_result.accepted_evidence_ids),
                "duplicate_candidate_ids": list(a09_result.duplicate_candidate_ids),
                "duplicate_evidence_ids": list(a09_result.duplicate_evidence_ids),
                "new_group_ids": list(a09_result.new_group_ids),
                "superseded_group_ids": list(a09_result.superseded_group_ids),
                "notes": list(a09_result.notes),
            }
            for item in a09_result.receipt_results:
                if item.get("status") == "rejected":
                    rejected.append(copy.deepcopy(item))

        row: dict[str, Any] = {
            "case": self.current["case"],
            "step": self._step,
            "step_name": step_name,
            "operation": operation,
            "leaf_ids_revisions": {
                "a15": [
                    {
                        "id": item.id,
                        "side": item.side,
                        "revision": item.revision,
                        "start_ms": item.start_ms,
                        "end_ms": item.end_ms,
                    }
                    for item in sorted(snapshot.events, key=lambda e: (e.side, e.id))
                ],
                "a09": [
                    {
                        "id": item.id,
                        "side": item.side,
                        "revision": item.revision,
                        "start_ms": item.start_ms,
                        "end_ms": item.end_ms,
                        "countable": item.countable,
                        "status": item.status,
                        "count_class": item.count_class,
                    }
                    for item in sorted(view.events, key=lambda e: (e.side, e.id))
                ],
            },
            "matches": [self._match(match) for match in snapshot.pairing.matches],
            "finalized_matches": None
            if finalized is None
            else [self._match(match) for match in finalized.matches],
            "pairing_version": snapshot.pairing.pairing_version,
            "finalized_pairing_version": None
            if finalized is None
            else finalized.pairing_version,
            "receipt_ids": [receipt["id"] for receipt in snapshot.finalized_receipts],
            "new_receipt_ids": None
            if a15_update is None
            else list(a15_update.new_receipt_ids),
            "input_receipt_ids": None
            if input_receipts is None
            else [receipt["id"] for receipt in input_receipts],
            "accepted": {"a15": a15_accept, "a09": a09_accept},
            "rejected_reasons": rejected,
            "active_groups": [self._group(group) for group in view.bilateral_groups],
            "retired_groups": [
                self._group(group) for group in view.superseded_bilateral_groups
            ],
            "counts": view.counts.to_dict(),
            "notices": [self._notice(n) for n in view.recompute_notices],
            "new_notices": None
            if a09_result is None
            else [self._notice(n) for n in a09_result.new_notices],
            "new_group_ids": None
            if a09_result is None
            else list(a09_result.new_group_ids),
            "superseded_group_ids": None
            if a09_result is None
            else list(a09_result.superseded_group_ids),
            "watermark_ms": snapshot.watermark_ms,
            "finalized_set": snapshot.finalized_set,
            "pending_event_ids": list(snapshot.pending_event_ids),
            "superseded_pairing_receipt_ids": list(view.superseded_pairing_receipt_ids),
            "a15_event_count": len(snapshot.events),
            "a09_event_count": len(view.events),
            "source": (
                "actual return/snapshot from smartmuscle.coordination."
                "CoordinationLedger and smartmuscle.repetitions.RepetitionLedger "
                f"immediately after: {operation}; synthetic inputs only"
            ),
            "null_reasons": null_reasons,
        }
        self.current["steps"].append(row)
        return row

    def check(
        self,
        check_id: str,
        description: str,
        expected: Any,
        actual: Any,
        evidence_steps: list[str] | None = None,
    ) -> None:
        diff = first_difference(expected, actual)
        self.checks.append(
            {
                "id": check_id,
                "description": description,
                "expected": expected,
                "actual": actual,
                "passed": diff is None,
                "first_difference": diff,
                "evidence_steps": evidence_steps or [],
            }
        )

    def observe(self, key: str, value: Any) -> None:
        self.observations.append({"key": key, "value": value})

    def document(self) -> dict[str, Any]:
        passed = sum(1 for item in self.checks if item["passed"])
        failed = len(self.checks) - passed
        return {
            "schema_version": "a15.batch7_13.pairing_trace.v1",
            "role": "A15",
            "batch": "batch7_13",
            "task": "A15 配对生产端和完整回执快照验证",
            "generated_started_at": self.started_at,
            "generated_finished_at": now(),
            "evidence_grade": (
                "synthetic in-memory inputs passed to real A15-B6-R1 and "
                "A09-B7-R5 code; not a device, video, online-causal or "
                "independent-measurement result"
            ),
            "context": {
                "session_id": SESSION,
                "set_id": SET,
                "clock_group_id": CLOCK,
                "t3_wait_ms": T3_WAIT_MS,
                "event_calibration_id_left": "cal-left-upper-arm",
                "event_calibration_version": "synthetic-v1",
                "event_reference_id_left": "ref-left-upper-arm",
                "event_reference_id_right": "ref-right-upper-arm",
                "source_ids": {
                    "left": ["stream-left-arm"],
                    "right": ["stream-right-arm"],
                },
                "synthetic_note": (
                    "Both A15 events and A09 leaves are synthetic; calibration "
                    "and clock context is attached by the test/enrichment copy, "
                    "not produced by a real binding adapter (GAP-02)."
                ),
            },
            "common_vector": {
                "R1": {"id": "rep-R1", "revision": 1, "interval_ms": [1000.0, 2200.0]},
                "R2": {"id": "rep-R2", "revision": 1, "interval_ms": [3000.0, 4200.0]},
                "L1_v1": {
                    "id": "rep-L1",
                    "revision": 1,
                    "interval_ms": [1020.0, 2220.0],
                },
                "L1_v2": {
                    "id": "rep-L1",
                    "revision": 2,
                    "interval_ms": [3020.0, 4220.0],
                },
                "a15_message_order": [
                    {"message_id": "r1", "event": "rep-R1", "revision": 1},
                    {"message_id": "r2", "event": "rep-R2", "revision": 1},
                    {"message_id": "l1", "event": "rep-L1", "revision": 1},
                ],
                "watermark_ms": WATERMARK_MS,
                "revision_delivery": {
                    "message_id": "l1-rev2",
                    "event": "rep-L1",
                    "revision": 2,
                    "interval_ms": [3020.0, 4220.0],
                    "seq": 10,
                },
            },
            "differences_from_old_history_probe": [
                "Same session/set/clock ids, event ids/boundaries/revisions, message ids and watermark as old probe.",
                "The A09 base leaves are created by the same two-call pattern as old probe: L1+R1 then R2; candidate dicts in this script include explicit revision=1 (A09 default is 1; semantically identical).",
                "New code paths exercised after that: A09 B7-R5 replan / replace_existing, no-revision leaf sync, duplicate/stale/repeated snapshot states, and watermark-stage traces.",
                "No real input, no changed expected fixture and no production source/config/test write.",
            ],
            "cases": self.cases,
            "receipt_catalog": self.receipt_catalog,
            "checks": self.checks,
            "observations": self.observations,
            "summary": {
                "cases": len(self.cases),
                "steps": sum(len(case["steps"]) for case in self.cases),
                "checks_total": len(self.checks),
                "checks_passed": passed,
                "checks_failed": failed,
                "synthetic_only": True,
                "count_owner": "A09",
            },
        }


def _base(rec: Recorder) -> tuple[CoordinationLedger, RepetitionLedger]:
    state = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": T3_WAIT_MS, "clock_group_id": CLOCK},
    )
    ledger = RepetitionLedger(session_id=SESSION, set_id=SET)
    base_a = ledger.ingest_candidates(
        main=[
            candidate("left", "L1", 1020.0, 2220.0),
            candidate("right", "R1", 1000.0, 2200.0),
        ]
    )
    rec.record(
        state,
        ledger,
        step_name="a09_base_L1_R1",
        operation="A09.ingest_candidates(main=[L1,R1])",
        a09_result=base_a,
    )
    base_b = ledger.ingest_candidates(main=[candidate("right", "R2", 3000.0, 4200.0)])
    rec.record(
        state,
        ledger,
        step_name="a09_base_R2",
        operation="A09.ingest_candidates(main=[R2])",
        a09_result=base_b,
    )
    return state, ledger


def _setup_to_revision(
    rec: Recorder, state: CoordinationLedger, ledger: RepetitionLedger
) -> tuple[Any, Any, Any]:
    rec.record(
        state,
        ledger,
        step_name="before_any_a15_event",
        operation="read snapshots: empty A15, three A09 base leaves",
    )
    r1_update = state.ingest(event("right", 1, 1000.0, prefix="rep-R"), message_id="r1")
    rec.record(
        state,
        ledger,
        step_name="a15_ingest_r1",
        operation="A15.CoordinationLedger.ingest(rep-R1@1, message_id=r1)",
        a15_update=r1_update,
    )
    r2_update = state.ingest(event("right", 2, 3000.0, prefix="rep-R"), message_id="r2")
    rec.record(
        state,
        ledger,
        step_name="a15_ingest_r2",
        operation="A15.CoordinationLedger.ingest(rep-R2@1, message_id=r2)",
        a15_update=r2_update,
    )
    l1_update = state.ingest(event("left", 1, 1020.0, prefix="rep-L"), message_id="l1")
    rec.record(
        state,
        ledger,
        step_name="a15_ingest_l1_v1",
        operation="A15.CoordinationLedger.ingest(rep-L1@1, message_id=l1)",
        a15_update=l1_update,
    )
    watermark = state.advance_watermark(WATERMARK_MS)
    rec.record(
        state,
        ledger,
        step_name="a15_watermark_5000",
        operation="A15.CoordinationLedger.advance_watermark(5000)",
        a15_update=watermark,
    )
    first_write = ledger.ingest_pairing_receipts(watermark.new_receipts)
    rec.record(
        state,
        ledger,
        step_name="a09_initial_append",
        operation="A09.ingest_pairing_receipts(A15 initial new_receipts)",
        a09_result=first_write,
        input_receipts=list(watermark.new_receipts),
    )
    revised = state.ingest(
        event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2",
        seq=10,
    )
    rec.record(
        state,
        ledger,
        step_name="a15_ingest_l1_rev2",
        operation="A15.CoordinationLedger.ingest(rep-L1@2, message_id=l1-rev2, seq=10)",
        a15_update=revised,
    )
    return watermark, first_write, revised


def _setup(rec: Recorder) -> tuple[CoordinationLedger, RepetitionLedger, Any, Any, Any]:
    state, ledger = _base(rec)
    watermark, first_write, revised = _setup_to_revision(rec, state, ledger)
    return state, ledger, watermark, first_write, revised


def _check_setup(rec: Recorder, watermark: Any, first_write: Any, revised: Any) -> None:
    rec.check(
        "B7-13-A15-INITIAL-RECEIPTS",
        "Initial A15 finalized set has one paired receipt and one unmatched R2 receipt",
        [RECEIPT_OLD_PAIR, RECEIPT_OLD_R2_UNPAIRED],
        [receipt["id"] for receipt in watermark.new_receipts],
        ["a15_watermark_5000"],
    )
    rec.check(
        "B7-13-A09-INITIAL-COUNTS",
        "A09 initial append writes one group for L1@1+R1@1; counts owner is A09",
        {"completed_roundtrip": 3, "event_units": 2, "bilateral_groups": 1},
        {
            "completed_roundtrip": first_write.counts.completed_roundtrip,
            "event_units": first_write.counts.event_units,
            "bilateral_groups": first_write.counts.bilateral_groups,
        },
        ["a09_initial_append"],
    )
    group = first_write.bilateral_groups[0]
    rec.check(
        "B7-13-A09-INITIAL-MEMBERS",
        "Initial A09 relation is L1 rev1 + R1 rev1, identity checked below group count",
        {
            "id": OLD_GROUP_ID,
            "members": ["rep-L1", "rep-R1"],
            "pairing_version": V1,
            "revision": 1,
        },
        {
            "id": group.id,
            "members": list(group.member_ids),
            "pairing_version": group.pairing_version,
            "revision": group.revision,
        },
        ["a09_initial_append"],
    )
    rec.check(
        "B7-13-A15-REVISION-MATCH",
        "A15 T4 revision changes the accepted draft pair to L1 rev2 + R2 rev1",
        [["rep-L1", 2, "rep-R2", 1]],
        [
            [m.left_id, m.left_revision, m.right_id, m.right_revision]
            for m in revised.pairing.matches
        ],
        ["a15_ingest_l1_rev2"],
    )
    rec.check(
        "B7-13-A15-REVISION-VERSION",
        "Revision changes the A15 pairing version and emits new receipt ids",
        {
            "version": V2,
            "new_ids": [RECEIPT_NEW_PAIR, RECEIPT_NEW_R1_UNPAIRED],
            "action": "revision_updated",
            "changed": True,
        },
        {
            "version": revised.pairing.pairing_version,
            "new_ids": list(revised.new_receipt_ids),
            "action": revised.action,
            "changed": revised.changed,
        },
        ["a15_ingest_l1_rev2"],
    )


def scenario_legacy_append(rec: Recorder) -> None:
    rec.start_case(
        "legacy_append",
        "After A15 T4 revision, append only revised.new_receipts to the same A09 ledger that still holds old rev1 leaves.",
    )
    state, ledger, watermark, first_write, revised = _setup(rec)
    _check_setup(rec, watermark, first_write, revised)
    legacy = ledger.ingest_pairing_receipts(revised.new_receipts)
    rec.record(
        state,
        ledger,
        step_name="a09_legacy_append_new_receipts_to_old_leaves",
        operation="A09.ingest_pairing_receipts(revised.new_receipts) with A09 leaves still rev1",
        a09_result=legacy,
        input_receipts=list(revised.new_receipts),
    )
    view = ledger.active_reps()
    rec.check(
        "B7-13-LEGACY-BLOCKED-BY-REVISION",
        "Old-leaf append cannot apply new pair: member_revision_mismatch; old group/counts remain",
        {
            "changed": False,
            "counts": {
                "event_units": 2,
                "completed_roundtrip": 3,
                "bilateral_groups": 1,
            },
            "active_member_ids": ["rep-L1", "rep-R1"],
            "rejected": [
                {"receipt_id": RECEIPT_NEW_PAIR, "reason": "member_revision_mismatch"}
            ],
            "counts_older_rejected_error_present": False,
        },
        {
            "changed": legacy.changed,
            "counts": {
                "event_units": legacy.counts.event_units,
                "completed_roundtrip": legacy.counts.completed_roundtrip,
                "bilateral_groups": legacy.counts.bilateral_groups,
            },
            "active_member_ids": list(view.bilateral_groups[0].member_ids),
            "rejected": [
                {"receipt_id": item.get("receipt_id"), "reason": item.get("reason")}
                for item in legacy.receipt_results
                if item.get("status") == "rejected"
            ],
            "counts_older_rejected_error_present": any(
                item.get("reason") == "member_already_grouped"
                for item in legacy.receipt_results
            ),
        },
        ["a09_legacy_append_new_receipts_to_old_leaves"],
    )
    rec.check(
        "B7-13-LEGACY-EVIDENCE-STORED",
        "A09 stored the newly supplied evidence ids even though changed=False and one receipt was rejected for grouping",
        [RECEIPT_NEW_PAIR, RECEIPT_NEW_R1_UNPAIRED],
        list(legacy.accepted_evidence_ids),
        ["a09_legacy_append_new_receipts_to_old_leaves"],
    )
    rec.observe(
        "legacy_append_summary",
        {
            "changed": legacy.changed,
            "counts": legacy.counts.to_dict(),
            "new_group_ids": list(legacy.new_group_ids),
            "rejected_reasons": [
                [item.get("receipt_id"), item.get("reason")]
                for item in legacy.receipt_results
                if item.get("status") == "rejected"
            ],
            "active_group_ids": [group.id for group in view.bilateral_groups],
            "superseded_group_ids": [
                group.id for group in view.superseded_bilateral_groups
            ],
        },
    )


def scenario_leaf_then_snapshot(rec: Recorder) -> None:
    rec.start_case(
        "leaf_then_snapshot",
        "Sync the revised L1 rev2 leaf into A09, then atomically replan with A15 snapshot().finalized_receipts (full current set).",
    )
    state, ledger, watermark, first_write, revised = _setup(rec)
    leaf_update = ledger.ingest_candidates(
        main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)]
    )
    rec.record(
        state,
        ledger,
        step_name="a09_sync_revised_leaf_l1_rev2",
        operation="A09.ingest_candidates(main=[L1 rev2 3020..4220])",
        a09_result=leaf_update,
    )
    snapshot = state.snapshot()
    snapshot_receipts = list(snapshot.finalized_receipts)
    rec.check(
        "B7-13-LEAF-SUPERSEDES-OLD-GROUP-TEMPORARILY",
        "Leaf revision alone retires old group and leaves three countable uncoupled leaves until snapshot replan",
        {
            "changed": True,
            "event_units": 3,
            "completed_roundtrip": 3,
            "bilateral_groups": 0,
            "superseded_old_group": OLD_GROUP_ID,
        },
        {
            "changed": leaf_update.changed,
            "event_units": leaf_update.counts.event_units,
            "completed_roundtrip": leaf_update.counts.completed_roundtrip,
            "bilateral_groups": leaf_update.counts.bilateral_groups,
            "superseded_old_group": list(leaf_update.superseded_group_ids)[0]
            if leaf_update.superseded_group_ids
            else None,
        },
        ["a09_sync_revised_leaf_l1_rev2"],
    )
    rec.check(
        "B7-13-A15-FULL-SNAPSHOT-EQUALS-NEW-DELTA",
        "After T4 revision, A15 snapshot().finalized_receipts is exactly the current full set, not only an append log",
        {
            "ids": [RECEIPT_NEW_PAIR, RECEIPT_NEW_R1_UNPAIRED],
            "version": V2,
            "equal_to_revision_new_receipts": True,
        },
        {
            "ids": [receipt["id"] for receipt in snapshot_receipts],
            "version": snapshot.finalized_pairing.pairing_version,
            "equal_to_revision_new_receipts": snapshot_receipts
            == list(revised.new_receipts),
        },
        ["a15_ingest_l1_rev2", "a09_sync_revised_leaf_l1_rev2"],
    )
    rec.record(
        state,
        ledger,
        step_name="before_replan_read_a15_snapshot",
        operation="A15.CoordinationLedger.snapshot() -> finalized_receipts full current set",
    )
    replan = ledger.replan_pairing_receipts(snapshot_receipts)
    rec.record(
        state,
        ledger,
        step_name="a09_replan_with_a15_finalized_snapshot",
        operation="A09.replan_pairing_receipts(A15 snapshot().finalized_receipts full current set)",
        a09_result=replan,
        input_receipts=snapshot_receipts,
    )
    view = ledger.active_reps()
    rec.check(
        "B7-13-REPLAN-ATOMIC-NEW-MATCH",
        "Full snapshot replan restores one active group L1 rev2 + R2 rev1, with R1 unpaired and 2 event units",
        {
            "changed": True,
            "counts": {
                "completed_roundtrip": 3,
                "event_units": 2,
                "bilateral_groups": 1,
            },
            "members": ["rep-L1", "rep-R2"],
            "member_revisions": {"rep-L1": 2, "rep-R2": 1},
            "pairing_version": V2,
            "old_group_retired": True,
        },
        {
            "changed": replan.changed,
            "counts": {
                "completed_roundtrip": replan.counts.completed_roundtrip,
                "event_units": replan.counts.event_units,
                "bilateral_groups": replan.counts.bilateral_groups,
            },
            "members": list(view.bilateral_groups[0].member_ids)
            if view.bilateral_groups
            else [],
            "member_revisions": rec._group_revision_map(view.bilateral_groups[0])
            if view.bilateral_groups
            else None,
            "pairing_version": view.bilateral_groups[0].pairing_version
            if view.bilateral_groups
            else None,
            "old_group_retired": any(
                group.id == OLD_GROUP_ID for group in view.superseded_bilateral_groups
            ),
        },
        ["a09_replan_with_a15_finalized_snapshot"],
    )
    rec.check(
        "B7-13-REPLAN-RETIRES-OLD-RECEIPTS",
        "Full snapshot retires both old receipts, exposes only new active set, and leaves R1 unpaired not grouped",
        {
            "superseded_old_ids": sorted([RECEIPT_OLD_PAIR, RECEIPT_OLD_R2_UNPAIRED]),
            "new_receipt_results": [
                {"receipt_id": RECEIPT_NEW_R1_UNPAIRED, "status": "unpaired"},
                {"receipt_id": RECEIPT_NEW_PAIR, "status": "grouped"},
            ],
            "r1_in_active_group": False,
        },
        {
            "superseded_old_ids": sorted(view.superseded_pairing_receipt_ids),
            "new_receipt_results": [
                {"receipt_id": item["receipt_id"], "status": item["status"]}
                for item in replan.receipt_results
            ],
            "r1_in_active_group": any(
                "rep-R1" in group.member_ids for group in view.bilateral_groups
            ),
        },
        ["a09_replan_with_a15_finalized_snapshot"],
    )
    replan_notices = [n for n in replan.new_notices if n.reason == "pairing_replan"]
    rec.check(
        "B7-13-REPLAN-NOTICE",
        "A09 emits one pairing_replan notice covering new relation members/earliest start",
        {
            "count": 1,
            "reason": "pairing_replan",
            "affected": ["rep-L1", "rep-R2"],
            "earliest_ms": 3000.0,
        },
        {
            "count": len(replan_notices),
            "reason": replan_notices[0].reason if replan_notices else None,
            "affected": list(replan_notices[0].affected_ids) if replan_notices else [],
            "earliest_ms": replan_notices[0].earliest_affected_ms
            if replan_notices
            else None,
        },
        ["a09_replan_with_a15_finalized_snapshot"],
    )
    rec.observe(
        "leaf_then_snapshot_summary",
        {
            "leaf_update_counts": leaf_update.counts.to_dict(),
            "replan_changed": replan.changed,
            "replan_counts": replan.counts.to_dict(),
            "active_group_ids": [group.id for group in view.bilateral_groups],
            "retired_group_ids": [
                group.id for group in view.superseded_bilateral_groups
            ],
            "superseded_pairing_receipt_ids": list(view.superseded_pairing_receipt_ids),
            "new_notice_count": len(replan.new_notices),
        },
    )


def scenario_duplicate(rec: Recorder) -> None:
    rec.start_case(
        "duplicate",
        "After the valid full snapshot replan: replay snapshot (same/reversed), A15 same message, same content with new message id, repeated snapshot reads, repeated/advanced watermark.",
    )
    state, ledger, watermark, first_write, revised = _setup(rec)
    ledger.ingest_candidates(main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    snapshot_receipts = list(state.snapshot().finalized_receipts)
    base_replan = ledger.replan_pairing_receipts(snapshot_receipts)
    rec.record(
        state,
        ledger,
        step_name="baseline_leaf_then_snapshot_replan",
        operation="A09.ingest_candidates(L1 rev2) then replan(A15 full snapshot)",
        a09_result=base_replan,
        input_receipts=snapshot_receipts,
    )
    baseline_view = ledger.active_reps().to_dict()
    baseline_state = state.snapshot().to_dict()

    same = ledger.replan_pairing_receipts(snapshot_receipts)
    rec.record(
        state,
        ledger,
        step_name="a09_replan_same_snapshot_replay",
        operation="A09.replan_pairing_receipts(same snapshot again)",
        a09_result=same,
        input_receipts=snapshot_receipts,
    )
    rec.check(
        "B7-13-REPLAN-REPLAY-IDEMPOTENT",
        "Replaying exact full snapshot: changed=False, no new groups/notices, observable A09 state identical",
        {"changed": False, "same_a09_state": True, "new_groups": [], "new_notices": []},
        {
            "changed": same.changed,
            "same_a09_state": ledger.active_reps().to_dict() == baseline_view,
            "new_groups": list(same.new_group_ids),
            "new_notices": [n.notice_id for n in same.new_notices],
        },
        ["a09_replan_same_snapshot_replay"],
    )
    reversed_snapshot = list(reversed(snapshot_receipts))
    rev_order = ledger.replan_pairing_receipts(reversed_snapshot)
    rec.record(
        state,
        ledger,
        step_name="a09_replan_reversed_snapshot_replay",
        operation="A09.replan_pairing_receipts(reversed snapshot order)",
        a09_result=rev_order,
        input_receipts=reversed_snapshot,
    )
    rec.check(
        "B7-13-REPLAN-ORDER-INSENSITIVE",
        "Reversed full snapshot is idempotent; A09 state and current group identity/revision unchanged",
        {"changed": False, "same_a09_state": True},
        {
            "changed": rev_order.changed,
            "same_a09_state": ledger.active_reps().to_dict() == baseline_view,
        },
        ["a09_replan_reversed_snapshot_replay"],
    )

    same_message = state.ingest(
        event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2",
        seq=10,
    )
    rec.record(
        state,
        ledger,
        step_name="a15_duplicate_same_message_id",
        operation="A15.ingest(same L1 rev2, message_id=l1-rev2, seq=10)",
        a15_update=same_message,
    )
    rec.check(
        "B7-13-DUPLICATE-MESSAGE-NOOP",
        "Same message id+payload is duplicate_message, changed=False, no new receipt, snapshot and A09 counts unchanged",
        {
            "action": "duplicate_message",
            "changed": False,
            "new_receipt_ids": [],
            "snapshot_unchanged": True,
        },
        {
            "action": same_message.action,
            "changed": same_message.changed,
            "new_receipt_ids": list(same_message.new_receipt_ids),
            "snapshot_unchanged": state.snapshot().to_dict() == baseline_state,
        },
        ["a15_duplicate_same_message_id"],
    )
    rec.check(
        "B7-13-F01-DUPLICATE-NOTE-CLEAN",
        "A no-op duplicate (no relationship change) must not repeat requires_replay",
        {"contains_requires_replay": False},
        {"contains_requires_replay": REPLAY_NOTE in same_message.notes},
        ["a15_duplicate_same_message_id"],
    )
    copy_message = state.ingest(
        event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2-copy",
        seq=11,
    )
    rec.record(
        state,
        ledger,
        step_name="a15_same_content_new_message_id",
        operation="A15.ingest(same content, message_id=l1-rev2-copy, seq=11)",
        a15_update=copy_message,
    )
    rec.check(
        "B7-13-SAME-CONTENT-NEW-MESSAGE-NOOP",
        "Same content under a fresh message id is duplicate_event, changed=False, no new receipt; snapshot unchanged",
        {
            "action": "duplicate_event",
            "changed": False,
            "new_receipt_ids": [],
            "snapshot_unchanged": True,
        },
        {
            "action": copy_message.action,
            "changed": copy_message.changed,
            "new_receipt_ids": list(copy_message.new_receipt_ids),
            "snapshot_unchanged": state.snapshot().to_dict() == baseline_state,
        },
        ["a15_same_content_new_message_id"],
    )
    rec.check(
        "B7-13-F01-DUPLICATE-EVENT-NOTE-CLEAN",
        "A duplicate_event with no relationship change must not repeat requires_replay",
        {"contains_requires_replay": False},
        {"contains_requires_replay": REPLAY_NOTE in copy_message.notes},
        ["a15_same_content_new_message_id"],
    )
    snap_a = state.snapshot()
    snap_b = state.snapshot()
    rec.record(
        state,
        ledger,
        step_name="a15_repeated_snapshot_read",
        operation="A15.CoordinationLedger.snapshot() twice in a row",
    )
    rec.check(
        "B7-13-REPEATED-SNAPSHOT-READ-STABLE",
        "Repeated snapshot fetch changes neither its complete content nor receipt ids/versions",
        {
            "equal": True,
            "finalized_receipt_ids": [RECEIPT_NEW_PAIR, RECEIPT_NEW_R1_UNPAIRED],
        },
        {
            "equal": snap_a.to_dict() == snap_b.to_dict(),
            "finalized_receipt_ids": [r["id"] for r in snap_b.finalized_receipts],
        },
        ["a15_repeated_snapshot_read"],
    )
    same_watermark = state.advance_watermark(WATERMARK_MS)
    rec.record(
        state,
        ledger,
        step_name="a15_repeat_watermark_5000",
        operation="A15.CoordinationLedger.advance_watermark(5000) again",
        a15_update=same_watermark,
    )
    rec.check(
        "B7-13-SAME-WATERMARK-NOOP",
        "Same watermark after all mature: changed=False, no new receipt, same snapshot/version",
        {"changed": False, "new_receipt_ids": [], "version": V2},
        {
            "changed": same_watermark.changed,
            "new_receipt_ids": list(same_watermark.new_receipt_ids),
            "version": state.snapshot().pairing.pairing_version,
        },
        ["a15_repeat_watermark_5000"],
    )
    rec.check(
        "B7-13-F01-SAME-WATERMARK-NOTE-CLEAN",
        "No-op repeat watermark with no membership change must not repeat requires_replay",
        {"contains_requires_replay": False},
        {"contains_requires_replay": REPLAY_NOTE in same_watermark.notes},
        ["a15_repeat_watermark_5000"],
    )
    higher_watermark = state.advance_watermark(5100.0)
    rec.record(
        state,
        ledger,
        step_name="a15_watermark_5100_no_new_maturity",
        operation="A15.CoordinationLedger.advance_watermark(5100), no new event maturity",
        a15_update=higher_watermark,
    )
    rec.check(
        "B7-13-WATERMARK-ADVANCE-NO-NEW-RECEIPT",
        "Advancing watermark without new event maturity emits no new receipt and keeps finalized snapshot/version",
        {
            "new_receipt_ids": [],
            "version": V2,
            "finalized_receipt_ids": [RECEIPT_NEW_PAIR, RECEIPT_NEW_R1_UNPAIRED],
        },
        {
            "new_receipt_ids": list(higher_watermark.new_receipt_ids),
            "version": state.snapshot().pairing.pairing_version,
            "finalized_receipt_ids": [
                r["id"] for r in state.snapshot().finalized_receipts
            ],
        },
        ["a15_watermark_5100_no_new_maturity"],
    )
    rec.check(
        "B7-13-A09-STATE-UNCHANGED-BY-A15-NOOPS",
        "All A15 no-op operations left A09 observable state/counts/groups untouched",
        {"same_a09_state": True},
        {"same_a09_state": ledger.active_reps().to_dict() == baseline_view},
        [
            "a15_duplicate_same_message_id",
            "a15_same_content_new_message_id",
            "a15_repeat_watermark_5000",
        ],
    )


def scenario_stale(rec: Recorder) -> None:
    rec.start_case(
        "stale",
        "After valid leaf+snapshot replan, try old pre-revision snapshot (replan and append), and deliver old L1 rev1 late to A15 with a fresh message id.",
    )
    state, ledger, watermark, first_write, revised = _setup(rec)
    ledger.ingest_candidates(main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)])
    snapshot_receipts = list(state.snapshot().finalized_receipts)
    ledger.replan_pairing_receipts(snapshot_receipts)
    rec.record(
        state,
        ledger,
        step_name="baseline_new_pair_before_stale_tests",
        operation="A09 leaf sync L1 rev2 + replan(A15 new full snapshot)",
    )
    baseline_view = ledger.active_reps().to_dict()
    old_snapshot = list(first_write.accepted_evidence_ids)
    assert set(old_snapshot) == {RECEIPT_OLD_PAIR, RECEIPT_OLD_R2_UNPAIRED}
    # The old_snapshot ids map to previously delivered receipts; reconstruct
    # exact full old receipt dicts from the initial watermark update in the
    # setup trace to avoid any guessed/rebuilt payload.
    old_receipts = [
        receipt
        for receipt in rec.receipt_catalog.values()
        if receipt["id"] in {RECEIPT_OLD_PAIR, RECEIPT_OLD_R2_UNPAIRED}
    ]
    # Keep input order deterministic to match A15 ordering.
    old_receipts = sorted(
        old_receipts,
        key=lambda receipt: 0 if receipt["id"] == RECEIPT_OLD_PAIR else 1,
    )
    old_replan = ledger.replan_pairing_receipts(old_receipts)
    rec.record(
        state,
        ledger,
        step_name="a09_replan_old_snapshot_after_new_pair",
        operation="A09.replan_pairing_receipts(old L1rev1+R1 snapshot) after new relation active",
        a09_result=old_replan,
        input_receipts=old_receipts,
    )
    rec.check(
        "B7-13-STALE-SNAPSHOT-REJECTED",
        "Old full snapshot is atomically rejected by stale version guard; active new pair/counts/notices unchanged",
        {
            "changed": False,
            "notes_contains": True,
            "same_a09_state": True,
        },
        {
            "changed": old_replan.changed,
            "notes_contains": "stale_pairing_snapshot_rejected:stale_pairing_snapshot_version"
            in old_replan.notes,
            "same_a09_state": ledger.active_reps().to_dict() == baseline_view,
        },
        ["a09_replan_old_snapshot_after_new_pair"],
    )
    old_replace = ledger.ingest_pairing_receipts(old_receipts, replace_existing=True)
    rec.record(
        state,
        ledger,
        step_name="a09_replace_existing_old_snapshot_after_new_pair",
        operation="A09.ingest_pairing_receipts(old snapshot, replace_existing=True) after new relation active",
        a09_result=old_replace,
        input_receipts=old_receipts,
    )
    rec.check(
        "B7-13-STALE-SNAPSHOT-REJECTED-BOTH-APIS",
        "Both replan and replace_existing=True reject the same stale snapshot atomically",
        {"changed": False, "same_state": True},
        {
            "changed": old_replace.changed,
            "same_state": ledger.active_reps().to_dict() == baseline_view,
        },
        ["a09_replace_existing_old_snapshot_after_new_pair"],
    )
    old_append = ledger.ingest_pairing_receipts(old_receipts)
    rec.record(
        state,
        ledger,
        step_name="a09_default_append_old_snapshot_after_new_pair",
        operation="A09.ingest_pairing_receipts(old snapshot) default append after new relation active",
        a09_result=old_append,
        input_receipts=old_receipts,
    )
    rec.check(
        "B7-13-OLD-APPEND-DOES-NOT-RESURRECT",
        "Default append of old receipts after replan is no-op and never resurrects L1 rev1 + R1",
        {"changed": False, "same_state": True},
        {
            "changed": old_append.changed,
            "same_state": ledger.active_reps().to_dict() == baseline_view,
        },
        ["a09_default_append_old_snapshot_after_new_pair"],
    )
    old_revision_late = state.ingest(
        event("left", 1, 1020.0, revision=1, prefix="rep-L"),
        message_id="late-old-rev1",
        seq=12,
    )
    rec.record(
        state,
        ledger,
        step_name="a15_old_revision_arrives_late",
        operation="A15.ingest(old L1 rev1 content, fresh message_id=late-old-rev1, seq=12)",
        a15_update=old_revision_late,
    )
    rec.check(
        "B7-13-A15-OLD-REVISION-STALE",
        "Late old revision is stale_revision with changed=False/no new receipt; rev2 snapshot/version/leaf stay current",
        {
            "action": "stale_revision",
            "changed": False,
            "out_of_order": True,
            "new_receipt_ids": [],
            "current_left_revision": 2,
            "version": V2,
        },
        {
            "action": old_revision_late.action,
            "changed": old_revision_late.changed,
            "out_of_order": old_revision_late.out_of_order,
            "new_receipt_ids": list(old_revision_late.new_receipt_ids),
            "current_left_revision": next(
                e.revision for e in state.snapshot().events if e.side == "left"
            ),
            "version": state.snapshot().pairing.pairing_version,
        },
        ["a15_old_revision_arrives_late"],
    )
    rec.check(
        "B7-13-F01-STALE-REVISION-NOTE-CLEAN",
        "Late old revision (no accepted change) must not repeat requires_replay after earlier T4 happened",
        {"contains_requires_replay": False},
        {"contains_requires_replay": REPLAY_NOTE in old_revision_late.notes},
        ["a15_old_revision_arrives_late"],
    )
    current_receipts = list(state.snapshot().finalized_receipts)
    after_stale_replan = ledger.replan_pairing_receipts(current_receipts)
    rec.record(
        state,
        ledger,
        step_name="a09_replan_current_snapshot_after_stale_attempts",
        operation="A09.replan_pairing_receipts(current A15 finalized snapshot) after stale rejection",
        a09_result=after_stale_replan,
        input_receipts=current_receipts,
    )
    rec.check(
        "B7-13-NEW-RELATION-SURVIVES-STALE",
        "After stale attempts, the current snapshot remains idempotent and the active group is still L1 rev2 + R2 rev1",
        {
            "changed": False,
            "active_members": ["rep-L1", "rep-R2"],
            "active_revisions": {"rep-L1": 2, "rep-R2": 1},
        },
        {
            "changed": after_stale_replan.changed,
            "active_members": list(ledger.active_reps().bilateral_groups[0].member_ids),
            "active_revisions": rec._group_revision_map(
                ledger.active_reps().bilateral_groups[0]
            ),
        },
        ["a09_replan_current_snapshot_after_stale_attempts"],
    )


def scenario_watermark(rec: Recorder) -> None:
    rec.start_case(
        "watermark_before_after",
        "Same vector with A09 base leaves; record A15 draft vs finalized receipts across watermark 2699, 2700, 2719, 2720, 4699, 4700, 5000 ms. No A09 receipt write until the final snapshot step.",
    )
    state, ledger = _base(rec)
    updates: dict[str, Any] = {}
    for label, message_id, item in (
        ("r1", "r1", event("right", 1, 1000.0, prefix="rep-R")),
        ("r2", "r2", event("right", 2, 3000.0, prefix="rep-R")),
        ("l1", "l1", event("left", 1, 1020.0, prefix="rep-L")),
    ):
        update = state.ingest(item, message_id=message_id)
        updates[label] = update
        rec.record(
            state,
            ledger,
            step_name=f"a15_ingest_{label}_before_watermark",
            operation=f"A15.CoordinationLedger.ingest({label}) before any watermark",
            a15_update=update,
        )
    rec.check(
        "B7-13-BEFORE-WATERMARK-NO-FINAL",
        "After all three events but before watermark: draft match exists but no finalized pairing/receipts; all three pending",
        {
            "finalized_pairing_none": True,
            "finalized_receipt_ids": [],
            "draft_matches": [["rep-L1", 1, "rep-R1", 1]],
            "pending": ["rep-L1", "rep-R1", "rep-R2"],
            "all_ingest_new_receipts_empty": True,
        },
        {
            "finalized_pairing_none": state.snapshot().finalized_pairing is None,
            "finalized_receipt_ids": [
                r["id"] for r in state.snapshot().finalized_receipts
            ],
            "draft_matches": [
                [m.left_id, m.left_revision, m.right_id, m.right_revision]
                for m in state.snapshot().pairing.matches
            ],
            "pending": list(state.snapshot().pending_event_ids),
            "all_ingest_new_receipts_empty": all(
                not updates[key].new_receipts for key in ("r1", "r2", "l1")
            ),
        },
        [
            "a15_ingest_r1_before_watermark",
            "a15_ingest_r2_before_watermark",
            "a15_ingest_l1_before_watermark",
        ],
    )
    watermark_results = {}
    for watermark in (2699.0, 2700.0, 2719.0, 2720.0, 4699.0, 4700.0, 5000.0):
        update = state.advance_watermark(watermark)
        watermark_results[watermark] = update
        rec.record(
            state,
            ledger,
            step_name=f"a15_watermark_{int(watermark)}",
            operation=f"A15.CoordinationLedger.advance_watermark({watermark})",
            a15_update=update,
        )
    rows = {
        row["step_name"]: row
        for row in next(c for c in rec.cases if c["case"] == "watermark_before_after")[
            "steps"
        ]
    }
    rec.check(
        "B7-13-WATERMARK-2699-STILL-PENDING",
        "2699 ms: all three pending, no finalized receipts/new receipts",
        {
            "new_receipt_ids": [],
            "pending": ["rep-L1", "rep-R1", "rep-R2"],
            "finalized_receipt_ids": [],
        },
        {
            "new_receipt_ids": rows["a15_watermark_2699"]["new_receipt_ids"],
            "pending": rows["a15_watermark_2699"]["pending_event_ids"],
            "finalized_receipt_ids": rows["a15_watermark_2699"]["receipt_ids"],
        },
        ["a15_watermark_2699"],
    )
    status_2700 = (
        rec.receipt_catalog[rows["a15_watermark_2700"]["receipt_ids"][0]]["payload"][
            "pairing_status"
        ]
        if len(rows["a15_watermark_2700"]["receipt_ids"]) == 1
        else None
    )
    rec.check(
        "B7-13-WATERMARK-2700-PARTIAL-MATURITY",
        "2700 ms matures only R1: one single-member unpaired receipt; finalized version differs from all-event draft",
        {
            "new_receipt_ids": [RECEIPT_R1_UNPAIRED_AT_2700],
            "finalized_version": V_WM2700,
            "draft_version": V1,
            "pending": ["rep-L1", "rep-R2"],
            "finalized_status": "unpaired",
        },
        {
            "new_receipt_ids": rows["a15_watermark_2700"]["new_receipt_ids"],
            "finalized_version": rows["a15_watermark_2700"][
                "finalized_pairing_version"
            ],
            "draft_version": rows["a15_watermark_2700"]["pairing_version"],
            "pending": rows["a15_watermark_2700"]["pending_event_ids"],
            "finalized_status": status_2700,
        },
        ["a15_watermark_2700"],
    )
    rec.check(
        "B7-13-WATERMARK-2720-PAIR-MATURES",
        "2720 ms: L1+R1 mature pair appears with a new version/id; R2 still pending",
        {
            "new_receipt_ids": [RECEIPT_PAIR_AT_2720],
            "finalized_version": V_WM2720,
            "pending": ["rep-R2"],
        },
        {
            "new_receipt_ids": rows["a15_watermark_2720"]["new_receipt_ids"],
            "finalized_version": rows["a15_watermark_2720"][
                "finalized_pairing_version"
            ],
            "pending": rows["a15_watermark_2720"]["pending_event_ids"],
        },
        ["a15_watermark_2720"],
    )
    rec.check(
        "B7-13-WATERMARK-4700-COMPLETE-SNAPSHOT",
        "4700 ms: R2 matures too; full finalized snapshot returns to two receipts and the V1 full-draft version; no pending",
        {
            "new_receipt_ids": [RECEIPT_OLD_PAIR, RECEIPT_OLD_R2_UNPAIRED],
            "pairing_version": V1,
            "pending": [],
        },
        {
            "new_receipt_ids": rows["a15_watermark_4700"]["new_receipt_ids"],
            "pairing_version": rows["a15_watermark_4700"]["pairing_version"],
            "pending": rows["a15_watermark_4700"]["pending_event_ids"],
        },
        ["a15_watermark_4700"],
    )
    rec.check(
        "B7-13-WATERMARK-5000-NOOP",
        "5000 ms after 4700: no new receipts, same V1 snapshot; before any A09 call counts stay independent 3 leaves/0 groups",
        {
            "new_receipt_ids": [],
            "pairing_version": V1,
            "a09_event_units": 3,
            "a09_bilateral_groups": 0,
        },
        {
            "new_receipt_ids": rows["a15_watermark_5000"]["new_receipt_ids"],
            "pairing_version": rows["a15_watermark_5000"]["pairing_version"],
            "a09_event_units": rows["a15_watermark_5000"]["counts"]["event_units"],
            "a09_bilateral_groups": rows["a15_watermark_5000"]["counts"][
                "bilateral_groups"
            ],
        },
        ["a15_watermark_5000"],
    )
    rec.check(
        "B7-13-WATERMARK-VERSION-CHURN-OBSERVED",
        "Same matched members L1@1+R1@1 change pairing_version/receipt id when an unrelated R2 becomes mature (global snapshot identity; not a count change)",
        {
            "same_member_pair": True,
            "version_changed": True,
            "active_a09_groups_still_zero_before_replan": True,
        },
        {
            "same_member_pair": rows["a15_watermark_2720"]["finalized_matches"][0][
                "left_id"
            ]
            == rows["a15_watermark_4700"]["finalized_matches"][0]["left_id"]
            and rows["a15_watermark_2720"]["finalized_matches"][0]["right_id"]
            == rows["a15_watermark_4700"]["finalized_matches"][0]["right_id"],
            "version_changed": rows["a15_watermark_2720"]["finalized_pairing_version"]
            != rows["a15_watermark_4700"]["finalized_pairing_version"],
            "active_a09_groups_still_zero_before_replan": rows["a15_watermark_5000"][
                "counts"
            ]["bilateral_groups"]
            == 0,
        },
        ["a15_watermark_2720", "a15_watermark_4700", "a15_watermark_5000"],
    )
    rec.observe(
        "watermark_churn",
        {
            "draft_version_all_three_events": V1,
            "finalized_version_at_2700": V_WM2700,
            "finalized_version_at_2720": V_WM2720,
            "finalized_version_at_4700": V1,
            "memo": "Same L1@1+R1@1 member pair gets different receipt ids at 2720 and 4700 because R2 maturity changes the global pairing_version. A09 still had 0 groups because no receipt was submitted. Replan at 4700 would supersede/recreate group with same members; see watermark_replan_churn trace.",
        },
    )
    final_snapshot = state.snapshot()
    final_replan = ledger.replan_pairing_receipts(final_snapshot.finalized_receipts)
    rec.record(
        state,
        ledger,
        step_name="a09_final_replan_after_watermarks",
        operation="A09.replan_pairing_receipts(A15 final full snapshot at 5000)",
        a09_result=final_replan,
        input_receipts=list(final_snapshot.finalized_receipts),
    )
    rec.check(
        "B7-13-WATERMARK-FINAL-REPLAN",
        "After the full watermark trace, submitting the complete final snapshot writes one group and 2 units via A09",
        {
            "changed": True,
            "event_units": 2,
            "completed_roundtrip": 3,
            "bilateral_groups": 1,
            "members": ["rep-L1", "rep-R1"],
        },
        {
            "changed": final_replan.changed,
            "event_units": final_replan.counts.event_units,
            "completed_roundtrip": final_replan.counts.completed_roundtrip,
            "bilateral_groups": final_replan.counts.bilateral_groups,
            "members": list(final_replan.bilateral_groups[0].member_ids)
            if final_replan.bilateral_groups
            else [],
        },
        ["a09_final_replan_after_watermarks"],
    )


def scenario_watermark_replan_churn(rec: Recorder) -> None:
    rec.start_case(
        "watermark_replan_churn",
        "Fresh vector: A09 replans every matured full snapshot (2700, 2720, 4700, 5000) to observe active/retired identities and count stability.",
    )
    state, ledger = _base(rec)
    for label, message_id, item in (
        ("r1", "r1", event("right", 1, 1000.0, prefix="rep-R")),
        ("r2", "r2", event("right", 2, 3000.0, prefix="rep-R")),
        ("l1", "l1", event("left", 1, 1020.0, prefix="rep-L")),
    ):
        update = state.ingest(item, message_id=message_id)
        rec.record(
            state,
            ledger,
            step_name=f"a15_ingest_{label}",
            operation=f"A15.ingest({label}) before watermark",
            a15_update=update,
        )
    snapshots = {}
    for watermark in (2700.0, 2720.0, 4700.0, 5000.0):
        update = state.advance_watermark(watermark)
        rec.record(
            state,
            ledger,
            step_name=f"a15_watermark_{int(watermark)}",
            operation=f"A15.advance_watermark({watermark}) before A09 replan",
            a15_update=update,
        )
        receipts_now = list(state.snapshot().finalized_receipts)
        snapshots[watermark] = receipts_now
        replan = ledger.replan_pairing_receipts(receipts_now)
        rec.record(
            state,
            ledger,
            step_name=f"a09_replan_after_watermark_{int(watermark)}",
            operation=f"A09.replan_pairing_receipts(A15 snapshot at {watermark})",
            a09_result=replan,
            input_receipts=receipts_now,
        )
    rows = next(c for c in rec.cases if c["case"] == "watermark_replan_churn")["steps"]
    by_name = {row["step_name"]: row for row in rows}
    r2700 = by_name["a09_replan_after_watermark_2700"]
    r4700 = by_name["a09_replan_after_watermark_4700"]
    rec.check(
        "B7-13-WATERMARK-REPLAN-COUNTS-STABLE",
        "Even though group membership is re-versioned when extra R2 matures, A09 never double counts: event_units=2, completed=3 at mature snapshots",
        {
            "at4700_event_units": 2,
            "at4700_completed": 3,
            "at4700_groups": 1,
            "active_group_member_ids": ["rep-L1", "rep-R1"],
        },
        {
            "at4700_event_units": r4700["counts"]["event_units"],
            "at4700_completed": r4700["counts"]["completed_roundtrip"],
            "at4700_groups": r4700["counts"]["bilateral_groups"],
            "active_group_member_ids": r4700["active_groups"][0]["member_ids"]
            if r4700["active_groups"]
            else [],
        },
        ["a09_replan_after_watermark_4700"],
    )
    rec.check(
        "B7-13-WATERMARK-REPLAN-REVERSION",
        "At 4700 the old 2720 group is retired (revision2/superseded) and a new group with same member ids/new version is active; only one active group",
        {
            "old_2720_group_status": "superseded",
            "old_2720_group_retired": True,
            "active_group_count": 1,
            "active_version": V1,
        },
        {
            "old_2720_group_status": next(
                (
                    g["status"]
                    for g in r4700["retired_groups"]
                    if g["id"] == "bil-bg-a15-1f60357c6bc2185ed534f77c"
                ),
                None,
            ),
            "old_2720_group_retired": any(
                g["id"] == "bil-bg-a15-1f60357c6bc2185ed534f77c"
                for g in r4700["retired_groups"]
            ),
            "active_group_count": len(r4700["active_groups"]),
            "active_version": r4700["active_groups"][0]["pairing_version"]
            if r4700["active_groups"]
            else None,
        },
        ["a09_replan_after_watermark_4700"],
    )
    rec.check(
        "B7-13-WATERMARK-REPLAN-2700-UNPAIRED-NOT-GROUP",
        "At 2700 replan accepts an unpaired-only snapshot with no group; counts remain 3 independent units",
        {
            "changed": False,
            "event_units": 3,
            "bilateral_groups": 0,
        },
        {
            "changed": r2700["accepted"]["a09"]["changed"]
            if r2700["accepted"]["a09"]
            else None,
            "event_units": r2700["counts"]["event_units"],
            "bilateral_groups": r2700["counts"]["bilateral_groups"],
        },
        ["a09_replan_after_watermark_2700"],
    )
    rec.observe(
        "watermark_replan_churn",
        {
            "at2700_counts": r2700["counts"],
            "at4700_counts": r4700["counts"],
            "at4700_active_group": r4700["active_groups"],
            "at4700_retired_group_ids": [g["id"] for g in r4700["retired_groups"]],
            "note": "A09 replan at 4700 rolled same-member L1/R1 group due to new global pairing_version after unrelated R2 maturity; counts stable but caller should compare member identity/revision not group id/version only.",
        },
    )


def scenario_legacy_then_leaf(rec: Recorder) -> None:
    rec.start_case(
        "legacy_append_then_leaf_sync",
        "Extra ordering check: old-leaf append is rejected for grouping, then leaf sync arrives without calling replan; inspect whether new receipt becomes active and whether old receipts are retired explicitly.",
    )
    state, ledger, watermark, first_write, revised = _setup(rec)
    legacy = ledger.ingest_pairing_receipts(revised.new_receipts)
    rec.record(
        state,
        ledger,
        step_name="a09_legacy_append_before_leaf_sync",
        operation="A09.ingest_pairing_receipts(new receipts) while leaves rev1",
        a09_result=legacy,
        input_receipts=list(revised.new_receipts),
    )
    leaf = ledger.ingest_candidates(
        main=[candidate("left", "L1", 3020.0, 4220.0, revision=2)]
    )
    rec.record(
        state,
        ledger,
        step_name="a09_leaf_sync_after_old_append",
        operation="A09.ingest_candidates(L1 rev2) after previous append; no replan called",
        a09_result=leaf,
    )
    view = ledger.active_reps()
    rec.check(
        "B7-13-LEGACY-THEN-LEAF-CONVERGES",
        "Without replan, leaf sync re-evaluates previously stored new receipts and automatically groups L1 rev2 + R2 rev1; old group retired and counts2",
        {
            "event_units": 2,
            "bilateral_groups": 1,
            "members": ["rep-L1", "rep-R2"],
            "old_group_superseded": True,
            "superseded_receipt_ids_empty": True,
        },
        {
            "event_units": view.counts.event_units,
            "bilateral_groups": view.counts.bilateral_groups,
            "members": list(view.bilateral_groups[0].member_ids)
            if view.bilateral_groups
            else [],
            "old_group_superseded": OLD_GROUP_ID
            in [g.id for g in view.superseded_bilateral_groups],
            "superseded_receipt_ids_empty": view.superseded_pairing_receipt_ids == (),
        },
        ["a09_leaf_sync_after_old_append"],
    )
    after_auto = ledger.active_reps().to_dict()
    replan_after = ledger.replan_pairing_receipts(
        list(state.snapshot().finalized_receipts)
    )
    rec.record(
        state,
        ledger,
        step_name="a09_full_replan_after_auto_convergence",
        operation="A09.replan_pairing_receipts(current snapshot) after automatic convergence",
        a09_result=replan_after,
        input_receipts=list(state.snapshot().finalized_receipts),
    )
    view_after = ledger.active_reps()
    rec.check(
        "B7-13-REPLAN-AFTER-AUTO-CHANGED-FALSE-STILL-RETIRES",
        "Replan after auto convergence reports changed=False/no new notice but still sets superseded receipt ids for old receipts",
        {
            "changed": False,
            "new_notices": 0,
            "superseded_ids_now": sorted([RECEIPT_OLD_PAIR, RECEIPT_OLD_R2_UNPAIRED]),
            "state_actually_equal": False,
        },
        {
            "changed": replan_after.changed,
            "new_notices": len(replan_after.new_notices),
            "superseded_ids_now": sorted(view_after.superseded_pairing_receipt_ids),
            "state_actually_equal": view_after.to_dict() == after_auto,
        },
        ["a09_full_replan_after_auto_convergence"],
    )
    rec.observe(
        "legacy_then_leaf",
        {
            "note": "Old-leaf legacy append does not update grouping by itself; once leaf rev2 arrives A09 automatically re-evaluates the already stored new receipts and converges without replan. Full replan afterwards left changed=False/no notices but updated superseded receipt ids (changed flag is logical, not full state diff)."
        },
    )


def main() -> int:
    rec = Recorder()
    scenario_legacy_append(rec)
    scenario_leaf_then_snapshot(rec)
    scenario_duplicate(rec)
    scenario_stale(rec)
    scenario_watermark(rec)
    scenario_watermark_replan_churn(rec)
    scenario_legacy_then_leaf(rec)
    document = rec.document()
    document["findings"] = [
        {
            "id": "A15-B7-13-F01",
            "severity": "low",
            "status": "open_in_this_verification_not_fixed",
            "summary": "After a T4 revision that changed matched membership, A15_update.notes repeats 'requires_replay: prior matched receipt membership changed' on later no-op updates even when new_receipt_ids is empty and metadata state is unchanged.",
            "root_cause_hypothesis": "_emitted_matches updates/accumulates old and new matches but never clears superseded membership; every later _update compares against old members and appends requires_replay.",
            "observed_checks": [
                "B7-13-F01-DUPLICATE-NOTE-CLEAN",
                "B7-13-F01-DUPLICATE-EVENT-NOTE-CLEAN",
                "B7-13-F01-SAME-WATERMARK-NOTE-CLEAN",
                "B7-13-F01-STALE-REVISION-NOTE-CLEAN",
            ],
            "impact": "misleading replay signal on duplicated/stale/no-op messages; counts/snapshot/receipt IDs did not change. No source fix performed.",
            "owner": "A15",
        },
        {
            "id": "A15-B7-13-OBS-01",
            "severity": "risk-or-choice",
            "status": "observed_not_a_failed_count_assertion",
            "summary": "pairing_version and receipt ids are global to the full mature snapshot. Maturity of unrelated R2 at 4700 ms changes L1-R1 receipt id/version and A09 replan retires/recreates the same-member group; counts stay 3 completed / 2 units / one active group.",
            "implication": "Caller must use snapshot().finalized_receipts (full) and A09 replan; do not assume stable group id for a same-member pair across maturity stages. Replan as a snapshot transition, not by blindly appending versions.",
        },
        {
            "id": "A15-B7-13-OBS-02",
            "severity": "risk-or-choice",
            "status": "observed_not_a_failed_count_assertion",
            "summary": "snapshot().pairing is the all-event draft; snapshot().finalized_pairing/receipts cover only mature events. Before watermark finalized_pairing is None; at 2700/2720 draft and finalized versions differ.",
            "implication": "Never submit snapshot().pairing.receipts or snapshot().pairing.pairing_version as finalized. Gate on finalized_pairing is not None after watermark; after reset_stream wait for re-finalization before replan.",
        },
        {
            "id": "A15-B7-13-OBS-03",
            "severity": "risk-or-choice",
            "status": "observed_not_a_failed_count_assertion",
            "summary": "Legacy old-leaf append stores the new evidence entries but does not group them (member_revision_mismatch); after leaf rev2 arrives A09 automatically re-evaluates stored receipts and converges with counts2/group1. A subsequent full replan returns changed=False/no new notices while newly marking old receipt ids superseded.",
            "implication": "Use leaf sync followed by full snapshot replan; do not use changed=False as a byte-level state-equality claim and do not rely on default append ordering for atomic replacement.",
        },
    ]
    document["blocked"] = [
        {
            "id": "A15-B6-GAP-02",
            "status": "blocked",
            "scope": "A00/A04/A09/A15 context enrichment not production-wired",
            "evidence": "All A15 events here are synthetic enriched copies. A09 RepetitionEvent.to_dict() has no body_site/calibration_id/calibration_version/reference_id/clock_group_id; no production binding adapter is exercised.",
        }
    ]
    document["uncovered"] = [
        "real sensor/device/video/trajectory input",
        "A00 runtime registration and live T1-T4 scheduling",
        "A00/A04 binding+calibration+clock adapter for GAP-02",
        "T4 replan inside an external durable DB/filesystem (all A09/A15 ledgers are in-memory)",
        "independent acceptance by A18, D2, freeze, production takeover, A19; explicitly not run",
    ]
    document["summary"]["blocked"] = len(document["blocked"])
    document["summary"]["uncovered"] = len(document["uncovered"])
    out = HERE / "pairing_trace.json"
    out.write_text(
        json.dumps(document, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        json.dumps(
            {
                "file": str(out),
                "cases": document["summary"]["cases"],
                "steps": document["summary"]["steps"],
                "checks_total": document["summary"]["checks_total"],
                "checks_passed": document["summary"]["checks_passed"],
                "checks_failed": document["summary"]["checks_failed"],
                "failed_ids": [c["id"] for c in rec.checks if not c["passed"]],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0 if document["summary"]["checks_failed"] == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
