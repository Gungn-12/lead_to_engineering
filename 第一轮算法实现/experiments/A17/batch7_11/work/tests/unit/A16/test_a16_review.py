"""A16 review_response: pre/post-2 comparison, MDC, occlusion, next-set rules."""

from __future__ import annotations

import pytest

from a16_helpers import (
    make_conditions,
    make_mdc,
    make_review_prompt,
    make_review_rep,
)
from smartmuscle.coaching import CoachingInputError, review_response


def _pre():
    return [
        make_review_rep("rep-5", forward=30.0, lean=8.0, rom=100.0),
        make_review_rep("rep-6", forward=32.0, lean=8.0, rom=100.0),
    ]


def _post(forward=25.0, lean=8.0, rom=100.0, **kwargs):
    return [
        make_review_rep("rep-11", forward=forward, lean=lean, rom=rom, **kwargs),
        make_review_rep("rep-12", forward=forward, lean=lean, rom=rom, **kwargs),
    ]


def _prompt(**kwargs):
    return make_review_prompt(_pre(), **kwargs)


def test_forward_swing_drop_of_6_deg_with_mdc_4_records_short_term_improvement():
    result = review_response(_prompt(mdc=make_mdc(4.0, condition_key=_prompt()["condition_key"])), _post(25.0))
    assert result.status == "short_term_improvement_observed"
    assert result.improved is True
    assert result.changes["target_deviation_delta"] == pytest.approx(6.0)
    assert result.changes["trunk_lean_back_delta_deg"] == 0.0
    assert result.changes["elbow_rom_delta_deg"] == 0.0
    assert result.reasons == ()
    assert result.mdc_valid is True and result.mdc["value"] == 4.0
    assert result.scope == "same_set_short_term"
    assert result.causal_claim is False
    assert any("不作因果" in note for note in result.notes)
    assert result.pre_window["aggregate"]["target"] == 31.0
    assert result.post_window["aggregate"]["target"] == 25.0
    assert result.pre_window["aggregation"] == result.post_window["aggregation"] == "mean"


def test_obvious_new_lean_back_blocks_improvement_claim():
    result = review_response(_prompt(), _post(25.0, lean=20.0))
    assert result.status == "not_confirmed"
    assert result.improved is False
    assert "lean_back_increased" in result.reasons
    assert result.changes["trunk_lean_back_delta_deg"] == 12.0


def test_rom_shrink_blocks_improvement_claim():
    result = review_response(_prompt(), _post(25.0, rom=70.0))
    assert result.status == "not_confirmed"
    assert "rom_shrunk" in result.reasons
    assert result.changes["elbow_rom_delta_deg"] == -30.0


def test_delta_exactly_equal_to_mdc_does_not_pass():
    result = review_response(_prompt(), _post(27.0))
    assert result.changes["target_deviation_delta"] == 4.0
    assert result.mdc_valid is True
    assert result.status == "not_confirmed"
    assert result.improved is False
    assert "delta_not_above_mdc" in result.reasons


def test_only_one_valid_followup_is_pending():
    result = review_response(_prompt(), [make_review_rep("rep-11", forward=25.0)])
    assert result.status == "pending"
    assert result.improved is None
    assert "insufficient_followup_valid_reps" in result.reasons
    assert result.post_window["n_valid"] == 0


def test_zero_or_invalid_or_superseded_followups_are_pending():
    zero = review_response(_prompt(), [])
    assert zero.status == "pending"
    assert zero.improved is None
    invalid_only = review_response(
        _prompt(), [make_review_rep("rep-11", forward=25.0, valid=False)]
    )
    assert invalid_only.status == "pending"
    superseded = review_response(
        _prompt(), [make_review_rep("rep-11", forward=25.0, superseded=True)]
    )
    assert superseded.status == "pending"
    one_valid = review_response(
        _prompt(),
        [
            make_review_rep("rep-11", forward=25.0),
            make_review_rep("rep-12", forward=25.0, valid=False),
            make_review_rep("rep-13", forward=25.0, superseded=True),
        ],
    )
    assert one_valid.status == "pending"


