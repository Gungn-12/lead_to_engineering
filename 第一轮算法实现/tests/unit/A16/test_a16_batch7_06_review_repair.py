"""batch7_06 A16 repair: status revocation and session-scoped prompt facts."""

from __future__ import annotations

import pytest

from a16_helpers import make_review_rep
from smartmuscle.coaching import review_response
from test_a16_batch7_04_review_repair import _next_set_reps
from test_a16_review import _prompt


def _add_other_session_revision(reps, *, other_session: str = "sess-other"):
    reps[0]["revision"] = 1
    return reps + [
        dict(
            reps[0],
            revision=2,
            event_version="rep-21@2",
            session_id=other_session,
            prompted=False,
            set_had_prompt=False,
        )
    ]


def test_withdrawn_or_cancelled_cannot_fill_the_two_post_window_reps():
    for status in ("withdrawn", "cancelled"):
        reps = _next_set_reps(valid=True, prompted=True)[:2]
        reps[0]["status"] = status
        result = review_response(_prompt(), reps)
        assert result.improved is not True
        assert result.status == "pending"
        assert "rep-21" not in result.post_window["rep_ids"]
        assert "insufficient_followup_valid_reps" in result.reasons


def test_retracted_and_superseded_are_also_ignored_for_measurement():
    for status in ("retracted", "superseded"):
        reps = _next_set_reps(valid=True, prompted=True)[:2]
        reps[0]["status"] = status
        result = review_response(_prompt(), reps)
        assert result.improved is not True
        assert result.status == "pending"
        assert "rep-21" not in result.post_window["rep_ids"]

    reps = _next_set_reps(valid=True, prompted=True)[:2]
    reps[0]["superseded"] = True
    result = review_response(_prompt(), reps)
    assert result.improved is not True
    assert "rep-21" not in result.post_window["rep_ids"]


def test_confirmed_prompted_control_is_still_rejected_and_valid_false_keeps_prompt_fact():
    reps = _next_set_reps(valid=True, prompted=True)[:2]
    confirmed = review_response(_prompt(), reps)
    assert confirmed.status == "not_eligible_next_set_prompted"
    assert confirmed.improved is None

    invalid = _next_set_reps(valid=False, prompted=True)
    result = review_response(_prompt(), invalid)
    assert result.status == "not_eligible_next_set_prompted"
    assert result.improved is None


def test_other_session_same_rep_id_revision_cannot_erase_target_prompt_fact():
    for reversed_input in (False, True):
        reps = _add_other_session_revision(_next_set_reps())
        ordered = list(reversed(reps)) if reversed_input else reps
        result = review_response(_prompt(), ordered)
        assert result.status == "not_eligible_next_set_prompted"
        assert result.improved is None
        assert "next_set_had_prompt" in result.reasons


def test_other_session_valid_same_rep_id_does_not_enable_improvement():
    reps = _next_set_reps()
    reps[0]["revision"] = 1
    other = dict(
        reps[0],
        revision=2,
        event_version="rep-21@2",
        session_id="sess-other",
        prompted=False,
        set_had_prompt=False,
        valid=True,
    )
    result = review_response(_prompt(), reps + [other])
    assert result.improved is not True
    assert result.status not in {"next_set_maintenance_observed"}


def test_same_session_new_revision_can_update_prompt_fact():
    for reversed_input in (False, True):
        reps = _add_other_session_revision(_next_set_reps(), other_session="sess-1")
        ordered = list(reversed(reps)) if reversed_input else reps
        result = review_response(_prompt(), ordered)
        assert result.status == "next_set_maintenance_observed"
        assert result.improved is True


def test_missing_session_in_target_group_cannot_prove_unprompted():
    for reversed_input in (False, True):
        reps = _next_set_reps()
        reps[0].pop("session_id")
        ordered = list(reversed(reps)) if reversed_input else reps
        result = review_response(_prompt(), ordered)
        assert result.improved is not True
        assert result.status == "pending"
        assert "source_session_missing" in result.reasons


def test_missing_prompt_session_is_conservatively_pending():
    prompt = _prompt()
    prompt.pop("session_id")
    result = review_response(prompt, _next_set_reps(valid=True, prompted=False))
    assert result.improved is not True
    assert result.status == "pending"
    assert "prompt_session_missing" in result.reasons


def test_unrelated_records_do_not_pollute_target_session_group():
    reps = _next_set_reps(valid=True, prompted=False)
    unrelated = make_review_rep(
        "rep-25",
        forward=25.0,
        set_id="set-1",
        session_id="sess-other",
        prompted=True,
        valid=False,
    )
    result = review_response(_prompt(), reps + [unrelated])
    assert result.status == "next_set_maintenance_observed"
    assert result.improved is True


def test_same_session_same_set_same_id_different_revision_still_uses_latest():
    reps = _next_set_reps(valid=False, prompted=True)
    reps[0]["revision"] = 1
    newer = dict(
        reps[0],
        revision=2,
        event_version="rep-21@2",
        prompted=False,
        set_had_prompt=False,
    )
    result = review_response(_prompt(), reps + [newer])
    assert result.status == "next_set_maintenance_observed"
    assert result.improved is True


@pytest.mark.parametrize("flag", ["true", 0, 1])
def test_non_boolean_prompt_state_remains_pending_after_session_isolation(flag):
    reps = _next_set_reps(valid=False, prompted=False)
    reps[0]["prompted"] = flag
    reps[0]["set_had_prompt"] = flag
    result = review_response(_prompt(), reps)
    assert result.improved is None
    assert result.status == "pending"
    assert "next_set_prompt_status_not_boolean" in result.reasons


def test_missing_prompt_state_remains_pending_after_session_isolation():
    reps = _next_set_reps(valid=False, prompted=False)
    reps[0]["prompted"] = None
    reps[0]["set_had_prompt"] = None
    result = review_response(_prompt(), reps)
    assert result.improved is None
    assert result.status == "pending"
    assert "next_set_prompt_status_unknown" in result.reasons
