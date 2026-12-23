"""batch7_13 A09: probe same-ledger T4 revision/withdraw using real A15+A09 APIs.

Run from E with TMPDIR=E/experiments/A09/batch7_13/tmp and -B.
Synthetic records only; no production wiring claim (GAP-02 stays open).
"""

from __future__ import annotations

import copy
import datetime
import importlib.util
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
D = Path(__file__).resolve().parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from smartmuscle.coordination import CoordinationLedger  # noqa: E402
from smartmuscle.repetitions import MODULE_VERSION  # noqa: E402

_spec = importlib.util.spec_from_file_location(
    "a09_batch7_13_a15_repro", ROOT / "experiments/A15/reproduce_a09_integration.py"
)
a15 = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(a15)

SESSION = a15.SESSION
SET = a15.SET
CLOCK = a15.CLOCK

# Synthetic A09 candidate for the revised L1 leaf (same shape as the tests).
REV2_CANDIDATE = {
    "id": "L1",
    "side": "left",
    "kind": "activity",
    "start_ms": 3020.0,
    "end_ms": 4220.0,
    "event_time_ms": 4220.0,
    "available_at_ms": 4320.0,
    "source_path": "arm-ring",
    "source_ids": ["stream-left-arm"],
    "score": 1.0,
    "revision": 2,
}

# Same R2 candidate as the historical A18-batch6 `_probe_known_defects` probe.
R2_CANDIDATE = {
    "id": "R2",
    "side": "right",
    "kind": "activity",
    "start_ms": 3000.0,
    "end_ms": 4200.0,
    "event_time_ms": 4200.0,
    "available_at_ms": 4300.0,
    "source_path": "arm-ring",
    "source_ids": ["stream-right-arm"],
    "score": 1.0,
}

TRACE = []


def _group_summary(group):
    return {
        "id": group.id,
        "group_event_id": group.group_event_id,
        "revision": group.revision,
        "status": group.status,
        "member_ids": list(group.member_ids),
        "pairing_version": group.pairing_version,
        "evidence_ids": list(group.evidence_ids),
        "start_ms": group.start_ms,
        "end_ms": group.end_ms,
    }


def _notice_summary(notice):
    creates = [item.get("rep_id") for item in notice.creates if isinstance(item, dict)]
    return {
        "notice_id": notice.notice_id,
        "set_revision": notice.set_revision,
        "reason": notice.reason,
        "earliest_affected_ms": notice.earliest_affected_ms,
        "affected_ids": list(notice.affected_ids),
        "replaces": list(notice.replaces),
        "creates": creates,
        "revision_time_ms": notice.revision_time_ms,
    }


def _matches(pairing):
    if pairing is None:
        return None
    return [
        {
            "left_id": m.left_event.id,
            "left_revision": m.left_event.revision,
            "right_id": m.right_event.id,
            "right_revision": m.right_event.revision,
            "group_event_id": m.group_event_id,
            "pairing_version": m.pairing_version,
        }
        for m in pairing.matches
    ]