def test_hip_occlusion_does_not_claim_compensation_has_been_ruled_out():
    post = [
        make_review_rep("rep-11", forward=25.0, visibility={"hip": False}),
        make_review_rep("rep-12", forward=25.0, visibility={"hip": False}),
    ]
    result = review_response(_prompt(), post)
    assert result.status == "pending"
    assert result.improved is None
    assert "compensation_evidence_unavailable" in result.reasons
    assert any("hip_landmark_occluded" in reason for reason in result.reasons)
    assert result.status != "short_term_improvement_observed"


def test_hip_occlusion_via_unavailable_metric_is_also_pending():
    pre = _pre()
    post = [
        make_review_rep(
            "rep-11",
            forward=25.0,
            metrics={
                "upper_arm_forward_deg": {"value": 25.0, "unit": "deg", "quality": 0.9, "status": "available"},
                "trunk_lean_back_deg": {"value": None, "status": "unavailable", "reason": "hip_landmark_occluded"},
                "elbow_rom_deg": {"value": 100.0, "unit": "deg", "quality": 0.9, "status": "available"},
            },
        ),
        make_review_rep(
            "rep-12",
            forward=25.0,
            metrics={
                "upper_arm_forward_deg": {"value": 25.0, "unit": "deg", "quality": 0.9, "status": "available"},
                "trunk_lean_back_deg": {"value": None, "status": "unavailable", "reason": "hip_landmark_occluded"},
                "elbow_rom_deg": {"value": 100.0, "unit": "deg", "quality": 0.9, "status": "available"},
            },
        ),
    ]
    result = review_response(make_review_prompt(pre), post)
    assert result.status == "pending"
    assert "compensation_evidence_unavailable" in result.reasons


def test_without_reliable_mdc_only_the_observed_change_is_presented():
    result = review_response(_prompt(mdc=None), _post(25.0))
    assert result.status == "observed_change_only"
    assert result.improved is None
    assert result.mdc_valid is False
    assert "mdc_missing" in result.reasons
    assert result.changes["target_deviation_delta"] == pytest.approx(6.0)
    assert result.changes["trunk_lean_back_delta_deg"] == 0.0
    assert result.changes["elbow_rom_delta_deg"] == 0.0


@pytest.mark.parametrize(
    "mdc_change, expected_issue",
    [
        ({"aggregation": "median"}, "mdc_aggregation_mismatch"),
        ({"source": ""}, "mdc_source_missing"),
        ({"condition_key": "other-condition"}, "mdc_condition_mismatch"),
        ({"unit": "ms"}, "mdc_unit_mismatch"),
        ({"value": 0.0}, "mdc_value_invalid"),
    ],
)
def test_unreliable_mdc_metadata_is_reported_and_not_used_for_improvement(mdc_change, expected_issue):
    prompt = _prompt()
    prompt["mdc"].update(mdc_change)
    result = review_response(prompt, _post(25.0))
    assert result.status == "observed_change_only"
    assert result.improved is None
    assert result.mdc_valid is False
    assert expected_issue in result.mdc_issues


def test_mdc_with_explicit_conditions_instead_of_condition_key_is_accepted():
    prompt = _prompt()
    prompt["mdc"].pop("condition_key")
    prompt["mdc"]["conditions"] = make_conditions()
    result = review_response(prompt, _post(25.0))
    assert result.mdc_valid is True
    assert result.status == "short_term_improvement_observed"


def test_pre_window_shortage_is_pending():
    prompt = make_review_prompt(_pre()[:1])
    result = review_response(prompt, _post(25.0))
    assert result.status == "pending"
    assert "insufficient_pre_window" in result.reasons


