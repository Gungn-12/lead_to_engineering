"""batch7_04 A16 repair: group-level prompt facts and malformed MDC details."""

from __future__ import annotations

import copy

import pytest

from a16_helpers import make_review_rep
from smartmuscle.coaching import review_response
from test_a16_review import _post, _prompt


def _next_set_reps(valid: bool = False, prompted: bool = True):
    reps = [
        make_review_rep(
            f"rep-{number}",
            forward=25.0,
            set_id="set-2",
            prompted=False,
        )
        for number in (21, 22, 23)
    ]
    for rep in reps:
        rep["set_had_prompt"] = False
    reps[0].update(valid=valid, prompted=prompted, set_had_prompt=prompted)
    return reps


def test_group_prompt_fact_survives_an_invalid_action_in_next_set():
    for valid in (False, True):
        result = review_response(_prompt(), _next_set_reps(valid=valid, prompted=True))
        assert result.status == "not_eligible_next_set_prompted"
        assert result.improved is None
        assert "next_set_had_prompt" in result.reasons


def test_group_prompt_fact_order_does_not_change_the_rejection():
    reps = _next_set_reps(valid=False, prompted=True)
    results = [
        review_response(_prompt(), reps),
        review_response(_prompt(), list(reversed(reps))),
        review_response(_prompt(), reps[1:] + reps[:1]),
    ]
    assert {result.status for result in results} == {"not_eligible_next_set_prompted"}
    assert all(result.improved is None for result in results)
    assert all("next_set_had_prompt" in result.reasons for result in results)


def test_group_prompt_fact_from_only_set_had_prompt_on_invalid_action():
    reps = _next_set_reps(valid=False, prompted=False)
    reps[0]["set_had_prompt"] = True
    result = review_response(_prompt(), reps)
    assert result.status == "not_eligible_next_set_prompted"
    assert result.improved is None
    assert "next_set_had_prompt" in result.reasons


@pytest.mark.parametrize("flag", ["true", "false", 1, 0])
def test_group_prompt_fact_non_boolean_on_invalid_action_is_pending(flag):
    reps = _next_set_reps(valid=False, prompted=False)
    reps[0].update(prompted=flag, set_had_prompt=flag)
    result = review_response(_prompt(), reps)
    assert result.status == "pending"
    assert result.improved is None
    assert "next_set_prompt_status_not_boolean" in result.reasons


def test_group_prompt_fact_missing_on_invalid_action_is_pending():
    reps = _next_set_reps(valid=False, prompted=False)
    reps[0].update(prompted=None, set_had_prompt=None)
    result = review_response(_prompt(), reps)
    assert result.status == "pending"
    assert result.improved is None
    assert "next_set_prompt_status_unknown" in result.reasons


def test_valid_unprompted_controls_survive_both_measurement_validity_states():
    for valid in (False, True):
        result = review_response(_prompt(), _next_set_reps(valid=valid, prompted=False))
        assert result.status == "next_set_maintenance_observed"
        assert result.improved is True
        assert result.scope == "next_set_unprompted"


def test_old_version_prompt_fact_does_not_pollute_current_group():
    for old_first in (True, False):
        reps = _next_set_reps(valid=True, prompted=False)
        reps[0]["event_version"] = "rep-21@2"
        reps[0]["revision"] = 2
        old = copy.deepcopy(reps[0])
        old.update(
            event_version="rep-21@1",
            revision=1,
            valid=False,
            prompted=True,
            set_had_prompt=True,
        )
        ordered = [old] + reps if old_first else reps + [old]
        result = review_response(_prompt(), ordered)
        assert result.status == "next_set_maintenance_observed"
        assert result.improved is True


def test_revoked_prompt_fact_does_not_pollute_current_group():
    reps = _next_set_reps(valid=True, prompted=False)
    revoked = make_review_rep(
        "rep-24",
        forward=25.0,
        set_id="set-2",
        prompted=True,
        superseded=True,
    )
    result = review_response(_prompt(), reps + [revoked])
    assert result.status == "next_set_maintenance_observed"
    assert result.improved is True


def test_other_group_or_session_prompt_fact_does_not_pollute_target_group():
    reps = _next_set_reps(valid=True, prompted=False)
    other_group = make_review_rep(
        "rep-25",
        forward=25.0,
        set_id="set-1",
        prompted=True,
        valid=False,
    )
    other_session = make_review_rep(
        "rep-26",
        forward=25.0,
        set_id="set-2",
        session_id="sess-other",
        prompted=True,
        valid=False,
    )
    result = review_response(_prompt(), reps + [other_group, other_session])
    assert result.status == "next_set_maintenance_observed"
    assert result.improved is True


@pytest.mark.parametrize("detail", ["broken", [], 1])
def test_explicitly_malformed_mdc_conditions_are_invalid(detail):
    prompt = _prompt()
    prompt["mdc"]["conditions"] = detail
    result = review_response(prompt, _post())
    assert result.status == "observed_change_only"
    assert result.improved is None
    assert result.mdc_valid is False
    assert "mdc_invalid" in result.reasons
    assert "mdc_conditions_invalid" in result.reasons
    assert result.changes["target_deviation_delta"] == 6.0


def test_mdc_key_only_and_valid_matching_details_controls_are_preserved():
    key_only = _prompt()
    key_only["mdc"].pop("conditions", None)
    accepted = review_response(key_only, _post())
    assert accepted.status == "short_term_improvement_observed"
    assert accepted.mdc_valid is True
    assert accepted.improved is True

    matching = _prompt()
    matching["mdc"]["conditions"] = copy.deepcopy(matching["conditions"])
    accepted = review_response(matching, _post())
    assert accepted.mdc_valid is True
    assert accepted.improved is True

    mismatch = _prompt()
    mismatch["mdc"]["conditions"] = {
        **mismatch["conditions"],
        "load_kg": 99.0,
    }
    rejected = review_response(mismatch, _post())
    assert rejected.mdc_valid is False
    assert rejected.improved is None
    assert "mdc_condition_mismatch" in rejected.reasons

    bad_aggregation = _prompt()
    bad_aggregation["mdc"]["aggregation"] = "median"
    rejected = review_response(bad_aggregation, _post())
    assert rejected.mdc_valid is False
    assert rejected.improved is None
    assert "mdc_aggregation_mismatch" in rejected.reasons

    bad_unit = _prompt()
    bad_unit["mdc"]["unit"] = "rad"
    rejected = review_response(bad_unit, _post())
    assert rejected.mdc_valid is False
    assert rejected.improved is None
    assert "mdc_unit_mismatch" in rejected.reasons
