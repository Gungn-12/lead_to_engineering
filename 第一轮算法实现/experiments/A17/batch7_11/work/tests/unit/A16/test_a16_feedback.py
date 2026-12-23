"""A16 decide_feedback: priority, gates, cooldown, duplicate and freeze."""

from __future__ import annotations

from a16_helpers import (
    make_evidence,
    make_rep,
)
from smartmuscle.coaching import CoachingConfig, decide_feedback, load_config
from smartmuscle.core import validate_record


def _rom(**kwargs):
    kwargs.setdefault("payload", {"rom_class": "below_target"})
    return make_evidence("rom_assessment", kwargs.pop("evidence_id", "ev-rom"), **kwargs)


def _comp(**kwargs):
    kwargs.setdefault("payload", {"compensation_level": "obvious"})
    return make_evidence("pose_review", kwargs.pop("evidence_id", "ev-comp"), **kwargs)


def _tempo(**kwargs):
    kwargs.setdefault("payload", {"tempo_ratio": 0.5})
    return make_evidence("tempo_assessment", kwargs.pop("evidence_id", "ev-tempo"), **kwargs)


def _emg(**kwargs):
    kwargs.setdefault(
        "payload",
        {"quality_gate_passed": True, "conditions_match": True, "clue": True},
    )
    return make_evidence("emg_local_clue", kwargs.pop("evidence_id", "ev-emg"), **kwargs)


def _codes(decision):
    return {row["code"]: row for row in decision.candidates}


def test_all_four_candidates_valid_issues_only_the_highest_priority_amplitude_prompt():
    rep = make_rep("rep-9")
    decision = decide_feedback(rep, [_rom(), _comp(), _tempo(), _emg()], [])
    assert decision.status == "issued"
    assert decision.selected == "rom_short"
    assert decision.duplicate is False
    assert decision.feedback is not None
    assert decision.feedback["feedback_key"] == "a16.rom_restore.v1"
    assert decision.feedback["message"] == "下一次动作恢复目标幅度，把动作做完整。"
    assert decision.feedback["priority"] == 10
    assert decision.feedback["basis_evidence_ids"] == ["ev-rom"]
    assert decision.feedback["source_ids"] == ["ev-rom"]
    assert decision.selected_evidence_ids == ("ev-rom",)
    rows = _codes(decision)
    assert rows["rom_short"]["eligible"] is True
    assert rows["compensation_obvious"]["eligible"] is True
    assert rows["lowering_fast"]["eligible"] is True
    assert rows["emg_local_clue"]["eligible"] is True
    assert rows["compensation_obvious"]["suppression_reason"] == "lower_priority_than_selected"
    assert rows["lowering_fast"]["suppression_reason"] == "lower_priority_than_selected"
    assert rows["emg_local_clue"]["suppression_reason"] == "lower_priority_than_selected"
    assert validate_record(decision.feedback).valid


def test_missing_amplitude_evidence_cannot_be_treated_as_short_rom():
    # No amplitude evidence at all: falls to the next executable candidate.
    decision = decide_feedback(make_rep("rep-9"), [_comp(), _tempo()], [])
    assert decision.selected == "compensation_obvious"
    assert decision.feedback["feedback_key"] == "a16.arm_by_side.v1"
    rows = _codes(decision)
    assert rows["rom_short"]["eligible"] is False
    assert rows["rom_short"]["suppression_reason"] == "amplitude_evidence_missing"

    # Unknown amplitude evidence must not be judged as short ROM either.
    unknown = make_evidence(
        "rom_assessment", "ev-rom-unknown", payload={"rom_class": "unknown"}
    )
    decision2 = decide_feedback(make_rep("rep-9"), [unknown, _comp()], [])
    assert decision2.selected == "compensation_obvious"
    assert _codes(decision2)["rom_short"]["suppression_reason"] == "amplitude_evidence_missing"

    # No evidence: no prompt at all, stable suppression reason.
    none = decide_feedback(make_rep("rep-9"), [], [])
    assert none.status == "no_actionable_candidate"
    assert none.feedback is None
    assert none.reason == "amplitude_evidence_missing"
    assert all(row["eligible"] is False for row in none.candidates)


def test_amplitude_evidence_within_target_does_not_trigger():
    ev = make_evidence("rom_assessment", "ev-rom", payload={"rom_class": "achieved"})
    decision = decide_feedback(make_rep("rep-9"), [ev], [])
    assert decision.status == "no_actionable_candidate"
    assert _codes(decision)["rom_short"]["suppression_reason"] == "amplitude_within_target"


