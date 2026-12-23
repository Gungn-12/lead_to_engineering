"""Batch-7.03 phase-1 A16 repair: A16.1-A16.4 from business.py / business.json."""

from __future__ import annotations

import copy

from a16_helpers import make_conditions
from smartmuscle.coaching import review_response
from test_a16_review import _post, _prompt


def _flatten_metrics(rep):
    for item in rep:
        item.update(item.pop("metrics"))


def test_a16_1_flat_metric_positive_control_still_passes():
    prompt, post = _prompt(), _post()
    _flatten_metrics(post)
    result = review_response(prompt, post)
    assert result.status == "short_term_improvement_observed"
    assert result.improved is True
    assert result.mdc_valid is True
    assert result.changes["target_deviation_delta"] == 6.0


def test_a16_1_flat_duplicate_evidence_is_rejected_like_nested():
    prompt, post = _prompt(), _post()
    _flatten_metrics(post)
    post[1] = {
        **copy.deepcopy(post[0]),
        "rep_id": post[1]["rep_id"],
        "event_version": post[1]["event_version"],
    }
    result = review_response(prompt, post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "duplicate_evidence_id_in_post_window" in result.reasons
    assert result.changes["target_deviation_delta"] is None


def test_a16_1_nested_duplicate_evidence_matches_flat_rejection():
    prompt, post = _prompt(), _post()
    post[1] = {
        **copy.deepcopy(post[0]),
        "rep_id": post[1]["rep_id"],
        "event_version": post[1]["event_version"],
    }
    nested = review_response(prompt, post)
    flat_prompt, flat_post = _prompt(), _post()
    _flatten_metrics(flat_post)
    flat_post[1] = {
        **copy.deepcopy(flat_post[0]),
        "rep_id": flat_post[1]["rep_id"],
        "event_version": flat_post[1]["event_version"],
    }
    flat = review_response(flat_prompt, flat_post)
    assert nested.status == flat.status == "not_comparable"
    assert nested.improved is None and flat.improved is None
    assert "duplicate_evidence_id_in_post_window" in nested.reasons
    assert "duplicate_evidence_id_in_post_window" in flat.reasons


def _ambiguous_pair(order: str):
    prompt, post = _prompt(), _post()
    bad = copy.deepcopy(post[0])
    bad["event_version"] = "rep-11@2"
    bad["metrics"]["upper_arm_forward_deg"]["value"] = 42.0
    if order == "first":
        return prompt, [bad] + post
    return prompt, post + [bad]


def test_a16_2_event_version_order_ambiguous_without_explicit_revision():
    first = review_response(*_ambiguous_pair("first"))
    last = review_response(*_ambiguous_pair("last"))
    for result in (first, last):
        assert result.status == "not_comparable"
        assert result.improved is None
        assert "ambiguous_rep_version_order" in result.reasons
        assert result.changes["target_deviation_delta"] is None
    assert first.improved == last.improved
    assert first.changes["target_deviation_delta"] == last.changes["target_deviation_delta"]


def test_a16_2_explicit_revision_resolves_order_independently():
    results = []
    for order in ("first", "last"):
        prompt, post = _ambiguous_pair(order)
        for rep in post:
            if rep.get("event_version") == "rep-11@2":
                rep["revision"] = 2
            elif rep.get("rep_id") == "rep-11":
                rep["revision"] = 1
        results.append(review_response(prompt, post))
    for result in results:
        assert result.status == "not_confirmed"
        assert result.improved is False
        assert result.changes["target_deviation_delta"] == -2.5
        assert "delta_not_above_mdc" in result.reasons
    assert results[0].improved == results[1].improved
    assert results[0].changes == results[1].changes


def test_a16_2_version_strings_are_not_parsed_to_guess_order():
    prompt = _prompt()
    post = _post()
    bad = copy.deepcopy(post[0])
    bad["event_version"] = "rep-11@999"
    bad["metrics"]["upper_arm_forward_deg"]["value"] = 42.0
    result = review_response(prompt, [bad] + post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "ambiguous_rep_version_order" in result.reasons


def test_a16_3_mdc_conditions_detail_contradicting_key_is_not_valid():
    prompt = _prompt()
    prompt["mdc"]["conditions"] = {**prompt["conditions"], "load_kg": 99.0}
    result = review_response(prompt, _post())
    assert result.status == "observed_change_only"
    assert result.improved is None
    assert result.mdc_valid is False
    assert "mdc_condition_mismatch" in result.reasons
    assert result.changes["target_deviation_delta"] == 6.0

    good_prompt = _prompt()
    good_prompt["mdc"]["conditions"] = make_conditions()
    good = review_response(good_prompt, _post())
    assert good.status == "short_term_improvement_observed"
    assert good.improved is True
    assert good.mdc_valid is True


def test_a16_3_mdc_key_and_conditions_must_each_match_actual_conditions():
    prompt = _prompt()
    prompt["mdc"]["conditions"] = make_conditions()
    prompt["mdc"]["condition_key"] = "stale-other-key"
    result = review_response(prompt, _post())
    assert result.status == "observed_change_only"
    assert result.improved is None
    assert result.mdc_valid is False
    assert "mdc_condition_mismatch" in result.reasons


def test_conflicting_actual_loads_still_prevent_improvement_claims():
    prompt = _prompt()
    prompt["pre_reps"][0]["conditions"]["load_kg"] = 99.0
    result = review_response(prompt, _post())
    assert result.improved is not True
    assert result.status == "not_comparable"
    assert "pre_window_condition_check_failed" in result.reasons


def test_a16_4_next_set_prompted_requires_explicit_boolean():
    for flag, expected_status in (
        (True, "not_eligible_next_set_prompted"),
        (False, "next_set_maintenance_observed"),
        ("true", "pending"),
        ("false", "pending"),
        (None, "pending"),
    ):
        prompt, post = _prompt(), _post()
        for rep in post:
            rep.update(set_id="set-2", prompted=flag)
        result = review_response(prompt, post)
        assert result.status == expected_status
        if expected_status != "next_set_maintenance_observed":
            assert result.improved is None
    text_prompt, text_post = _prompt(), _post()
    for rep in text_post:
        rep.update(set_id="set-2", prompted="true")
    text_result = review_response(text_prompt, text_post)
    assert text_result.status == "pending"
    assert text_result.improved is None
    assert "next_set_prompt_status_not_boolean" in text_result.reasons


def test_a16_4_non_boolean_set_flag_is_not_accepted_as_unprompted():
    prompt, post = _prompt(), _post()
    for rep in post:
        rep.update(set_id="set-2", set_had_prompt="false")
    result = review_response(prompt, post)
    assert result.status == "pending"
    assert result.improved is None
    assert "next_set_prompt_status_not_boolean" in result.reasons
