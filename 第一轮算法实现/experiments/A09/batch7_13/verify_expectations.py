"""Batch7_13 A09: expected-vs-actual checks over pairing_trace.json.

All measured values come from pairing_trace.json built by real A15/A09 calls.
This script only asserts expected outcomes; it never calls or mutates the ledger.
"""

from __future__ import annotations

import datetime
import hashlib
import json
from pathlib import Path

D = Path(__file__).resolve().parent
TRACE = json.loads((D / "pairing_trace.json").read_text(encoding="utf-8"))
S = TRACE["scenarios"]
CHECKS = []


def rec(case, step):
    for item in S[case]:
        if item["step"] == step:
            return item
    raise KeyError((case, step))


def canonical(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def state_signature(item):
    """Full observable state of one record (excludes step labels/operation)."""

    fields = (
        "leaf_ids_revisions",
        "leaf_details",
        "matches",
        "pairing_version",
        "receipt_ids",
        "retired_receipt_ids",
        "active_groups",
        "retired_groups",
        "counts",
        "notices",
        "receipt_results",
        "evidence",
        "active_alternating_relations",
    )
    payload = {key: item[key] for key in fields}
    return hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()


def diff_at(expected, actual, path="$"):
    if type(expected) is not type(actual):
        return f"{path}: type {type(expected).__name__} != {type(actual).__name__}"
    if isinstance(expected, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in expected:
                return f"{path}.{key}: unexpected key"
            if key not in actual:
                return f"{path}.{key}: missing key"
            if expected[key] != actual[key]:
                return diff_at(expected[key], actual[key], f"{path}.{key}")
        return None
    if isinstance(expected, list):
        if len(expected) != len(actual):
            return f"{path}: len {len(expected)} != {len(actual)}"
        for i, (e, a) in enumerate(zip(expected, actual)):
            if e != a:
                return diff_at(e, a, f"{path}[{i}]")
        return None
    return None if expected == actual else f"{path}: {expected!r} != {actual!r}"


def check(check_id, expected, actual, note=""):
    passed = expected == actual
    CHECKS.append(
        {
            "id": check_id,
            "note": note,
            "expected": expected,
            "actual": actual,
            "passed": bool(passed),
            "first_diff": None if passed else diff_at(expected, actual),
        }
    )
    return passed


def group_sets(item, key):
    return [list(g["member_ids"]) for g in item[key]]


def summaries(item):
    return {
        "changed": item["changed"],
        "event_units": item["counts"]["event_units"],
        "completed_roundtrip": item["counts"]["completed_roundtrip"],
        "bilateral_groups": item["counts"]["bilateral_groups"],
        "active_groups": group_sets(item, "active_groups"),
        "retired_groups": [list(g["member_ids"]) for g in item["retired_groups"]],
        "notice_count": len(item["notices"]),
        "evidence_count": item["evidence"]["count"],
        "rejected_reasons": item["rejected_reasons"],
    }


# --- common vector initial state ------------------------------------------
base = "leaf_then_snapshot"
check(
    "initial_candidates_ready_units3",
    {
        "event_units": 3,
        "completed_roundtrip": 3,
        "bilateral_groups": 0,
        "active_groups": [],
        "leaf_revisions": {"rep-L1": 1, "rep-R1": 1, "rep-R2": 1},
        "notices": 2,
    },
    {
        "event_units": rec(base, "initial_candidates_ready")["counts"]["event_units"],
        "completed_roundtrip": rec(base, "initial_candidates_ready")["counts"]["completed_roundtrip"],
        "bilateral_groups": rec(base, "initial_candidates_ready")["counts"]["bilateral_groups"],
        "active_groups": group_sets(rec(base, "initial_candidates_ready"), "active_groups"),
        "leaf_revisions": rec(base, "initial_candidates_ready")["leaf_ids_revisions"],
        "notices": len(rec(base, "initial_candidates_ready")["notices"]),
    },
)

check(
    "initial_first_receipts_old_group",
    {
        "event_units": 2,
        "completed_roundtrip": 3,
        "bilateral_groups": 1,
        "active_groups": [["rep-L1", "rep-R1"]],
        "retired_groups": [],
        "notice_count": 3,
        "evidence_count": 2,
        "changed": True,
        "rejected_reasons": [],
    },
    summaries(rec(base, "initial_receipts_applied"))
    | {"evidence_count": rec(base, "initial_receipts_applied")["evidence"]["count"]},
)

check(
    "a15_revision_matches_L1v2_R2_while_a09_leaf_still_v1",
    {"left_id": "rep-L1", "left_revision": 2, "right_id": "rep-R2", "right_revision": 1},
    {
        k: rec(base, "a15_revision_ingested")["matches"][0][k]
        for k in ("left_id", "left_revision", "right_id", "right_revision")
    },
)
check(
    "a15_revision_does_not_change_a09_leaves",
    {"rep-L1": 1, "rep-R1": 1, "rep-R2": 1},
    rec(base, "a15_revision_ingested")["leaf_ids_revisions"],
)

# --- legacy append control -------------------------------------------------
legacy_after_revision = rec("legacy_append", "legacy_append_new_receipts")
check(
    "legacy_append_new_receipts_rejected_but_old_group_remains",
    {
        "changed": False,
        "event_units": 2,
        "active_groups": [["rep-L1", "rep-R1"]],
        "retired_groups": [],
        "rejected_reasons": ["member_revision_mismatch"],
        "accepted_count": 2,
        "evidence_count": 4,
        "notice_count": 3,
    },
    {
        "changed": legacy_after_revision["changed"],
        "event_units": legacy_after_revision["counts"]["event_units"],
        "active_groups": group_sets(legacy_after_revision, "active_groups"),
        "retired_groups": group_sets(legacy_after_revision, "retired_groups"),
        "rejected_reasons": legacy_after_revision["rejected_reasons"],
        "accepted_count": len(legacy_after_revision["accepted"]),
        "evidence_count": legacy_after_revision["evidence"]["count"],
        "notice_count": len(legacy_after_revision["notices"]),
    },
)
legacy_replay = rec("legacy_append", "legacy_append_new_receipts_replay")
check(
    "legacy_append_repeat_does_not_duplicate_evidence",
    {"changed": False, "accepted": [], "evidence_count": 4, "notice_count": 3},
    {
        "changed": legacy_replay["changed"],
        "accepted": legacy_replay["accepted"],
        "evidence_count": legacy_replay["evidence"]["count"],
        "notice_count": len(legacy_replay["notices"]),
    },
)
legacy_leaf = rec("legacy_append", "leaf_revision_applied_after_append")
check(
    "legacy_append_then_leaf_eventually_swaps_but_via_evidence_added_early",
    {"changed": True, "event_units": 2, "completed_roundtrip": 3,
     "bilateral_groups": 1, "active_groups": [["rep-L1", "rep-R2"]],
     "retired_groups": [["rep-L1", "rep-R1"]], "notice_count": 4,
     "evidence_count": 4, "rejected_reasons": ["member_revision_mismatch"]},
    summaries(legacy_leaf) | {"evidence_count": legacy_leaf["evidence"]["count"]},
)
legacy_retry = rec("legacy_append", "replan_after_leaf_auto_swap")
check(
    "legacy_append_after_leaf_replan_is_idempotent",
    {"changed": False, "event_units": 2, "active_groups": [["rep-L1", "rep-R2"]]},
    {"changed": legacy_retry["changed"], "event_units": legacy_retry["counts"]["event_units"],
     "active_groups": group_sets(legacy_retry, "active_groups")},
)

# --- leaf update then complete snapshot -----------------------------------
leaf_update = rec(base, "leaf_revision_applied")
check(
    "leaf_revision_invalidates_old_group_units_3_history_1",
    {
        "changed": True,
        "event_units": 3,
        "completed_roundtrip": 3,
        "bilateral_groups": 0,
        "active_groups": [],
        "retired_groups": [["rep-L1", "rep-R1"]],
        "retired_group_revision": 2,
        "retired_group_status": "superseded",
        "rejected_reasons": ["member_revision_mismatch"],
        "notice_count": 4,
        "evidence_count": 2,
    },
    {
        "changed": leaf_update["changed"],
        "event_units": leaf_update["counts"]["event_units"],
        "completed_roundtrip": leaf_update["counts"]["completed_roundtrip"],
        "bilateral_groups": leaf_update["counts"]["bilateral_groups"],
        "active_groups": group_sets(leaf_update, "active_groups"),
        "retired_groups": group_sets(leaf_update, "retired_groups"),
        "retired_group_revision": leaf_update["retired_groups"][0]["revision"],
        "retired_group_status": leaf_update["retired_groups"][0]["status"],
        "rejected_reasons": leaf_update["rejected_reasons"],
        "notice_count": len(leaf_update["notices"]),
        "evidence_count": leaf_update["evidence"]["count"],
    },
)
leaf_update_last_notice = leaf_update["notices"][-1]
check(
    "leaf_update_notice_earliest1000_affects_old_pair",
    {"reason": "ingest", "earliest_affected_ms": 1000.0,
     "affected_ids": ["rep-L1", "rep-R1"]},
    {"reason": leaf_update_last_notice["reason"],
     "earliest_affected_ms": leaf_update_last_notice["earliest_affected_ms"],
     "affected_ids": leaf_update_last_notice["affected_ids"]},
)

replanned = rec(base, "snapshot_replanned")
check(
    "replan_snapshot_creates_L1v2_R2_group_units_2",
    {
        "changed": True,
        "event_units": 2,
        "completed_roundtrip": 3,
        "bilateral_groups": 1,
        "active_groups": [["rep-L1", "rep-R2"]],
        "retired_groups": [["rep-L1", "rep-R1"]],
        "notice_count": 5,
        "evidence_count": 4,
        "retired_receipt_count": 2,
        "rejected_reasons": [],
    },
    summaries(replanned)
    | {"retired_receipt_count": len(replanned["retired_receipt_ids"])},
)
check(
    "replan_new_leaf_revisions_L1v2_R2v1",
    {"rep-L1": 2, "rep-R2": 1, "rep-R1": 1},
    replanned["leaf_ids_revisions"],
)
check(
    "replan_new_notice_reason_pairing_replan_earliest3000",
    {"reason": "pairing_replan", "earliest_affected_ms": 3000.0,
     "affected_ids": ["rep-L1", "rep-R2"]},
    {"reason": replanned["notices"][-1]["reason"],
     "earliest_affected_ms": replanned["notices"][-1]["earliest_affected_ms"],
     "affected_ids": replanned["notices"][-1]["affected_ids"]},
)
check(
    "replan_R1_released_from_old_group_but_right_completed_2",
    {"r1_in_any_active_group": False,
     "right_completed_roundtrip": 2,
     "left_completed_roundtrip": 1},
    {
        "r1_in_any_active_group": any("rep-R1" in g["member_ids"] for g in replanned["active_groups"]),
        "right_completed_roundtrip": replanned["counts"]["by_side"]["right"]["completed_roundtrip"],
        "left_completed_roundtrip": replanned["counts"]["by_side"]["left"]["completed_roundtrip"],
    },
)
check(
    "replan_active_receipts_are_new_and_old_are_retired",
    {
        "active": sorted(replanned["a15_snapshot_receipt_ids"]),
        "retired": sorted(rec(base, "initial_receipts_applied")["receipt_ids"]),
    },
    {"active": replanned["receipt_ids"], "retired": replanned["retired_receipt_ids"]},
)
replay = rec(base, "snapshot_replayed_same_api")
check(
    "replan_same_snapshot_replay_changed_false_no_notice",
    {"changed": False, "notice_count": 5, "same_state_as_before": True},
    {
        "changed": replay["changed"],
        "notice_count": len(replay["notices"]),
        "same_state_as_before": state_signature(replay) == state_signature(replanned),
    },
)

# --- API/order matrix: normal/reversed, replan/replace --------------------
variant_cases = [
    "leaf_then_snapshot_replan_reverse",
    "leaf_then_snapshot_replace",
    "leaf_then_snapshot_replace_reverse",
]
for case in variant_cases:
    item = rec(case, "snapshot_replanned")
    check(
        "api_order_same_final_state:" + case,
        {"same_state": True, "same_api_replay_changed": False},
        {
            "same_state": state_signature(item) == state_signature(replanned),
            "same_api_replay_changed": rec(case, "snapshot_replayed_same_api")["changed"],
        },
    )

# --- duplicate (both APIs, both orders) -----------------------------------
dupe = rec("duplicate", "initial_replan_success")
for step in ("replan_same_again", "replan_reverse_again", "replace_same_again", "replace_reverse_again"):
    item = rec("duplicate", step)
    check(
        "duplicate_idempotent:" + step,
        {"changed": False, "same_state": True},
        {"changed": item["changed"], "same_state": state_signature(item) == state_signature(dupe)},
    )

# --- stale old snapshot ------------------------------------------------
for step in ("replan_old_snapshot", "replan_old_snapshot_reverse", "replace_old_snapshot", "replace_old_snapshot_reverse"):
    item = rec("stale", step)
    check(
        "stale_snapshot_rejected_atomic:" + step,
        {"changed": False, "rejected_reasons": ["stale_pairing_snapshot_version"], "same_state": True},
        {"changed": item["changed"], "rejected_reasons": item["rejected_reasons"],
         "same_state": state_signature(item) == state_signature(rec("stale", "successful_replan_first"))},
    )

# --- snapshot arrives early, then leaf, then retry -----------------------
for case in ("snapshot_early_retry_replan", "snapshot_early_retry_replace"):
    early = rec(case, "early_snapshot_before_leaf")
    check(
        "early_snapshot_before_leaf_rejected_no_mutation:" + case,
        {"changed": False, "event_units": 2, "active_groups": [["rep-L1", "rep-R1"]],
         "rejected_reasons": ["stale_pairing_snapshot_member_revision_mismatch"],
         "same_state_as_before": True},
        {"changed": early["changed"], "event_units": early["counts"]["event_units"],
         "active_groups": group_sets(early, "active_groups"), "rejected_reasons": early["rejected_reasons"],
         "same_state_as_before": state_signature(early) == state_signature(rec(case, "a15_revision_ingested"))},
    )
    after_leaf = rec(case, "leaf_revision_after_early_snapshot")
    retry = rec(case, "retry_snapshot_after_leaf")
    check(
        "early_snapshot_then_leaf_then_retry:" + case,
        {"after_leaf_units": 3, "retry_changed": True, "retry_units": 2,
         "retry_group": [["rep-L1", "rep-R2"]]},
        {"after_leaf_units": after_leaf["counts"]["event_units"], "retry_changed": retry["changed"],
         "retry_units": retry["counts"]["event_units"], "retry_group": group_sets(retry, "active_groups")},
    )

# --- next leaf after early append (control) -----------------------------
early_append = rec("snapshot_early_append_retry", "early_append_new_receipts_before_leaf")
check(
    "early_append_accepts_evidence_but_rejects_new_pair",
    {"changed": False, "accepted_count": 2, "evidence_count": 4,
     "event_units": 2, "rejected_reasons": ["member_revision_mismatch"]},
    {"changed": early_append["changed"], "accepted_count": len(early_append["accepted"]),
     "evidence_count": early_append["evidence"]["count"], "event_units": early_append["counts"]["event_units"],
     "rejected_reasons": early_append["rejected_reasons"]},
)
late_leaf = rec("snapshot_early_append_retry", "leaf_revision_after_early_append")
retry = rec("snapshot_early_append_retry", "retry_replan_after_leaf")
check(
    "early_append_leaf_swaps_automatically_retry_idempotent",
    {"leaf_changed": True, "leaf_units": 2, "leaf_group": [["rep-L1", "rep-R2"]],
     "leaf_notice_count": 4, "retry_changed": False, "retry_notice_count": 4},
    {"leaf_changed": late_leaf["changed"], "leaf_units": late_leaf["counts"]["event_units"],
     "leaf_group": group_sets(late_leaf, "active_groups"),
     "leaf_notice_count": len(late_leaf["notices"]), "retry_changed": retry["changed"],
     "retry_notice_count": len(retry["notices"])},
)

# --- empty snapshot withdraw/restore both APIs --------------------------
w = rec("empty_withdraw_restore", "replan_empty_withdraw")
check(
    "empty_snapshot_withdraw_units3_no_active_groups",
    {"changed": True, "event_units": 3, "completed_roundtrip": 3, "active_groups": [],
     "notice_count": 6, "latest_reason": "pairing_replan", "latest_earliest": 3000.0,
     "retired_groups_count": 2},
    {"changed": w["changed"], "event_units": w["counts"]["event_units"],
     "completed_roundtrip": w["counts"]["completed_roundtrip"], "active_groups": group_sets(w, "active_groups"),
     "notice_count": len(w["notices"]), "latest_reason": w["notices"][-1]["reason"],
     "latest_earliest": w["notices"][-1]["earliest_affected_ms"],
     "retired_groups_count": len(w["retired_groups"])},
)
check(
    "empty_snapshot_withdraw_repeat_changed_false",
    {"changed": False, "event_units": 3, "notice_count": 6},
    {"changed": rec("empty_withdraw_restore", "replan_empty_withdraw_repeat")["changed"],
     "event_units": rec("empty_withdraw_restore", "replan_empty_withdraw_repeat")["counts"]["event_units"],
     "notice_count": len(rec("empty_withdraw_restore", "replan_empty_withdraw_repeat")["notices"])},
)
restored = rec("empty_withdraw_restore", "replan_restore_snapshot")
check(
    "restore_current_snapshot_units2_group_back",
    {"changed": True, "event_units": 2, "active_groups": [["rep-L1", "rep-R2"]], "notice_count": 7},
    {"changed": restored["changed"], "event_units": restored["counts"]["event_units"],
     "active_groups": group_sets(restored, "active_groups"), "notice_count": len(restored["notices"])},
)
check(
    "replace_api_withdraw_restore_units3_then_units2",
    {"withdraw_changed": True, "withdraw_units": 3, "restore_changed": True,
     "restore_units": 2, "restore_group": [["rep-L1", "rep-R2"]]},
    {"withdraw_changed": rec("empty_withdraw_restore", "replace_empty_withdraw")["changed"],
     "withdraw_units": rec("empty_withdraw_restore", "replace_empty_withdraw")["counts"]["event_units"],
     "restore_changed": rec("empty_withdraw_restore", "replace_restore_snapshot")["changed"],
     "restore_units": rec("empty_withdraw_restore", "replace_restore_snapshot")["counts"]["event_units"],
     "restore_group": group_sets(rec("empty_withdraw_restore", "replace_restore_snapshot"), "active_groups")},
)

# --- mixed old+new invalid snapshot atomic rejection --------------------
success_before_mixed = rec("mixed_invalid_snapshot", "successful_replan_first")
for step in ("mixed_old_paired_replan", "mixed_old_paired_replan_reverse",
             "mixed_old_paired_replace", "mixed_old_paired_replace_reverse"):
    item = rec("mixed_invalid_snapshot", step)
    check(
        "mixed_invalid_old_new_snapshot_atomic:" + step,
        {"changed": False, "same_state": True, "unit": 2, "has_stale_reason": True},
        {"changed": item["changed"],
         "same_state": state_signature(item) == state_signature(success_before_mixed),
         "unit": item["counts"]["event_units"],
         "has_stale_reason": any("stale_pairing_snapshot" in r for r in item["rejected_reasons"])},
    )

# --- invariants everywhere ------------------------------------------------
check(
    "invariant_completed_roundtrip_3_and_by_side_1_2_all_steps",
    {"completed_roundtrip": 3, "left": 1, "right": 2},
    {"completed_roundtrip": sorted({r["counts"]["completed_roundtrip"] for r in TRACE["traces"]}),
     "left": sorted({r["counts"]["by_side"]["left"]["completed_roundtrip"] for r in TRACE["traces"]}),
     "right": sorted({r["counts"]["by_side"]["right"]["completed_roundtrip"] for r in TRACE["traces"]})},
)
# Note: above check expects actual to collapse to lists; rewrite expected to match lists.
# We intentionally use normalized actual below instead of the singular expected values above.
CHECKS.pop()
check(
    "invariant_completed_roundtrip_3_and_by_side_1_2_all_steps",
    {"completed_roundtrip": [3], "left": [1], "right": [2]},
    {"completed_roundtrip": sorted({r["counts"]["completed_roundtrip"] for r in TRACE["traces"]}),
     "left": sorted({r["counts"]["by_side"]["left"]["completed_roundtrip"] for r in TRACE["traces"]}),
     "right": sorted({r["counts"]["by_side"]["right"]["completed_roundtrip"] for r in TRACE["traces"]})},
)
check(
    "no_record_has_unhandled_alternating_or_missing_match",
    {"case_count": 12, "unexpected_alt_nonzero": 0},
    {"case_count": len(S),
     "unexpected_alt_nonzero": sum(1 for r in TRACE["traces"]
                                    if r["counts"]["alternating_relations"] != 0)},
)

payload = {
    "schema_version": "a09.batch7_13.expectation_checks.v1",
    "role": "A09",
    "batch": "batch7_13",
    "generated_at": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "summary": {
        "total": len(CHECKS),
        "passed": sum(1 for c in CHECKS if c["passed"]),
        "failed": sum(1 for c in CHECKS if not c["passed"]),
    },
    "first_failure": next((c for c in CHECKS if not c["passed"]), None),
    "checks": CHECKS,
}
out = D / "expectation_checks.json"
out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(f"wrote {out} total={payload['summary']['total']} passed={payload['summary']['passed']}")
for c in CHECKS:
    if not c["passed"]:
        print("FAIL", c["id"], c["first_diff"])