def test_evidence_quality_status_time_and_condition_gates():
    rep = make_rep("rep-9")
    low_quality = _rom(quality=0.3)
    d = decide_feedback(rep, [low_quality], [])
    assert d.status == "no_actionable_candidate"
    assert _codes(d)["rom_short"]["suppression_reason"] == "evidence_quality_below_threshold"

    missing_quality = _rom(quality=None)
    d = decide_feedback(rep, [missing_quality], [])
    assert _codes(d)["rom_short"]["suppression_reason"] == "evidence_quality_missing"

    pending = _rom(status="pending")
    d = decide_feedback(rep, [pending], [])
    assert _codes(d)["rom_short"]["suppression_reason"] == "evidence_pending"

    unavailable = _rom(status="unavailable")
    d = decide_feedback(rep, [unavailable], [])
    assert _codes(d)["rom_short"]["suppression_reason"] == "evidence_unavailable"

    future = _rom(available_at_ms=9001.0)
    d = decide_feedback(rep, [future], [])
    assert _codes(d)["rom_short"]["suppression_reason"] == "evidence_not_yet_available"

    no_time = _rom()
    no_time.pop("available_at_ms")
    d = decide_feedback(rep, [no_time], [])
    assert _codes(d)["rom_short"]["suppression_reason"] == "evidence_visible_time_missing"

    other_rep = _rom(rep_id="rep-other")
    d = decide_feedback(rep, [other_rep], [])
    assert _codes(d)["rom_short"]["suppression_reason"] == "evidence_for_other_rep"

    wrong_conditions = _rom(conditions={"load_kg": 99.0})
    d = decide_feedback(rep, [wrong_conditions], [])
    assert _codes(d)["rom_short"]["suppression_reason"] == "evidence_conditions_mismatch"


def test_compensation_and_tempo_thresholds_are_configuration_not_hardcoded():
    cfg = load_config()
    rep = make_rep("rep-9")
    below = make_evidence(
        "pose_review", "ev-comp", payload={"trunk_lean_back_deg": cfg.compensation_trunk_lean_deg - 0.1}
    )
    d = decide_feedback(rep, [below], [])
    assert _codes(d)["compensation_obvious"]["suppression_reason"] == "compensation_not_obvious"
    at = make_evidence(
        "pose_review", "ev-comp", payload={"trunk_lean_back_deg": cfg.compensation_trunk_lean_deg}
    )
    d = decide_feedback(rep, [at], [])
    assert d.selected == "compensation_obvious"

    arm = make_evidence(
        "pose_review",
        "ev-comp",
        payload={"upper_arm_forward_deg": cfg.compensation_arm_forward_deg},
    )
    assert decide_feedback(rep, [arm], []).selected == "compensation_obvious"

    slow_enough = make_evidence("tempo_assessment", "ev-tempo", payload={"tempo_ratio": 0.8})
    d = decide_feedback(rep, [slow_enough], [])
    assert _codes(d)["lowering_fast"]["suppression_reason"] == "lowering_not_fast"
    fast = make_evidence("tempo_assessment", "ev-tempo", payload={"tempo_ratio": 0.79})
    assert decide_feedback(rep, [fast], []).selected == "lowering_fast"
    flag = make_evidence("tempo_assessment", "ev-tempo", payload={"lowering_fast": True})
    assert decide_feedback(rep, [flag], []).selected == "lowering_fast"


def test_emg_local_clue_requires_quality_gate_and_condition_consistency():
    rep = make_rep("rep-9")
    ok = _emg()
    assert decide_feedback(rep, [ok], []).selected == "emg_local_clue"

    no_quality = make_evidence(
        "emg_local_clue",
        "ev-emg",
        payload={"quality_gate_passed": False, "conditions_match": True, "clue": True},
    )
    d = decide_feedback(rep, [no_quality], [])
    assert _codes(d)["emg_local_clue"]["suppression_reason"] == "emg_quality_gate_not_passed"
    assert d.status == "no_actionable_candidate"

    inconsistent = make_evidence(
        "emg_local_clue",
        "ev-emg",
        payload={"quality_gate_passed": True, "conditions_match": False, "clue": True},
    )
    d = decide_feedback(rep, [inconsistent], [])
    assert _codes(d)["emg_local_clue"]["suppression_reason"] == "emg_conditions_inconsistent"

    no_clue = make_evidence(
        "emg_local_clue",
        "ev-emg",
        payload={"quality_gate_passed": True, "conditions_match": True},
    )
    d = decide_feedback(rep, [no_clue], [])
    assert _codes(d)["emg_local_clue"]["suppression_reason"] == "emg_clue_missing"

    # A higher-priority candidate still wins over an otherwise valid EMG clue.
    assert decide_feedback(rep, [_tempo(), ok], []).selected == "lowering_fast"


