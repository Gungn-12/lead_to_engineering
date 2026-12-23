"""A16 acceptance cases from the task book (round 1, batch 6).

Each test carries an explicit fixed synthetic input, an expected result and a
discrete / numeric assertion.  The sample numbers (6°, 4°, etc.) are inputs
of these tests only, never hard-coded in production logic.
"""

from __future__ import annotations

import pytest

from a16_helpers import (
    make_conditions,
    make_evidence,
    make_mdc,
    make_rep,
    make_review_prompt,
    make_review_rep,
)
from smartmuscle.coaching import (
    CoachingLedger,
    build_context_key,
    decide_feedback,
    review_response,
)


def _evidence_all():
    return [
        make_evidence("rom_assessment", "ev-amp", payload={"rom_class": "below_target"}),
        make_evidence("pose_review", "ev-comp", payload={"compensation_level": "obvious"}),
        make_evidence("tempo_assessment", "ev-tempo", payload={"tempo_ratio": 0.55}),
        make_evidence(
            "emg_local_clue",
            "ev-emg",
            payload={"quality_gate_passed": True, "conditions_match": True, "clue": True},
        ),
    ]


def test_acceptance_1_simultaneous_short_rom_forward_swing_and_fast_lowering_only_prompts_amplitude():
    ledger = CoachingLedger("sess-1")
    decision = ledger.decide_feedback(make_rep("rep-9", ordinal=9), _evidence_all())
    assert decision.status == "issued"
    assert decision.selected == "rom_short"
    assert decision.feedback["message"] == "下一次动作恢复目标幅度，把动作做完整。"
    assert decision.feedback["priority"] == 10
    assert decision.feedback["basis_evidence_ids"] == ["ev-amp"]
    assert len(ledger.feedback_log()) == 1  # at most one prompt
    rows = {row["code"]: row for row in decision.candidates}
    assert rows["compensation_obvious"]["eligible"] is True
    assert rows["lowering_fast"]["eligible"] is True
    assert rows["compensation_obvious"]["suppression_reason"] == "lower_priority_than_selected"
    assert rows["lowering_fast"]["suppression_reason"] == "lower_priority_than_selected"


def test_acceptance_1_without_amplitude_evidence_short_rom_is_not_judged():
    missing_amplitude = [item for item in _evidence_all() if item["kind"] != "rom_assessment"]
    decision = decide_feedback(make_rep("rep-9"), missing_amplitude, [])
    assert decision.selected == "compensation_obvious"
    assert decision.feedback["message"] != "下一次动作恢复目标幅度，把动作做完整。"
    rows = {row["code"]: row for row in decision.candidates}
    assert rows["rom_short"]["eligible"] is False
    assert rows["rom_short"]["suppression_reason"] == "amplitude_evidence_missing"

    # Unknown (occluded / pending) amplitude is missing evidence, not short ROM.
    unknown = make_evidence("rom_assessment", "ev-amp", payload={"rom_class": "unknown"})
    only_unknown = [unknown] + missing_amplitude[1:]
    decision2 = decide_feedback(make_rep("rep-9"), only_unknown, [])
    rows2 = {row["code"]: row for row in decision2.candidates}
    assert rows2["rom_short"]["eligible"] is False
    assert rows2["rom_short"]["suppression_reason"] == "amplitude_evidence_missing"
    assert decision2.selected != "rom_short"


def _pre():
    return [
        make_review_rep("rep-5", forward=30.0, lean=8.0, rom=100.0),
        make_review_rep("rep-6", forward=32.0, lean=8.0, rom=100.0),
    ]


def _prompt(mdc_value=4.0):
    conditions = make_conditions()
    condition_key = build_context_key(conditions, tuple(conditions.keys()))
    prompt = make_review_prompt(_pre(), mdc=None)
    prompt["mdc"] = make_mdc(mdc_value, condition_key=condition_key)
    return prompt


def _post(forward=25.0, lean=8.0, rom=100.0):
    return [
        make_review_rep("rep-11", forward=forward, lean=lean, rom=rom),
        make_review_rep("rep-12", forward=forward, lean=lean, rom=rom),
    ]


def test_acceptance_2_forward_swing_down_6_deg_mdc_4_no_new_lean_rom_intact_improves():
    result = review_response(_prompt(), _post(forward=25.0, lean=8.0, rom=100.0))
    assert result.status == "short_term_improvement_observed"
    assert result.improved is True
    assert result.changes["target_deviation_delta"] == pytest.approx(6.0, abs=1e-6)
    assert result.changes["trunk_lean_back_delta_deg"] == pytest.approx(0.0, abs=1e-6)
    assert result.changes["elbow_rom_delta_deg"] == pytest.approx(0.0, abs=1e-6)
    assert result.mdc["value"] == pytest.approx(4.0)
    assert result.reasons == ()


