"""CoachingLedger end-to-end stateful flow: prompts, idempotency, review log."""

from __future__ import annotations

from a16_helpers import (
    make_conditions,
    make_evidence,
    make_mdc,
    make_rep,
    make_review_rep,
)
from smartmuscle.coaching import CoachingLedger, build_context_key


def _rom():
    return make_evidence(
        "rom_assessment", "ev-rom", payload={"rom_class": "below_target"}
    )


def _comp():
    return make_evidence("pose_review", "ev-comp", payload={"compensation_level": "obvious"})


def _pre():
    return [
        make_review_rep("rep-5", forward=30.0, lean=8.0, rom=100.0),
        make_review_rep("rep-6", forward=32.0, lean=8.0, rom=100.0),
    ]


def _post():
    return [
        make_review_rep("rep-11", forward=25.0, lean=8.0, rom=100.0),
        make_review_rep("rep-12", forward=25.0, lean=8.0, rom=100.0),
    ]


def _review_window():
    conditions = make_conditions()
    return {
        "target_metric": "upper_arm_forward_deg",
        "unit": "deg",
        "phase": "concentric",
        "aggregation": "mean",
        "pre_reps": _pre(),
        "mdc": make_mdc(
            4.0, condition_key=build_context_key(conditions, tuple(conditions.keys()))
        ),
    }


def test_ledger_decision_duplicate_message_and_dedupe_are_idempotent():
    ledger = CoachingLedger("sess-1")
    rep = make_rep("rep-9", message_id="m-1")
    first = ledger.decide_feedback(rep, [_rom()])
    assert first.status == "issued"
    log_before = ledger.feedback_log()
    decision_before = ledger.decision_log()
    assert len(log_before) == 1 and len(decision_before) == 1
    fid = first.feedback["id"]

    duplicate = ledger.decide_feedback(rep, [_rom()])
    assert duplicate.duplicate is True
    assert duplicate.status == "duplicate"
    assert duplicate.feedback["id"] == fid
    assert ledger.feedback_log() == log_before
    assert ledger.decision_log() == decision_before

    same_rep_no_message_id = ledger.decide_feedback(make_rep("rep-9"), [_rom()])
    assert same_rep_no_message_id.duplicate is True
    assert same_rep_no_message_id.feedback["id"] == fid
    assert ledger.feedback_log() == log_before
    assert ledger.decision_log() == decision_before

    snapshot = ledger.snapshot()
    assert snapshot["n_feedback_entries"] == 1
    assert snapshot["n_decision_entries"] == 1


def test_ledger_logs_cooldown_suppression_but_not_as_a_prompt():
    ledger = CoachingLedger("sess-1")
    first = ledger.decide_feedback(make_rep("rep-5", ordinal=5, decision_time_ms=9000.0), [_rom()])
    assert first.status == "issued"
    second = ledger.decide_feedback(make_rep("rep-6", ordinal=6, decision_time_ms=9500.0), [_rom()])
    assert second.status == "suppressed_cooldown"
    assert ledger.snapshot()["n_feedback_entries"] == 1
    assert ledger.snapshot()["n_decision_entries"] == 2
    assert ledger.decision_log()[-1]["status"] == "suppressed_cooldown"
    assert ledger.decision_log()[-1]["cooldown"]["active"] is True
    assert ledger.decision_log()[-1]["candidates"][0]["suppression_reason"] == "cooldown_active"

    third = ledger.decide_feedback(make_rep("rep-30", ordinal=30, decision_time_ms=30000.0), [_rom()])
    assert third.status == "issued"
    assert ledger.snapshot()["n_feedback_entries"] == 2