def test_cooldown_suppresses_by_time_and_by_rep_gap_then_allows_again():
    cfg = load_config()
    first = decide_feedback(
        make_rep("rep-5", ordinal=5, decision_time_ms=9000.0), [_rom()], []
    )
    assert first.status == "issued"
    history = [first.to_dict()]

    within = decide_feedback(
        make_rep("rep-6", ordinal=6, decision_time_ms=9500.0), [_rom()], history
    )
    assert within.status == "suppressed_cooldown"
    assert within.reason == "cooldown_active"
    assert within.feedback is None
    assert within.cooldown["active"] is True
    assert within.cooldown["config"] == {
        "window_ms": cfg.feedback_cooldown_ms,
        "min_rep_gap": cfg.feedback_cooldown_min_rep_gap,
    }
    assert _codes(within)["rom_short"]["suppression_reason"] == "cooldown_active"
    assert within.candidates[0]["cooldown_detail"]["rule"] == "cooldown_ms"

    # Time has expired and the rep gap is large -> issued again.
    again = decide_feedback(
        make_rep("rep-20", ordinal=20, decision_time_ms=20000.0), [_rom()], history
    )
    assert again.status == "issued"
    assert again.feedback["id"] != first.feedback["id"]

    # Time expired but the next ordinal is still within the rep gap.
    gap = decide_feedback(
        make_rep("rep-6", ordinal=6, decision_time_ms=20000.0), [_rom()], history
    )
    assert gap.status == "suppressed_cooldown"
    assert gap.candidates[0]["cooldown_detail"]["rule"] == "cooldown_rep_gap"

    # Different session does not inherit the same-session cooldown.
    other_session = decide_feedback(
        make_rep("rep-6", ordinal=6, decision_time_ms=9500.0, session_id="sess-2"),
        [_rom()],
        history,
    )
    assert other_session.status == "issued"


def test_cooled_highest_priority_candidate_falls_through_to_next_executable():
    first = decide_feedback(make_rep("rep-5", ordinal=5, decision_time_ms=9000.0), [_rom()], [])
    history = [first.to_dict()]
    d = decide_feedback(
        make_rep("rep-6", ordinal=6, decision_time_ms=9500.0), [_rom(), _tempo()], history
    )
    assert d.selected == "lowering_fast"
    rows = _codes(d)
    assert rows["rom_short"]["suppression_reason"] == "cooldown_active"
    assert rows["lowering_fast"]["eligible"] is True
    assert d.cooldown["active"] is True
    assert any(hit["code"] == "rom_short" for hit in d.cooldown["hits"])


def test_duplicate_message_id_and_dedupe_key_return_the_same_feedback_identity():
    rep = make_rep("rep-9", message_id="m-1")
    first = decide_feedback(rep, [_rom()], [])
    assert first.status == "issued"
    history = [first.to_dict()]

    second = decide_feedback(rep, [_rom()], history)
    assert second.duplicate is True
    assert second.status == "duplicate"
    assert second.feedback["id"] == first.feedback["id"]
    assert second.selected == first.selected
    assert second.dedupe_key == first.dedupe_key

    no_message_rep = make_rep("rep-9")
    third = decide_feedback(no_message_rep, [_rom()], history)
    assert third.duplicate is True
    assert third.feedback["id"] == first.feedback["id"]
    assert third.reason == "duplicate_dedupe_key"

    # A new rep revision is a new prompt identity, not a duplicate.
    revised = make_rep("rep-9", revision=2, message_id="m-2", decision_time_ms=20000.0)
    fourth = decide_feedback(revised, [_rom()], history)
    assert fourth.duplicate is False
    assert fourth.status == "issued"
    assert fourth.feedback["id"] != first.feedback["id"]


def test_duplicate_message_id_is_scoped_to_its_session():
    first = decide_feedback(make_rep("rep-9", message_id="m-1"), [_rom()], [])
    history = [first.to_dict()]
    other = decide_feedback(
        make_rep("rep-9", message_id="m-1", session_id="sess-2"), [_rom()], history
    )
    assert other.status == "issued"
    assert other.feedback["id"] != first.feedback["id"]