def test_median_aggregation_is_used_on_both_windows_consistently():
    pre = [
        make_review_rep("rep-5", forward=30.0, lean=8.0, rom=100.0),
        make_review_rep("rep-6", forward=33.0, lean=8.0, rom=100.0),
    ]
    post = [
        make_review_rep("rep-11", forward=25.0, lean=8.0, rom=100.0),
        make_review_rep("rep-12", forward=28.0, lean=8.0, rom=100.0),
    ]
    prompt = make_review_prompt(pre, aggregation="median")
    result = review_response(prompt, post)
    assert result.pre_window["aggregate"]["target"] == 31.5
    assert result.post_window["aggregate"]["target"] == 26.5
    assert result.changes["target_deviation_delta"] == pytest.approx(5.0)
    assert result.pre_window["aggregation"] == result.post_window["aggregation"] == "median"
    assert result.status == "short_term_improvement_observed"


def test_same_set_condition_mismatch_is_not_comparable():
    post = [
        make_review_rep("rep-11", forward=25.0, conditions=make_conditions(load_kg=12.0)),
        make_review_rep("rep-12", forward=25.0, conditions=make_conditions(load_kg=12.0)),
    ]
    result = review_response(_prompt(), post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert result.comparability["comparable"] is False
    assert "load_kg" in result.comparability["mismatched_keys"]


def test_next_set_unprompted_is_scored_independently_and_marks_source_sets():
    post = [
        make_review_rep("rep-21", forward=25.0, set_id="set-2", prompted=False),
        make_review_rep("rep-22", forward=25.0, set_id="set-2", prompted=False),
    ]
    result = review_response(_prompt(), post)
    assert result.status == "next_set_maintenance_observed"
    assert result.scope == "next_set_unprompted"
    assert result.improved is True
    assert result.prompt_set_id == "set-1"
    assert set(result.source_set_ids) == {"set-1", "set-2"}
    assert result.post_window["rep_ids"] == ["rep-21", "rep-22"]


def test_next_set_with_prompt_is_not_a_no_prompt_maintenance_measurement():
    post = [
        make_review_rep("rep-21", forward=25.0, set_id="set-2", prompted=True),
        make_review_rep("rep-22", forward=25.0, set_id="set-2", prompted=True),
    ]
    result = review_response(_prompt(), post)
    assert result.status == "not_eligible_next_set_prompted"
    assert "next_set_had_prompt" in result.reasons
    assert result.improved is None


def test_next_set_with_unknown_prompt_status_is_pending():
    post = [
        make_review_rep("rep-21", forward=25.0, set_id="set-2", prompted=None),
        make_review_rep("rep-22", forward=25.0, set_id="set-2", prompted=None),
    ]
    result = review_response(_prompt(), post)
    assert result.status == "pending"
    assert "next_set_prompt_status_unknown" in result.reasons


def test_cross_set_sync_conditions_are_checked_and_reported():
    post = [
        make_review_rep("rep-21", forward=25.0, set_id="set-2", prompted=False,
                        conditions=make_conditions(load_kg=12.0)),
        make_review_rep("rep-22", forward=25.0, set_id="set-2", prompted=False,
                        conditions=make_conditions(load_kg=12.0)),
    ]
    result = review_response(_prompt(), post)
    assert result.status == "not_comparable"
    assert result.comparability["mismatched_keys"] == ["load_kg"]
    assert "cross_set_condition_check_failed" in result.reasons
    assert set(result.source_set_ids) == {"set-1", "set-2"}


def test_mixed_set_sources_are_not_comparable():
    post = [
        make_review_rep("rep-11", forward=25.0, set_id="set-1"),
        make_review_rep("rep-12", forward=25.0, set_id="set-2"),
    ]
    result = review_response(_prompt(), post)
    assert result.status == "not_comparable"
    assert "mixed_set_sources" in result.reasons


def test_missing_required_prompt_fields_raise_input_error():
    prompt = _prompt()
    prompt.pop("target_metric")
    with pytest.raises(CoachingInputError):
        review_response(prompt, _post(25.0))
    with pytest.raises(CoachingInputError):
        review_response("not-a-mapping", _post(25.0))


def test_repeated_review_call_is_deterministic_and_does_not_claim_causality():
    prompt = _prompt()
    first = review_response(prompt, _post(25.0))
    second = review_response(prompt, _post(25.0))
    assert first.to_dict() == second.to_dict()
    assert first.review_id == second.review_id
    assert first.causal_claim is False
    assert first.assessed_at_ms == 12500.0