def record(case, step, ledger, state, operation, result=None, input_receipt_ids=()):
    """Append one real-state record.  No derived-guess fields are inserted."""
    view = ledger.active_reps()
    pairing = state.snapshot().pairing
    rejected = []
    accepted = None
    changed = None
    null_reasons = {}
    if result is None:
        null_reasons["accepted"] = (
            "A15 CoordinationLedger step; no A09 receipt operation returned accepted ids"
        )
        null_reasons["rejected_reasons"] = (
            "A15 CoordinationLedger step; no A09 receipt-result reasons"
        )
        null_reasons["changed"] = "A15 CoordinationLedger step; use a15.changed separately"
    else:
        accepted = list(result.accepted_evidence_ids)
        changed = bool(result.changed)
        notes_reasons = []
        for note in result.notes:
            text = str(note)
            marker = "stale_pairing_snapshot_rejected:"
            if text.startswith(marker):
                notes_reasons.append(text[len(marker):])
        rejected = notes_reasons + sorted(
            {
                str(item.get("reason"))
                for item in result.receipt_results
                if item.get("status") == "rejected" and item.get("reason")
            }
        )
        # Preserve order while deduplicating.
        rejected = list(dict.fromkeys(rejected))

    snap_receipts = list(state.snapshot().finalized_receipts)
    rec = {
        "case": case,
        "step": step,
        "operation": operation,
        "changed": changed,
        "leaf_ids_revisions": {event.id: event.revision for event in view.events},
        "leaf_details": [
            {
                "id": event.id,
                "revision": event.revision,
                "side": event.side,
                "start_ms": event.start_ms,
                "end_ms": event.end_ms,
                "status": event.status,
                "countable": event.countable,
                "source_ids": list(event.source_ids),
            }
            for event in view.events
        ],
        "matches": _matches(pairing),
        "pairing_version": pairing.pairing_version if pairing is not None else None,
        "receipt_ids": sorted(
            str(item.get("receipt_id")) for item in view.receipt_results if item.get("receipt_id")
        ),
        "a15_snapshot_receipt_ids": [str(item.get("id")) for item in snap_receipts],
        "input_receipt_ids": list(input_receipt_ids),
        "accepted": accepted,
        "rejected_reasons": rejected if result is not None else None,
        "active_groups": [_group_summary(group) for group in view.bilateral_groups],
        "retired_groups": [
            _group_summary(group) for group in view.superseded_bilateral_groups
        ],
        "retired_receipt_ids": list(view.superseded_pairing_receipt_ids),
        "counts": view.counts.to_dict(),
        "notices": [_notice_summary(n) for n in ledger.recompute_notices()],
    }
    rec["receipt_results"] = [dict(item) for item in view.receipt_results]
    rec["evidence"] = {
        "count": len(ledger._evidence),
        "ids": sorted(ledger._evidence),
        "content_digests": {
            evidence_id: stored.digest for evidence_id, stored in ledger._evidence.items()
        },
    }
    rec["active_alternating_relations"] = [
        {
            "group_event_id": r.group_event_id,
            "member_ids": list(r.member_ids),
            "mode": r.mode,
            "counts_as_single_event": r.counts_as_single_event,
        }
        for r in view.alternating_relations
    ]
    rec["source"] = (
        "real A09-B7-R5 RepetitionLedger + real A15-B6-R1 CoordinationLedger; "
        "synthetic in-memory common vector (no production wiring)"
    )
    if null_reasons:
        rec["null_reasons"] = null_reasons
    TRACE.append(rec)
    return rec


def fresh_pair(case, record_initial=True):
    """Build the common vector: A15 side events and A09 leaves before first receipts."""
    state = CoordinationLedger(
        session_id=SESSION,
        set_id=SET,
        limits={"t3_wait_ms": 500.0, "clock_group_id": CLOCK},
    )
    for message_id, item in (
        ("r1", a15.event("right", 1, 1000.0, prefix="rep-R")),
        ("r2", a15.event("right", 2, 3000.0, prefix="rep-R")),
        ("l1", a15.event("left", 1, 1020.0, prefix="rep-L")),
    ):
        state.ingest(item, message_id=message_id)
    first = state.advance_watermark(5000.0)

    ledger = a15.make_a09(1020.0, 1000.0)
    ledger.ingest_candidates(main=[copy.deepcopy(R2_CANDIDATE)])
    if record_initial:
        record(
            case,
            "initial_candidates_ready",
            ledger,
            state,
            "A09.ingest_candidates(make_a09 L1/R1 + R2); A15 events r1,r2,l1 + watermark 5000",
        )
    first_written = ledger.ingest_pairing_receipts(first.new_receipts)
    record(
        case,
        "initial_receipts_applied",
        ledger,
        state,
        "A09.ingest_pairing_receipts(first.new_receipts) [append]",
        first_written,
        input_receipt_ids=list(first.new_receipt_ids),
    )
    return state, first, ledger, first_written


