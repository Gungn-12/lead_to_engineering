"""Batch-7.02 phase-1 A16 repair: P2a/P2b/P2c from edge.py / edge.json."""

from __future__ import annotations

import copy

from smartmuscle.coaching import review_response
from test_a16_review import _post, _prompt


def test_p2a_missing_prompt_set_id_cannot_relabel_prompted_cross_set_as_same_set():
    prompt, post = _prompt(), _post()
    for rep in post:
        rep.update(set_id="set-2", prompted=True)
    normal = review_response(prompt, post)
    assert normal.status == "not_eligible_next_set_prompted"
    assert normal.improved is None

    prompt.pop("set_id")
    missing = review_response(prompt, post)
    assert missing.status == "pending"
    assert missing.improved is None
    assert "prompt_set_missing" in missing.reasons
    assert "review_window_evidence_missing" in missing.reasons


def test_p2a_missing_prompt_set_identity_is_pending_even_without_cross_set_claims():
    prompt, post = _prompt(), _post()
    prompt["set_id"] = ""
    result = review_response(prompt, post)
    assert result.status == "pending"
    assert result.improved is None
    assert "prompt_set_missing" in result.reasons


def test_p2b_conflicting_same_version_records_are_rejected_in_either_order():
    prompt, post = _prompt(), _post()
    positive = review_response(prompt, post)
    assert positive.improved is True

    bad = copy.deepcopy(post[0])
    bad["metrics"]["upper_arm_forward_deg"]["value"] = 42.0

    conflict_first = review_response(prompt, [bad] + post)
    conflict_last = review_response(prompt, post + [bad])
    for result in (conflict_first, conflict_last):
        assert result.status == "not_comparable"
        assert result.improved is None
        assert "conflicting_same_version_records_in_post_window" in result.reasons
        assert result.changes["target_deviation_delta"] is None

    assert conflict_first.status == conflict_last.status
    assert conflict_first.reasons == conflict_last.reasons
    # Different evidence content must not share the positive review id.
    assert conflict_first.review_id != conflict_last.review_id
    assert conflict_first.review_id != positive.review_id
    assert conflict_last.review_id != positive.review_id


def test_p2b_conflicting_same_version_records_in_pre_window_are_rejected():
    prompt, post = _prompt(), _post()
    bad = copy.deepcopy(prompt["pre_reps"][0])
    bad["metrics"]["upper_arm_forward_deg"]["value"] = 42.0
    prompt["pre_reps"] = [bad] + prompt["pre_reps"]
    result = review_response(prompt, post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "conflicting_same_version_records_in_pre_window" in result.reasons


def test_p2b_copied_post_rep_with_renamed_ids_but_shared_evidence_ids_is_rejected():
    prompt, post = _prompt(), _post()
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


def test_p2b_evidence_id_reused_between_pre_and_post_is_rejected():
    prompt, post = _prompt(), _post()
    shared = prompt["pre_reps"][0]["metrics"]["upper_arm_forward_deg"]["evidence_id"]
    post[0]["metrics"]["upper_arm_forward_deg"]["evidence_id"] = shared
    result = review_response(prompt, post)
    assert result.status == "not_comparable"
    assert result.improved is None
    assert "pre_post_evidence_overlap" in result.reasons


def test_p2c_stale_condition_key_cannot_validate_old_mdc_after_load_change():
    prompt, post = _prompt(), _post()
    for rep in [prompt] + list(prompt["pre_reps"]) + list(post):
        rep["conditions"]["load_kg"] = 99.0
    result = review_response(prompt, post)
    assert result.status == "observed_change_only"
    assert result.improved is None
    assert result.mdc_valid is False
    assert "mdc_condition_mismatch" in result.reasons
    assert "prompt_condition_key_mismatch" in result.reasons
    # observed delta is still shown; it must not be accepted as improvement.
    assert result.changes["target_deviation_delta"] == 6.0


def test_p2c_valid_positive_mdc_after_condition_key_rebuild_still_passes():
    prompt, post = _prompt(), _post()
    result = review_response(prompt, post)
    assert result.status == "short_term_improvement_observed"
    assert result.improved is True
    assert result.mdc_valid is True
    assert result.reasons == ()
    assert result.changes["target_deviation_delta"] == 6.0


def test_p2c_fresh_mdc_for_new_condition_is_required_before_claiming_improvement():
    from a16_helpers import make_mdc

    prompt, post = _prompt(), _post()
    for rep in [prompt] + list(prompt["pre_reps"]) + list(post):
        rep["conditions"]["load_kg"] = 99.0
    # Rebuild the condition key and a new MDC sourced for the new load.
    from smartmuscle.coaching import build_context_key, load_config

    condition_key = build_context_key(prompt["conditions"], load_config().required_condition_keys("standard"))
    prompt["condition_key"] = condition_key
    prompt["mdc"] = make_mdc(4.0, condition_key=condition_key)
    result = review_response(prompt, post)
    assert result.status == "short_term_improvement_observed"
    assert result.improved is True
    assert result.mdc_valid is True


def test_original_positive_and_negative_review_controls_are_preserved():
    assert review_response(_prompt(), _post()).improved is True
    equal = review_response(_prompt(), _post(forward=27.0))
    assert equal.status == "not_confirmed" and "delta_not_above_mdc" in equal.reasons
    lean = review_response(_prompt(), _post(forward=25.0, lean=20.0))
    assert lean.status == "not_confirmed" and "lean_back_increased" in lean.reasons
    rom = review_response(_prompt(), _post(forward=25.0, rom=70.0))
    assert rom.status == "not_confirmed" and "rom_shrunk" in rom.reasons
    duplicate = review_response(_prompt(), [_post()[0]])
    assert duplicate.status == "pending"
