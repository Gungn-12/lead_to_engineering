"""Batch-7 rework: block fake improvement from load/time/unit contradictions.

The three reviewer probes (99 kg vs 8 kg, post available time before the
prompt, 0.4 rad vs 8 deg) plus the original positive and negative controls
and missing / duplicate / cross-group cases.
"""

from __future__ import annotations

import copy

import pytest

from a16_helpers import (
    make_conditions,
    make_review_rep,
)
from smartmuscle.coaching import review_response
from test_a16_review import _post, _pre, _prompt


# ------------------------------------------------------- P2: load and timing


def test_p2_pre_window_load_99kg_against_prompt_8kg_is_not_comparable():
    prompt = _prompt()
    post = _post()
    for rep in prompt["pre_reps"]:
        rep["conditions"]["load_kg"] = 99.0
    result = review_response(prompt, post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "condition_mismatch" in result.reasons
    assert "pre_window_condition_check_failed" in result.reasons
    assert result.changes["target_deviation_delta"] is None
    assert result.comparability["comparable"] is False


def test_p2_post_window_load_mismatch_is_still_not_comparable():
    prompt = _prompt()
    post = _post()
    for rep in post:
        rep["conditions"]["load_kg"] = 99.0
    result = review_response(prompt, post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "same_set_condition_check_failed" in result.reasons


def test_p2_post_available_time_before_prompt_is_rejected():
    prompt = _prompt()
    post = _post()
    for index, rep in enumerate(post):
        rep["available_at_ms"] = 8500.0 + index * 1000.0
    result = review_response(prompt, post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "post_available_before_prompt" in result.reasons
    assert "post_available_before_event_time" in result.reasons
    assert result.changes["target_deviation_delta"] is None


def test_p2_event_time_before_prompt_with_late_availability_is_rejected():
    prompt = _prompt()
    post = _post()
    for rep in post:
        rep["event_time_ms"] = 9000.0
        rep["available_at_ms"] = 12000.0
    result = review_response(prompt, post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "post_rep_event_not_after_prompt" in result.reasons


def test_p2_pre_event_or_availability_after_prompt_is_rejected():
    prompt = _prompt()
    prompt["pre_reps"][0]["event_time_ms"] = 10600.0
    prompt["pre_reps"][0]["available_at_ms"] = 11000.0
    result = review_response(prompt, _post())
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "pre_rep_event_not_before_prompt" in result.reasons
    assert "pre_available_after_prompt" in result.reasons


@pytest.mark.parametrize(
    "field, reason_token",
    [
        ("event_time_ms", "post_event_time_ms_missing"),
        ("available_at_ms", "post_available_at_ms_missing"),
        ("event_version", "post_event_version_missing"),
        ("subject_id", "post_subject_missing"),
        ("session_id", "post_session_missing"),
    ],
)
def test_missing_time_identity_or_version_evidence_is_pending(field, reason_token):
    prompt = _prompt()
    post = _post()
    post[1].pop(field)
    result = review_response(prompt, post)
    assert result.status == "pending"
    assert result.improved is None
    assert reason_token in result.reasons
    assert "review_window_evidence_missing" in result.reasons


def test_missing_prompt_issued_time_is_pending():
    prompt = _prompt()
    prompt.pop("issued_at_ms")
    result = review_response(prompt, _post())
    assert result.status == "pending"
    assert result.improved is None
    assert "prompt_issued_at_missing" in result.reasons


def test_missing_pre_load_key_and_missing_condition_object_are_rejected():
    prompt = _prompt()
    prompt["pre_reps"][0]["conditions"].pop("load_kg")
    result = review_response(prompt, _post())
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "condition_missing" in result.reasons

    prompt2 = _prompt()
    prompt2["pre_reps"][1]["conditions"] = None
    result2 = review_response(prompt2, _post())
    assert result2.status == "not_comparable"
    assert result2.improved is None
    assert "pre_condition_missing" in result2.reasons


# -------------------------------------------------------------- P3: units


def test_p3_trunk_lean_radian_against_degree_reference_is_rejected():
    prompt = _prompt()
    post = _post()
    for rep in post:
        rep["metrics"]["trunk_lean_back_deg"].update(value=0.4, unit="rad")
    result = review_response(prompt, post)
    assert result.status == "pending"
    assert result.improved is None
    assert "compensation_evidence_unavailable" in result.reasons
    assert any("metric_unit_mismatch" in reason for reason in result.reasons)
    assert result.changes["trunk_lean_back_delta_deg"] is None


def test_p3_elbow_rom_radian_against_degree_reference_is_rejected():
    prompt = _prompt()
    post = _post()
    for rep in post:
        rep["metrics"]["elbow_rom_deg"].update(value=0.4, unit="rad")
    result = review_response(prompt, post)
    assert result.status == "pending"
    assert result.improved is None
    assert "rom_evidence_unavailable" in result.reasons
    assert any("metric_unit_mismatch" in reason for reason in result.reasons)


def test_missing_or_mismatched_target_metric_unit_is_rejected():
    prompt = _prompt()
    post = _post()
    post[0]["metrics"]["upper_arm_forward_deg"]["unit"] = "rad"
    result = review_response(prompt, post)
    assert result.status == "pending"
    assert result.improved is None
    assert any("metric_unit_mismatch" in reason for reason in result.reasons)

    prompt2 = _prompt()
    post2 = _post()
    post2[0]["metrics"]["trunk_lean_back_deg"].pop("unit")
    result2 = review_response(prompt2, post2)
    assert result2.status == "pending"
    assert result2.improved is None
    assert any("metric_unit_missing" in reason for reason in result2.reasons)


# -------------------------------------- identity / independence / versions


def test_subject_session_variant_and_pre_set_mismatch_are_rejected():
    prompt = _prompt()
    post = _post()
    post[0]["subject_id"] = "subject-2"
    result = review_response(prompt, post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "post_subject_mismatch" in result.reasons

    post2 = _post()
    post2[1]["session_id"] = "sess-2"
    result2 = review_response(_prompt(), post2)
    assert result2.status == "not_comparable"
    assert result2.improved is None
    assert "post_session_mismatch" in result2.reasons

    prompt3 = _prompt()
    prompt3["pre_reps"][0]["conditions"]["action_variant"] = "other_variant"
    result3 = review_response(prompt3, _post())
    assert result3.status == "not_comparable"
    assert result3.improved is None
    assert (
        "condition_mismatch" in result3.reasons
        or "condition_missing" in result3.reasons
    )

    prompt4 = _prompt()
    prompt4["pre_reps"][0]["set_id"] = "set-9"
    result4 = review_response(prompt4, _post())
    assert result4.status == "not_comparable"
    assert result4.improved is None
    assert "pre_set_mismatch" in result4.reasons


def test_overlapping_pre_post_rep_ids_and_event_versions_are_rejected():
    prompt = _prompt()
    post = copy.deepcopy(_pre())
    for rep in post:
        rep["event_time_ms"] = 11000.0
        rep["available_at_ms"] = 12000.0
    result = review_response(prompt, post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "pre_post_rep_overlap" in result.reasons
    assert "pre_post_event_version_overlap" in result.reasons


def test_duplicate_event_version_inside_window_is_pending():
    prompt = _prompt()
    post = _post()
    post[1]["event_version"] = post[0]["event_version"]
    result = review_response(prompt, post)
    assert result.status == "pending"
    assert result.improved is None
    assert "duplicate_event_version_in_post_window" in result.reasons


def test_duplicate_identical_post_rep_is_pending_like_the_reviewer_control():
    prompt = _prompt()
    post = _post()
    post[1] = post[0]
    result = review_response(prompt, post)
    assert result.status == "pending"
    assert result.improved is None
    assert "insufficient_followup_valid_reps" in result.reasons


def test_invalid_revision_is_pending():
    prompt = _prompt()
    post = _post()
    post[0]["revision"] = 0
    result = review_response(prompt, post)
    assert result.status == "pending"
    assert result.improved is None
    assert "post_revision_invalid" in result.reasons


# ------------------------------------------------------ valid controls stay


def test_valid_positive_control_and_original_negative_controls_still_hold():
    positive = review_response(_prompt(), _post())
    assert positive.status == "short_term_improvement_observed"
    assert positive.improved is True
    assert positive.changes["target_deviation_delta"] == pytest.approx(6.0)
    assert positive.changes["trunk_lean_back_delta_deg"] == 0.0
    assert positive.changes["elbow_rom_delta_deg"] == 0.0

    equal_mdc = review_response(_prompt(), _post(forward=27.0))
    assert equal_mdc.status == "not_confirmed"
    assert "delta_not_above_mdc" in equal_mdc.reasons

    new_lean = review_response(_prompt(), _post(forward=25.0, lean=20.0))
    assert new_lean.status == "not_confirmed"
    assert "lean_back_increased" in new_lean.reasons

    rom_shrink = review_response(_prompt(), _post(forward=25.0, rom=70.0))
    assert rom_shrink.status == "not_confirmed"
    assert "rom_shrunk" in rom_shrink.reasons

    hip_occluded = review_response(
        _prompt(),
        [
            make_review_rep("rep-11", forward=25.0, visibility={"hip": False}),
            make_review_rep("rep-12", forward=25.0, visibility={"hip": False}),
        ],
    )
    assert hip_occluded.status == "pending"
    assert "compensation_evidence_unavailable" in hip_occluded.reasons

    one_post = review_response(_prompt(), [make_review_rep("rep-11", forward=25.0)])
    assert one_post.status == "pending"
    assert "insufficient_followup_valid_reps" in one_post.reasons


def test_cross_group_next_set_sync_conditions_and_prompt_status_still_gate():
    prompt = _prompt()
    unprompted = review_response(
        prompt,
        [
            make_review_rep("rep-21", forward=25.0, set_id="set-2", prompted=False),
            make_review_rep("rep-22", forward=25.0, set_id="set-2", prompted=False),
        ],
    )
    assert unprompted.status == "next_set_maintenance_observed"
    assert unprompted.scope == "next_set_unprompted"
    assert set(unprompted.source_set_ids) == {"set-1", "set-2"}

    prompted = review_response(
        prompt,
        [
            make_review_rep("rep-21", forward=25.0, set_id="set-2", prompted=True),
            make_review_rep("rep-22", forward=25.0, set_id="set-2", prompted=True),
        ],
    )
    assert prompted.status == "not_eligible_next_set_prompted"

    wrong_load = review_response(
        prompt,
        [
            make_review_rep("rep-21", forward=25.0, set_id="set-2", prompted=False,
                            conditions=make_conditions(load_kg=99.0)),
            make_review_rep("rep-22", forward=25.0, set_id="set-2", prompted=False,
                            conditions=make_conditions(load_kg=99.0)),
        ],
    )
    assert wrong_load.status == "not_comparable"
    assert "cross_set_condition_check_failed" in wrong_load.reasons

    mixed = review_response(
        prompt,
        [
            make_review_rep("rep-21", forward=25.0, set_id="set-1", prompted=False),
            make_review_rep("rep-22", forward=25.0, set_id="set-2", prompted=False),
        ],
    )
    assert mixed.status == "not_comparable"
    assert "mixed_set_sources" in mixed.reasons


def test_valid_positive_prompt_with_explicit_issued_time_helper_still_works():
    # make_review_prompt's issued_at_ms is explicit; control remains positive.
    prompt = _prompt()
    assert prompt["issued_at_ms"] == 10500.0
    assert [_rep_key(rep) for rep in _pre()] == [
        ("rep-5", 5000.0, 5500.0),
        ("rep-6", 6000.0, 6500.0),
    ]


def _rep_key(rep):
    return (rep["rep_id"], rep["event_time_ms"], rep["available_at_ms"])