def revise(state, ledger, case, step="a15_revision_ingested"):
    revised = state.ingest(
        a15.event("left", 1, 3020.0, revision=2, prefix="rep-L"),
        message_id="l1-rev2",
        seq=10,
    )
    record(
        case,
        step,
        ledger,
        state,
        "A15.CoordinationLedger.ingest(L1 rev2 [3020,4220), message_id=l1-rev2, seq=10)",
    )
    return revised


def _record_with_ledger(case, step, ledger, state, operation, result=None, input_receipt_ids=()):
    return record(case, step, ledger, state, operation, result, input_receipt_ids)


def apply_leaf(case, state, ledger, step="leaf_revision_applied"):
    result = ledger.ingest_candidates(main=[copy.deepcopy(REV2_CANDIDATE)])
    record(
        case,
        step,
        ledger,
        state,
        "A09.ingest_candidates(main=[L1 rev2 3020..4220])",
        result,
    )
    return result


def apply_snapshot(case, state, ledger, step, api, reverse=False):
    latest = list(state.snapshot().finalized_receipts)
    if reverse:
        latest = list(reversed(latest))
    if api == "replan":
        result = ledger.replan_pairing_receipts(latest)
        op = "A09.replan_pairing_receipts(snapshot().finalized_receipts)"
    else:
        result = ledger.ingest_pairing_receipts(latest, replace_existing=True)
        op = "A09.ingest_pairing_receipts(snapshot().finalized_receipts, replace_existing=True)"
    record(
        case,
        step,
        ledger,
        state,
        op + (" [reversed order]" if reverse else " [snapshot order]"),
        result,
        input_receipt_ids=[str(r.get("id")) for r in latest],
    )
    return result


def scenario_leaf_then_snapshot(case, api, reverse=False):
    state, first, ledger, first_written = fresh_pair(case)
    revised = revise(state, ledger, case)
    apply_leaf(case, state, ledger)
    apply_snapshot(case, state, ledger, "snapshot_replanned", api, reverse)
    # Same snapshot once more (replay/idempotence) after success.
    replay = apply_snapshot(case, state, ledger, "snapshot_replayed_same_api", api, reverse)
    return state, first, ledger, revised, replay


def scenario_duplicate():
    case = "duplicate"
    state, first, ledger, first_written = fresh_pair(case)
    revise(state, ledger, case)
    apply_leaf(case, state, ledger)
    apply_snapshot(case, state, ledger, "initial_replan_success", "replan", False)
    for step, api, rev in (
        ("replan_same_again", "replan", False),
        ("replan_reverse_again", "replan", True),
        ("replace_same_again", "replace", False),
        ("replace_reverse_again", "replace", True),
    ):
        apply_snapshot(case, state, ledger, step, api, rev)


def scenario_stale():
    case = "stale"
    state, first, ledger, first_written = fresh_pair(case)
    revise(state, ledger, case)
    apply_leaf(case, state, ledger)
    apply_snapshot(case, state, ledger, "successful_replan_first", "replan", False)
    old = list(first.new_receipts)
    for step, api, rev in (
        ("replan_old_snapshot", "replan", False),
        ("replan_old_snapshot_reverse", "replan", True),
        ("replace_old_snapshot", "replace", False),
        ("replace_old_snapshot_reverse", "replace", True),
    ):
        if api == "replan":
            result = ledger.replan_pairing_receipts(list(reversed(old)) if rev else old)
        else:
            result = ledger.ingest_pairing_receipts(
                list(reversed(old)) if rev else old, replace_existing=True
            )
        record(
            case,
            step,
            ledger,
            state,
            f"A09.{api} old first.new_receipts" + (" [reversed]" if rev else ""),
            result,
            input_receipt_ids=[str(r["id"]) for r in (list(reversed(old)) if rev else old)],
        )


def scenario_early(case, api):
    state, first, ledger, first_written = fresh_pair(case)
    revise(state, ledger, case)
    # Snapshot arrives before the revised leaf reached A09.
    apply_snapshot(case, state, ledger, "early_snapshot_before_leaf", api, False)
    apply_leaf(case, state, ledger, step="leaf_revision_after_early_snapshot")
    apply_snapshot(case, state, ledger, "retry_snapshot_after_leaf", api, True)