def test_split_and_reupload_never_rewrite_existing_prompt_content_time_or_count():
    ledger = CoachingLedger("sess-1")
    rep = make_rep("rep-9", message_id="t2-rep-9", ordinal=9)
    first = ledger.decide_feedback(rep, [_rom(), _comp()])
    assert first.status == "issued"
    prompt_before = ledger.feedback_log()[0]
    assert prompt_before["feedback"]["message"] == "下一次动作恢复目标幅度，把动作做完整。"
    assert prompt_before["feedback"]["event_time_ms"] == 9000.0
    assert prompt_before["dedupe_key"].endswith("r1|a16.rom_restore.v1")

    # T3 split confirmation: two child/replacement observations enter the
    # reference, and a re-upload of the old message arrives.
    child_a = ledger.decide_feedback(
        make_rep("rep-9a", decision_time_ms=9100.0, ordinal=9, revision=1),
        [_rom()],
    )
    child_b = ledger.decide_feedback(
        make_rep("rep-9b", decision_time_ms=9200.0, ordinal=9, revision=1),
        [_rom()],
    )
    reupload = ledger.decide_feedback(rep, [_rom(), _comp()])
    assert reupload.duplicate is True
    assert reupload.feedback["id"] == first.feedback["id"]

    log_after = ledger.feedback_log()
    assert log_after[0] == prompt_before
    assert log_after[0]["feedback"]["event_time_ms"] == 9000.0
    assert log_after[0]["feedback"]["message"] == prompt_before["feedback"]["message"]
    # split children are suppressed by the same-session cooldown, not rewritten
    assert child_a.status == "suppressed_cooldown"
    assert child_b.status == "suppressed_cooldown"
    assert len(log_after) == 1
    assert len(ledger.feedback_log()[0]["candidates"]) == 5
    assert ledger.feedback_log()[0]["evaluated_at_ms"] == 9000.0


def test_ledger_review_log_is_append_once_audit_and_never_changes_prompt_log():
    ledger = CoachingLedger("sess-1")
    rep = make_rep(
        "rep-9",
        message_id="m-1",
        review_window=_review_window(),
    )
    decision = ledger.decide_feedback(rep, [_rom()])
    assert decision.status == "issued"
    assert decision.review_prompt is not None
    prompt_log_before = ledger.feedback_log()
    prompt_snapshot = decision.review_prompt

    result = ledger.review_response(decision.review_prompt, _post())
    assert result.status == "short_term_improvement_observed"
    assert result.feedback_id == decision.feedback["id"]
    assert ledger.snapshot()["n_review_entries"] == 1
    assert ledger.feedback_log() == prompt_log_before
    assert decision.review_prompt == prompt_snapshot

    again = ledger.review_response(decision.review_prompt, _post())
    assert again.review_id == result.review_id
    assert ledger.snapshot()["n_review_entries"] == 1
    assert ledger.review_log()[0]["status"] == "short_term_improvement_observed"
    assert ledger.feedback_log() == prompt_log_before


def test_session_switch_keeps_archive_but_does_not_reuse_other_session_cooldown():
    ledger = CoachingLedger("sess-1")
    first = ledger.decide_feedback(make_rep("rep-9", message_id="m-1"), [_rom()])
    assert first.status == "issued"
    ledger.start_session("sess-2")
    assert ledger.session_id == "sess-2"
    assert len(ledger.feedback_log()) == 1
    other = ledger.decide_feedback(
        make_rep("rep-9", message_id="m-1", session_id="sess-2"), [_rom()]
    )
    assert other.status == "issued"
    assert other.feedback["id"] != first.feedback["id"]
    assert len(ledger.feedback_log()) == 2
    assert ledger.feedback_log()[0]["feedback"]["id"] == first.feedback["id"]
    assert ledger.feedback_log()[0]["feedback"]["event_time_ms"] == 9000.0


def test_repeated_review_after_prompt_does_not_append_duplicate_log():
    ledger = CoachingLedger("sess-1")
    rep = make_rep("rep-9", review_window=_review_window())
    decision = ledger.decide_feedback(rep, [_rom()])
    assert decision.status == "issued"
    first = ledger.review_response(decision.review_prompt, _post())
    second = ledger.review_response(decision.review_prompt, _post())
    assert first.to_dict() == second.to_dict()
    assert ledger.snapshot()["n_review_entries"] == 1


def test_reset_stream_keeps_prompt_archive_and_same_session_cooldown():
    ledger = CoachingLedger("sess-1")
    first = ledger.decide_feedback(make_rep("rep-5", ordinal=5, decision_time_ms=9000.0), [_rom()])
    assert first.status == "issued"
    log_before = ledger.feedback_log()
    ledger.reset_stream("gap_confirmed")
    assert ledger.watermark_ms is None
    assert ledger.feedback_log() == log_before
    again = ledger.decide_feedback(
        make_rep("rep-6", ordinal=6, decision_time_ms=9500.0), [_rom()]
    )
    assert again.status == "suppressed_cooldown"
    assert ledger.feedback_log() == log_before
