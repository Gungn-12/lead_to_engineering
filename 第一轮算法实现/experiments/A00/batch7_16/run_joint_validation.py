"""A00 repair16 real A15→A00→A09 trajectory recorder (synthetic in-memory)."""
from __future__ import annotations

import copy
from dataclasses import replace
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from tests.pipeline import test_pairing_order_16 as t  # noqa: E402
from smartmuscle.pipeline.pairing_order_16 import build_pairing_order, submit_pairing_snapshot  # noqa: E402


def brief_state(b):
    v = b.active_reps()
    return {
        "event_units": v.counts.event_units,
        "completed_roundtrip": v.counts.completed_roundtrip,
        "bilateral_groups": len(v.bilateral_groups),
        "groups": [list(g.member_ids) for g in v.bilateral_groups],
        "superseded_groups": [list(g.member_ids) for g in v.superseded_bilateral_groups],
        "revisions": {x.id: x.revision for x in v.side_leaves},
        "retired": sorted(v.superseded_pairing_receipt_ids),
        "notice_count": len(b.recompute_notices()),
    }


def brief_submission(res):
    r = res.ledger_result
    if r is None:
        return {"status": res.status, "reason": res.reason, "submitted": res.submitted}
    return {
        "status": res.status,
        "submitted": res.submitted,
        "changed": r.changed,
        "accepted_evidence_count": len(r.accepted_evidence_ids),
        "new_notice_count": len(r.new_notices),
        "notes": list(r.notes),
    }


def digest_state(st):
    return hashlib.sha256(json.dumps(st, sort_keys=True).encode()).hexdigest()[:16]


def sequence_row(snapshot, label):
    o = build_pairing_order(snapshot)
    return {
        "label": label,
        "generation": None if o is None else o["generation"],
        "snapshot_seq": None if o is None else o["snapshot_seq"],
        "watermark_ms": None if o is None else o["watermark_ms"],
        "pending_count": None if o is None else o["pending_count"],
        "finalized_set": None if o is None else o["finalized_set"],
        "snapshot_version": None if o is None else o["snapshot_version"],
    }


rows = []
# 1) late unseen 2700 subset after 5000: original pair.py delayed, two APIs.
for api in ("replan", "replace"):
    for reverse in (False, True):
        a, b = t.init()
        a.advance_watermark(2700)
        old = a.snapshot()
        old_o = build_pairing_order(old)
        a.advance_watermark(5000)
        fresh = a.snapshot()
        fresh_res = submit_pairing_snapshot(b, fresh, api=api)
        before = brief_state(b)
        old_list = replace(old, finalized_receipts=list(reversed(old.finalized_receipts)))
        late_res = submit_pairing_snapshot(b, old_list, api=api)
        after = brief_state(b)
        rows.append({
            "case": "delayed_unseen_after_5000",
            "api": api,
            "reverse": reverse,
            "old_order": old_o["snapshot_seq"],
            "fresh_order": build_pairing_order(fresh)["snapshot_seq"],
            "fresh_submission": brief_submission(fresh_res),
            "before_late": before,
            "late_submission": brief_submission(late_res),
            "after_late": after,
            "state_unchanged": before == after,
            "state_digest": digest_state(after),
        })

# 2) same-watermark revision: early rejected attempt then same-seq retry after leaf sync.
for api in ("replan", "replace"):
    a, b = t.init()
    a.advance_watermark(5000)
    first = a.snapshot()
    first_res = submit_pairing_snapshot(b, first, api=api)
    a.ingest(t.g.event("left", 1, 3020.0, revision=2, prefix="rep-L"), message_id="l1-rev2", seq=10)
    revised = a.snapshot()
    before_failed = brief_state(b)
    early = submit_pairing_snapshot(b, revised, api=api)
    after_failed = brief_state(b)
    b.ingest_candidates(main=[t.cand("left", 1, 3020.0, 2)])
    retry = submit_pairing_snapshot(b, revised, api=api)
    after_retry = brief_state(b)
    duplicate = submit_pairing_snapshot(b, revised, api=api)
    after_duplicate = brief_state(b)
    rows.append({
        "case": "same_watermark_revision_failed_retry",
        "api": api,
        "orders": [sequence_row(revised, "after_retry"), sequence_row(revised, "after_duplicate")],
        "first_seq": build_pairing_order(first)["snapshot_seq"],
        "revised_seq": build_pairing_order(revised)["snapshot_seq"],
        "same_watermark": first.watermark_ms == revised.watermark_ms,
        "first_submission": brief_submission(first_res),
        "early_submission": brief_submission(early),
        "state_unchanged_after_early": before_failed == after_failed,
        "retry_submission": brief_submission(retry),
        "duplicate_submission": brief_submission(duplicate),
        "after_retry": after_retry,
        "after_duplicate": after_duplicate,
        "duplicate_state_unchanged": after_retry == after_duplicate,
    })

# 3) reset_stream waiting, lower watermark in the new generation, old generation late.
for api in ("replan", "replace"):
    a, b = t.init()
    a.advance_watermark(5000)
    old = a.snapshot()
    old_res = submit_pairing_snapshot(b, old, api=api)
    a.reset_stream("synthetic-gap")
    waiting = a.snapshot()
    before_wait = brief_state(b)
    waiting_res = submit_pairing_snapshot(b, waiting, api=api)
    after_wait = brief_state(b)
    a.advance_watermark(2700)
    new = a.snapshot()
    new_res = submit_pairing_snapshot(b, new, api=api)
    after_new = brief_state(b)
    late_res = submit_pairing_snapshot(b, old, api=api)
    after_late = brief_state(b)
    rows.append({
        "case": "reset_stream_wait_then_low_watermark_old_generation",
        "api": api,
        "old": sequence_row(old, "old_before_reset"),
        "waiting_finalized": waiting.finalized_pairing is None,
        "old_submission": brief_submission(old_res),
        "waiting_submission": brief_submission(waiting_res),
        "state_unchanged_while_waiting": before_wait == after_wait,
        "new": sequence_row(new, "new_generation_lower_watermark"),
        "new_generation": new.generation,
        "new_generation_greater": new.generation > old.generation,
        "new_submission": brief_submission(new_res),
        "old_generation_late": brief_submission(late_res),
        "old_generation_state_unchanged": after_new == after_late,
    })

print(json.dumps({
    "schema_version": "a00.repair16.joint_validation.v1",
    "scope": "synthetic in-memory A15->A00->A09, real APIs; not device/persistent/full-suite",
    "rows": rows,
}, ensure_ascii=False, indent=2, sort_keys=True))