def scenario_early_append():
    case = "snapshot_early_append_retry"
    state, first, ledger, first_written = fresh_pair(case)
    revised = revise(state, ledger, case)
    early = ledger.ingest_pairing_receipts(revised.new_receipts)
    record(
        case,
        "early_append_new_receipts_before_leaf",
        ledger,
        state,
        "A09.ingest_pairing_receipts(revised.new_receipts) [append, stale leaf]",
        early,
        input_receipt_ids=list(revised.new_receipt_ids),
    )
    apply_leaf(case, state, ledger, step="leaf_revision_after_early_append")
    latest = list(state.snapshot().finalized_receipts)
    retry = ledger.replan_pairing_receipts(latest)
    record(
        case,
        "retry_replan_after_leaf",
        ledger,
        state,
        "A09.replan_pairing_receipts(snapshot().finalized_receipts) after append+leaf",
        retry,
        input_receipt_ids=[str(r["id"]) for r in latest],
    )


def scenario_withdraw_restore():
    case = "empty_withdraw_restore"
    state, first, ledger, first_written = fresh_pair(case)
    revise(state, ledger, case)
    apply_leaf(case, state, ledger)
    apply_snapshot(case, state, ledger, "initial_replan_success", "replan", False)
    latest = list(state.snapshot().finalized_receipts)

    withdraw = ledger.replan_pairing_receipts([])
    record(case, "replan_empty_withdraw", ledger, state, "A09.replan_pairing_receipts([])", withdraw, [])
    withdraw2 = ledger.replan_pairing_receipts([])
    record(case, "replan_empty_withdraw_repeat", ledger, state, "A09.replan_pairing_receipts([])", withdraw2, [])
    restore = ledger.replan_pairing_receipts(latest)
    record(
        case,
        "replan_restore_snapshot",
        ledger,
        state,
        "A09.replan_pairing_receipts(snapshot().finalized_receipts)",
        restore,
        input_receipt_ids=[str(r["id"]) for r in latest],
    )
    withdraw3 = ledger.ingest_pairing_receipts([], replace_existing=True)
    record(case, "replace_empty_withdraw", ledger, state, "A09.ingest_pairing_receipts([], replace_existing=True)", withdraw3, [])
    restore2 = ledger.ingest_pairing_receipts(latest, replace_existing=True)
    record(
        case,
        "replace_restore_snapshot",
        ledger,
        state,
        "A09.ingest_pairing_receipts(snapshot().finalized_receipts, replace_existing=True)",
        restore2,
        input_receipt_ids=[str(r["id"]) for r in latest],
    )


def scenario_mixed_invalid():
    case = "mixed_invalid_snapshot"
    state, first, ledger, first_written = fresh_pair(case)
    revise(state, ledger, case)
    apply_leaf(case, state, ledger)
    apply_snapshot(case, state, ledger, "successful_replan_first", "replan", False)
    latest = list(state.snapshot().finalized_receipts)
    old_paired = copy.deepcopy(first.new_receipts[0])
    mixed = latest + [old_paired]
    for step, api, rev in (
        ("mixed_old_paired_replan", "replan", False),
        ("mixed_old_paired_replan_reverse", "replan", True),
        ("mixed_old_paired_replace", "replace", False),
        ("mixed_old_paired_replace_reverse", "replace", True),
    ):
        input_snapshot = list(reversed(mixed)) if rev else mixed
        if api == "replan":
            result = ledger.replan_pairing_receipts(input_snapshot)
        else:
            result = ledger.ingest_pairing_receipts(input_snapshot, replace_existing=True)
        record(
            case,
            step,
            ledger,
            state,
            f"A09.{api} mixed latest + old first.new_receipts[0]"
            + (" [reversed]" if rev else ""),
            result,
            input_receipt_ids=[str(r["id"]) for r in input_snapshot],
        )


