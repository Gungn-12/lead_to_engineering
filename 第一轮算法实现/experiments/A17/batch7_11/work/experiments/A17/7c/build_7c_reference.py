#!/usr/bin/env python3
"""A17 7C · build the fixed A16 prompt-suppression / history reference.

Uses the real local A16 `decide_feedback` and `CoachingLedger` only (read-only);
all inputs are synthetic fixed vectors (no patient data).  Writes only under
experiments/A17/7c/.
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
OUT = E / "experiments/A17/7c"
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.coaching import decide_feedback  # noqa: E402
from smartmuscle.coaching import CoachingLedger  # noqa: E402

REP1 = {
    "rep_id": "rep-1", "revision": 1, "session_id": "s17", "set_id": "set-1",
    "ordinal": 1, "decision_time_ms": 100000,
}
E_ROM1 = {
    "evidence_id": "ev-rom-1", "kind": "rom_assessment", "status": "available",
    "quality": 0.9, "available_at_ms": 99000, "rep_id": "rep-1",
    "payload": {"rom_class": "below_target"},
}
E_TEMPO1 = {
    "evidence_id": "ev-tempo-1", "kind": "tempo_assessment", "status": "available",
    "quality": 0.8, "available_at_ms": 99500, "rep_id": "rep-1",
    "payload": {"lowering_fast": True},
}
REP2 = {**REP1, "rep_id": "rep-2", "ordinal": 2, "decision_time_ms": 105000}
E_ROM2 = {**E_ROM1, "evidence_id": "ev-rom-2", "rep_id": "rep-2", "available_at_ms": 104000}
E_TEMPO2 = {**E_TEMPO1, "evidence_id": "ev-tempo-2", "rep_id": "rep-2", "available_at_ms": 104500}
REP3 = {**REP1, "rep_id": "rep-3", "ordinal": 3, "decision_time_ms": 200000}
E_ROM3 = {**E_ROM1, "evidence_id": "ev-rom-3", "rep_id": "rep-3", "available_at_ms": 199000}


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    cases = []
    d1 = decide_feedback(REP1, [E_ROM1, E_TEMPO1], [])
    cases.append({"id": "priority_select_rom", "rep": REP1, "evidence": [E_ROM1, E_TEMPO1], "history": [], "expected": d1.to_dict()})

    d1_dup = decide_feedback(REP1, [E_ROM1, E_TEMPO1], [d1.to_dict()])
    cases.append({"id": "duplicate_dedupe_key", "rep": REP1, "evidence": [E_ROM1, E_TEMPO1], "history": [d1.to_dict()], "expected": d1_dup.to_dict()})

    d_cooldown_only = decide_feedback(REP2, [E_ROM2], [d1.to_dict()])
    cases.append({"id": "suppressed_cooldown_only_rom", "rep": REP2, "evidence": [E_ROM2], "history": [d1.to_dict()], "expected": d_cooldown_only.to_dict()})

    d_cooldown_fallback = decide_feedback(REP2, [E_ROM2, E_TEMPO2], [d1.to_dict()])
    cases.append({"id": "cooldown_fallback_to_lowering_fast", "rep": REP2, "evidence": [E_ROM2, E_TEMPO2], "history": [d1.to_dict()], "expected": d_cooldown_fallback.to_dict()})

    d_after = decide_feedback(REP3, [E_ROM3], [d1.to_dict()])
    cases.append({"id": "after_cooldown_issued_rom", "rep": REP3, "evidence": [E_ROM3], "history": [d1.to_dict()], "expected": d_after.to_dict()})

    rep_frozen = {**REP1, "suspected_merge": True}
    cases.append({"id": "frozen_suspected_merge", "rep": rep_frozen, "evidence": [E_ROM1, E_TEMPO1], "history": [], "expected": decide_feedback(rep_frozen, [E_ROM1, E_TEMPO1], []).to_dict()})

    rep_pending = {**REP1, "confirmed": False}
    cases.append({"id": "pending_confirmation", "rep": rep_pending, "evidence": [E_ROM1], "history": [], "expected": decide_feedback(rep_pending, [E_ROM1], []).to_dict()})

    rep_invalid = {**REP1, "valid": False}
    cases.append({"id": "invalid_rep", "rep": rep_invalid, "evidence": [E_ROM1], "history": [], "expected": decide_feedback(rep_invalid, [E_ROM1], []).to_dict()})

    cases.append({"id": "tempo_only_lowering_fast", "rep": REP1, "evidence": [E_TEMPO1], "history": [], "expected": decide_feedback(REP1, [E_TEMPO1], []).to_dict()})
    cases.append({"id": "no_evidence_missing_amplitude", "rep": REP1, "evidence": [], "history": [], "expected": decide_feedback(REP1, [], []).to_dict()})

    rep_msg = {**REP1, "message_id": "msg-1"}
    d_msg = decide_feedback(rep_msg, [E_ROM1], [])
    cases.append({"id": "message_id_first", "rep": rep_msg, "evidence": [E_ROM1], "history": [], "expected": d_msg.to_dict()})
    rep_msg_dup = {**REP1, "rep_id": "rep-other", "message_id": "msg-1"}
    cases.append({"id": "duplicate_message_id", "rep": rep_msg_dup, "evidence": [], "history": [d_msg.to_dict()], "expected": decide_feedback(rep_msg_dup, [], [d_msg.to_dict()]).to_dict()})

    low_q = {**E_ROM1, "evidence_id": "ev-rom-lowq", "quality": 0.5}
    cases.append({"id": "quality_below_threshold", "rep": REP1, "evidence": [low_q], "history": [], "expected": decide_feedback(REP1, [low_q], []).to_dict()})

    # duplicate evidence forwarding copy (origin dedupe) : same content via origin key
    copy_rom = {**E_ROM1, "evidence_id": "ev-rom-1-copy", "dedupe_key": "origin-1"}
    orig_rom = {**E_ROM1, "dedupe_key": "origin-1"}
    cases.append({"id": "evidence_forward_copy_dedupe", "rep": REP1, "evidence": [orig_rom, copy_rom], "history": [], "expected": decide_feedback(REP1, [orig_rom, copy_rom], []).to_dict()})

    # ---- stateful CoachingLedger flow (history read / no duplicate prompts) ----
    ledger = CoachingLedger(session_id="s17")
    flow = []
    for cid, rep, ev in [
        ("flow_1_issue", REP1, [E_ROM1, E_TEMPO1]),
        ("flow_2_duplicate", REP1, [E_ROM1, E_TEMPO1]),
        ("flow_3_suppressed", REP2, [E_ROM2]),
        ("flow_4_fallback", REP2, [E_ROM2, E_TEMPO2]),
        ("flow_5_after", REP3, [E_ROM3]),
    ]:
        d = ledger.decide_feedback(rep, ev)
        flow.append({
            "id": cid, "status": d.status, "reason": d.reason, "selected": d.selected,
            "duplicate": bool(d.duplicate), "feedback_id": d.feedback["id"] if d.feedback else None,
            "decision_log_len": len(ledger.decision_log()),
            "feedback_log_len": len(ledger.feedback_log()),
        })
    before_switch = {
        "decision_log_len": len(ledger.decision_log()),
        "feedback_log_len": len(ledger.feedback_log()),
        "feedback_ids": [(f.get("feedback") or {}).get("id") for f in ledger.feedback_log()],
    }
    ledger.start_session("s18")
    after_switch = {
        "decision_log_len": len(ledger.decision_log()),
        "feedback_log_len": len(ledger.feedback_log()),
        "feedback_ids": [(f.get("feedback") or {}).get("id") for f in ledger.feedback_log()],
    }
    # deep-copy read check: mutate a returned copy; ledger log must stay unchanged
    copy_log = ledger.feedback_log()
    if copy_log:
        copy_log[0]["feedback"]["message"] = "MUTATED"
    after_mutate_message = (ledger.feedback_log()[0].get("feedback") or {}).get("message") if ledger.feedback_log() else None

    ref = {
        "schema_version": "a17.7c.python_reference.v1",
        "owner": "A17",
        "delivery_version": "A17-B7C-R1",
        "config_version": "A16-CFG-B6-R2",
        "thresholds": {
            "feedback_min_evidence_quality": 0.6,
            "feedback_cooldown_ms": 8000.0,
            "feedback_cooldown_min_rep_gap": 1,
            "compensation_trunk_lean_deg": 15.0,
            "compensation_arm_forward_deg": 25.0,
            "fast_lowering_ratio_max": 0.8,
        },
        "cases": cases,
        "ledger_flow": flow,
        "ledger_before_switch": before_switch,
        "ledger_after_switch": after_switch,
        "ledger_readonly_message_after_mutate": after_mutate_message,
        "instruction": "all inputs synthetic; expected from smartmuscle.coaching.decide_feedback / CoachingLedger",
    }
    (OUT / "python_reference_7c.v1.json").write_text(json.dumps(ref, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({
        "cases": len(cases),
        "statuses": {c["id"]: c["expected"]["status"] for c in cases},
        "flow": flow,
        "before_switch": before_switch,
        "after_switch": after_switch,
    }, ensure_ascii=False, indent=1)[:3000])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