def test_suspected_merge_freezes_all_prompts_and_keeps_evidence_for_the_log():
    rep = make_rep("rep-9", suspected_merge=True)
    d = decide_feedback(rep, [_rom(), _comp()], [])
    assert d.status == "frozen_suspected_merge"
    assert d.reason == "suspected_merge_frozen"
    assert d.feedback is None
    assert d.selected is None
    eligible_rows = [row for row in d.candidates if row["eligible"]]
    assert eligible_rows  # qualifying evidence is still logged for review
    assert all(row["suppression_reason"] == "suspected_merge_frozen" for row in eligible_rows)
    assert all(row["suppression_reason"] is not None for row in d.candidates)
    assert {row["code"] for row in d.candidates} == {
        "rom_short",
        "compensation_obvious",
        "lowering_fast",
        "bilateral_onset_lag",
        "emg_local_clue",
    }


def test_invalid_pending_and_superseded_reps_are_not_prompted():
    assert decide_feedback(make_rep("rep-9", valid=False), [_rom()], []).status == "not_eligible"
    pending = decide_feedback(make_rep("rep-9", confirmed=False), [_rom()], [])
    assert pending.status == "pending_confirmation"
    assert pending.reason == "pending_confirmation"
    superseded = decide_feedback(make_rep("rep-9", status="superseded"), [_rom()], [])
    assert superseded.status == "not_eligible"
    assert superseded.reason == "invalid_rep"


def test_snapshot_reference_id_is_recorded_without_mutating_evidence_basis():
    snap = {"snapshot_id": "a16ref-demo"}
    d = decide_feedback(make_rep("rep-9"), [_rom()], [], snapshot=snap)
    assert d.snapshot_id == "a16ref-demo"
    assert d.feedback["reference_snapshot_id"] == "a16ref-demo"
    assert "a16ref-demo" in d.feedback["source_ids"]
    assert d.feedback["basis_evidence_ids"] == ["ev-rom"]
    assert validate_record(d.feedback).valid


def test_evidence_deduplicates_same_id_and_same_origin_forwarding_copies():
    rep = make_rep("rep-9")
    first = _rom()
    duplicate = dict(first)
    d = decide_feedback(rep, [first, duplicate], [])
    assert d.selected == "rom_short"
    assert d.selected_evidence_ids == ("ev-rom",)
    assert d.feedback["basis_evidence_ids"] == ["ev-rom"]

    copy_a = _rom(evidence_id="ev-a", dedupe_key="origin-1")
    copy_b = _rom(evidence_id="ev-b", dedupe_key="origin-1")
    d2 = decide_feedback(rep, [copy_a, copy_b], [])
    assert d2.selected == "rom_short"
    assert d2.selected_evidence_ids == ("ev-a",)


def test_decision_log_records_candidates_suppression_reasons_cooldown_and_trigger_evidence():
    rep = make_rep("rep-9")
    d = decide_feedback(rep, [_rom(), _tempo(quality=0.2)], [])
    payload = d.to_dict()
    assert payload["status"] == "issued"
    assert payload["selected"] == "rom_short"
    assert payload["selected_evidence_ids"] == ["ev-rom"]
    assert payload["cooldown"]["config"]["window_ms"] == 8000.0
    assert payload["cooldown"]["active"] is False
    assert len(payload["candidates"]) == 5
    tempo = next(row for row in payload["candidates"] if row["code"] == "lowering_fast")
    assert tempo["eligible"] is False
    assert tempo["suppression_reason"] == "evidence_quality_below_threshold"
    assert tempo["evidence_ids"] == []
    assert "considered" in tempo
    # trigger-time evidence is copied into the log / feedback
    assert payload["feedback"]["basis_evidence_ids"] == ["ev-rom"]
    assert payload["feedback"]["reason"] == "rom_short"
    assert payload["evaluated_at_ms"] == 9000.0


def test_custom_config_changes_thresholds_without_code_change():
    cfg = CoachingConfig(
        feedback_cooldown_ms=0.0,
        feedback_cooldown_min_rep_gap=0,
        feedback_min_evidence_quality=0.95,
    )
    d = decide_feedback(make_rep("rep-9"), [_rom(quality=0.9)], [], config=cfg)
    assert d.status == "no_actionable_candidate"
    assert _codes(d)["rom_short"]["suppression_reason"] == "evidence_quality_below_threshold"