def scenario_legacy_append():
    case = "legacy_append"
    state, first, ledger, first_written = fresh_pair(case)
    revised = revise(state, ledger, case)
    second_written = ledger.ingest_pairing_receipts(revised.new_receipts)
    record(
        case,
        "legacy_append_new_receipts",
        ledger,
        state,
        "A09.ingest_pairing_receipts(revised.new_receipts) [append; A09 still has L1 rev1]",
        second_written,
        input_receipt_ids=list(revised.new_receipt_ids),
    )
    second_again = ledger.ingest_pairing_receipts(revised.new_receipts)
    record(
        case,
        "legacy_append_new_receipts_replay",
        ledger,
        state,
        "A09.ingest_pairing_receipts(revised.new_receipts) [append repeat]",
        second_again,
        input_receipt_ids=list(revised.new_receipt_ids),
    )
    apply_leaf(case, state, ledger, step="leaf_revision_applied_after_append")
    # Now that the leaf is revised, the appended new receipts can take effect.
    latest = list(state.snapshot().finalized_receipts)
    after_leaf = ledger.replan_pairing_receipts(latest)
    record(
        case,
        "replan_after_leaf_auto_swap",
        ledger,
        state,
        "A09.replan_pairing_receipts(snapshot().finalized_receipts)",
        after_leaf,
        input_receipt_ids=[str(r["id"]) for r in latest],
    )


def main():
    scenario_legacy_append()
    scenario_leaf_then_snapshot("leaf_then_snapshot", "replan", False)
    scenario_leaf_then_snapshot("leaf_then_snapshot_replan_reverse", "replan", True)
    scenario_leaf_then_snapshot("leaf_then_snapshot_replace", "replace", False)
    scenario_leaf_then_snapshot("leaf_then_snapshot_replace_reverse", "replace", True)
    scenario_duplicate()
    scenario_stale()
    scenario_early("snapshot_early_retry_replan", "replan")
    scenario_early("snapshot_early_retry_replace", "replace")
    scenario_early_append()
    scenario_withdraw_restore()
    scenario_mixed_invalid()

    payload = {
        "schema_version": "a09.batch7_13.pairing_trace.v1",
        "role": "A09",
        "batch": "batch7_13",
        "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "module_version": MODULE_VERSION,
        "scenarios": {},
        "source": {
            "kind": "synthetic_records_real_A15_A09_offline_code",
            "session_id": SESSION,
            "set_id": SET,
            "clock_group_id": CLOCK,
            "a15_event_builder": "experiments/A15/reproduce_a09_integration.py: event()/make_a09()",
            "a09_owner": "smartmuscle/repetitions/ledger.py RepetitionLedger (sole count owner)",
            "a15_input_context": {
                "body_site": "upper_arm",
                "calibration_version": "synthetic-v1",
                "reference_id": "ref-<side>-upper-arm",
                "clock_group_id": CLOCK,
                "note": "synthetic SideEvent enrichment only; NOT production wiring; A09 leaf does not carry these fields (GAP-02)",
            },
            "event_sources": [
                "A15 SideEvents r1/r2/l1 were created by experiments/A15/reproduce_a09_integration.py event(); source_ids empty on those synthetic SideEvents",
                "A09 leaves from a15.make_a09 and the R2 candidate: source_path=arm-ring, source_ids=stream-left-arm/stream-right-arm",
                "all records are synthetic in-memory vectors; no device/video/audio/real calibration data",
            ],
            "vector": "R1 [1000,2200], R2 [3000,4200], L1 rev1 [1020,2220]; A15 ingest r1,r2,l1; watermark 5000; L1 rev2 [3020,4220] message l1-rev2 seq10",
        },
        "traces": TRACE,
    }
    by_case = {}
    for rec in TRACE:
        by_case.setdefault(rec["case"], []).append(rec)
    payload["scenarios"] = by_case
    out = D / "pairing_trace.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out} records={len(TRACE)} cases={len(by_case)}")


if __name__ == "__main__":
    main()