def test_acceptance_2_obvious_lean_back_increase_or_rom_shrink_does_not_pass():
    lean = review_response(_prompt(), _post(forward=25.0, lean=20.0, rom=100.0))
    assert lean.status == "not_confirmed"
    assert lean.improved is False
    assert "lean_back_increased" in lean.reasons

    shrink = review_response(_prompt(), _post(forward=25.0, lean=8.0, rom=70.0))
    assert shrink.status == "not_confirmed"
    assert shrink.improved is False
    assert "rom_shrunk" in shrink.reasons


def test_acceptance_2_difference_equal_to_mdc_does_not_pass():
    post = [
        make_review_rep("rep-11", forward=27.0, lean=8.0, rom=100.0),
        make_review_rep("rep-12", forward=27.0, lean=8.0, rom=100.0),
    ]
    result = review_response(_prompt(4.0), post)
    assert result.changes["target_deviation_delta"] == pytest.approx(4.0, abs=1e-6)
    assert result.status == "not_confirmed"
    assert result.improved is False
    assert "delta_not_above_mdc" in result.reasons


def test_acceptance_3_only_one_valid_post_prompt_rep_is_pending():
    result = review_response(_prompt(), [make_review_rep("rep-11", forward=25.0)])
    assert result.status == "pending"
    assert result.improved is None
    assert "insufficient_followup_valid_reps" in result.reasons
    assert result.causal_claim is False


def test_acceptance_3_hip_occlusion_cannot_claim_compensation_was_excluded():
    post = [
        make_review_rep("rep-11", forward=25.0, visibility={"hip": False}),
        make_review_rep("rep-12", forward=25.0, visibility={"hip": False}),
    ]
    result = review_response(_prompt(), post)
    assert result.status == "pending"
    assert result.improved is None
    assert "compensation_evidence_unavailable" in result.reasons
    assert any("hip_landmark_occluded" in reason for reason in result.reasons)


def test_acceptance_3_split_and_reupload_leave_historical_prompt_content_time_count_unchanged():
    ledger = CoachingLedger("sess-1")
    rep = make_rep("rep-9", message_id="t2-rep-9", ordinal=9)
    first = ledger.decide_feedback(rep, _evidence_all())
    assert first.status == "issued"
    old = ledger.feedback_log()[0]
    old_content = old["feedback"]["message"]
    old_time = old["feedback"]["event_time_ms"]
    old_feedback_id = old["feedback"]["id"]
    old_count = len(ledger.feedback_log())

    # T3 split: two children appear; a split child and the old message replay
    # are processed again.  None of these may rewrite the old prompt.
    child_a = ledger.decide_feedback(
        make_rep("rep-9a", decision_time_ms=9100.0, ordinal=9), _evidence_all()[:1]
    )
    child_b = ledger.decide_feedback(
        make_rep("rep-9b", decision_time_ms=9200.0, ordinal=9), _evidence_all()[:1]
    )
    assert child_a.status == "suppressed_cooldown"
    assert child_b.status == "suppressed_cooldown"
    reupload = ledger.decide_feedback(rep, _evidence_all())
    assert reupload.duplicate is True

    logs = ledger.feedback_log()
    assert len(logs) == old_count == 1
    assert logs[0] == old
    assert logs[0]["feedback"]["message"] == old_content
    assert logs[0]["feedback"]["event_time_ms"] == old_time == 9000.0
    assert logs[0]["feedback"]["id"] == old_feedback_id


def test_acceptance_3_observations_of_the_prompt_are_not_rewritten_by_later_review_log():
    ledger = CoachingLedger("sess-1")
    conditions = make_conditions()
    review_window = {
        "target_metric": "upper_arm_forward_deg",
        "unit": "deg",
        "phase": "concentric",
        "aggregation": "mean",
        "pre_reps": _pre(),
        "mdc": make_mdc(4.0, condition_key=build_context_key(conditions, tuple(conditions.keys()))),
    }
    rep = make_rep("rep-9", review_window=review_window)
    decision = ledger.decide_feedback(rep, _evidence_all())
    assert decision.status == "issued"
    prompt_log_before = ledger.feedback_log()
    result = ledger.review_response(decision.review_prompt, _post())
    assert result.status == "short_term_improvement_observed"
    assert ledger.feedback_log() == prompt_log_before
    assert ledger.feedback_log()[0]["feedback"]["event_time_ms"] == 9000.0
