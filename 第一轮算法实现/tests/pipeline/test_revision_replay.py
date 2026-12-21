"""A00-02: mixed-run split notices, supersession, invalidation and fresh replay.

These are substitute A09 notices.  They verify scheduler bookkeeping and the
append-only prompt boundary; they do not validate any real split algorithm.
"""

from __future__ import annotations

from typing import Any

import pytest

from smartmuscle.pipeline import (
    RevisionOrderError,
    TimeScale,
    UnknownRepetitionError,
    build_pipeline,
)
from tests.pipeline.fakes import RecordingModule, make_spec


def _summary_responder(message, context):
    return [
        {
            "kind": "summary",
            "set_id": message["set_id"],
            "active": [
                {
                    "rep_id": record.rep_id,
                    "start_ms": record.start_ms,
                    "end_ms": record.end_ms,
                }
                for record in context.active_repetitions
            ],
        }
    ]


def _summary_pipeline():
    module = RecordingModule(
        make_spec("fake.summary", ["summary.review"], time_scales=[TimeScale.T4]),
        responder=_summary_responder,
    )
    return build_pipeline({}, [module.binding()]), module


def _notice(
    notice_id: str,
    *,
    revision: int,
    replaces: list[str],
    creates: list[dict[str, Any]],
) -> dict[str, Any]:
    return {
        "notice_id": notice_id,
        "session_id": "sess-1",
        "set_id": "set-1",
        "revision": revision,
        "replaces": replaces,
        "creates": creates,
    }


def _rep(rep_id: str, start_ms: float, end_ms: float) -> dict[str, Any]:
    return {
        "rep_id": rep_id,
        "start_ms": start_ms,
        "end_ms": end_ms,
        "source_ids": ["emg-1", "imu-1"],
    }


def test_merge_then_two_split_submissions_equals_fresh_replay_without_new_prompts() -> None:
    pipeline, summary_module = _summary_pipeline()
    pipeline.append_prompt(
        {"prompt_id": "p-1", "rep_id": "merged", "text": "keep this history", "revision": 0}
    )
    prompts_before = pipeline.prompt_log()

    # Initial merged action, revision 0.
    initial = pipeline.apply_revision(
        _notice(
            "n-0",
            revision=0,
            replaces=[],
            creates=[_rep("merged", 1000.0, 2500.0)],
        )
    )
    assert initial.status == "applied"
    assert [record.rep_id for record in pipeline.repetition_view("set-1")] == ["merged"]
    initial_replay = pipeline.recompute_repetition("merged", 0)
    assert initial_replay.status == "processed"
    assert len(initial_replay.outputs[0]["active"]) == 1

    # A derived summary and an unrelated cache row; only the summary depends on set-1.
    pipeline.cache_derived(
        "summary:set-1", ["set:set-1", "merged"], initial_replay.outputs[0]
    )
    pipeline.cache_derived("other:set-2", ["set:set-2"], {"keep": True})
    assert set(pipeline.derived_keys()) == {"summary:set-1", "other:set-2"}

    # First split submission: merged -> left + right.
    first_split = pipeline.apply_revision(
        _notice(
            "n-1",
            revision=1,
            replaces=["merged"],
            creates=[_rep("left", 1000.0, 1500.0), _rep("right", 1800.0, 2500.0)],
        )
    )
    assert first_split.status == "applied"
    assert first_split.earliest_affected_ms == 1000.0
    assert first_split.invalidated == ("summary:set-1",)
    assert pipeline.has_derived("other:set-2")
    assert pipeline.repetition("merged").active is False
    leaves = pipeline.repetition_view("set-1")
    assert [record.rep_id for record in leaves] == ["left", "right"]
    assert pipeline.repetition("merged").replaced_by == ("left", "right")
    assert pipeline.prompt_log() == prompts_before

    # Replay after the accepted split sees the clean two-leaf view, not merged.
    first_replay = pipeline.recompute_repetition("merged", 1)
    assert first_replay.status == "processed"
    first_summary = first_replay.outputs[0]
    assert [item["rep_id"] for item in first_summary["active"]] == ["left", "right"]
    pipeline.cache_derived("summary:set-1", ["set:set-1"], first_summary)

    # Redelivery of the same notice is idempotent and does not invalidate again.
    duplicate = pipeline.apply_revision(
        _notice(
            "n-1",
            revision=1,
            replaces=["merged"],
            creates=[_rep("left", 1000.0, 1500.0), _rep("right", 1800.0, 2500.0)],
        )
    )
    assert duplicate.status == "duplicate"
    assert duplicate.invalidated == ()
    assert pipeline.has_derived("summary:set-1")
    assert [r.rep_id for r in pipeline.repetition_view("set-1")] == ["left", "right"]
    assert pipeline.prompt_log() == prompts_before

    # A late, older notice is stale and cannot roll the revision view back.
    late = pipeline.apply_revision(
        _notice(
            "n-late",
            revision=0,
            replaces=[],
            creates=[_rep("stale-child", 1.0, 2.0)],
        )
    )
    assert late.status == "stale"
    assert late.invalidated == ()
    assert pipeline.has_derived("summary:set-1")
    assert [r.rep_id for r in pipeline.repetition_view("set-1")] == ["left", "right"]

    # Second split/correction submission: replace both old leaves with two final
    # leaves.  The count stays two, but both old children become superseded.
    pipeline.cache_derived("leaf:left", ["left"], {"obsolete": True})
    second_split = pipeline.apply_revision(
        _notice(
            "n-2",
            revision=2,
            replaces=["left", "right"],
            creates=[
                _rep("final-left", 1000.0, 1550.0),
                _rep("final-right", 1750.0, 2500.0),
            ],
        )
    )
    assert second_split.status == "applied"
    assert second_split.earliest_affected_ms == 1000.0
    assert second_split.invalidated == ("leaf:left", "summary:set-1")
    assert pipeline.has_derived("other:set-2")
    assert [r.rep_id for r in pipeline.repetition_view("set-1")] == [
        "final-left",
        "final-right",
    ]
    assert all(not pipeline.repetition(old).active for old in ("merged", "left", "right"))
    assert pipeline.prompt_log() == prompts_before

    final_replay = pipeline.recompute_repetition("merged", 2)
    assert final_replay.status == "processed"
    final_summary = final_replay.outputs[0]
    assert [item["rep_id"] for item in final_summary["active"]] == [
        "final-left",
        "final-right",
    ]
    assert len(final_summary["active"]) == 2
    assert pipeline.prompt_log() == prompts_before

    # Duplicate/stale recompute requests are explicit no-ops.
    calls_before = summary_module.count
    assert pipeline.recompute_repetition("merged", 2).status == "duplicate_recompute"
    assert pipeline.recompute_repetition("merged", 1).status == "stale"
    assert summary_module.count == calls_before
    assert pipeline.prompt_log() == prompts_before

    # Fresh replay: a new pipeline starts from only the final two leaf notices.
    fresh, fresh_module = _summary_pipeline()
    fresh.append_prompt({"prompt_id": "fresh-only"})
    fresh_initial = fresh.apply_revision(
        _notice(
            "fresh-n-0",
            revision=0,
            replaces=[],
            creates=[
                _rep("final-left", 1000.0, 1550.0),
                _rep("final-right", 1750.0, 2500.0),
            ],
        )
    )
    assert fresh_initial.status == "applied"
    fresh_replay = fresh.recompute_repetition("final-left", 0)
    assert fresh_replay.status == "processed"
    assert fresh_replay.outputs[0] == final_summary
    assert fresh_module.count == 1

    # The incremental run did not add any prompt during either split/replay.
    assert pipeline.prompt_count() == 1
    assert pipeline.prompt_log() == (
        {"prompt_id": "p-1", "rep_id": "merged", "text": "keep this history", "revision": 0},
    )


def test_future_revision_is_rejected_and_unknown_rep_is_explicit() -> None:
    pipeline, _ = _summary_pipeline()
    pipeline.apply_revision(
        _notice(
            "gap-0",
            revision=0,
            replaces=[],
            creates=[_rep("a", 0.0, 100.0)],
        )
    )
    with pytest.raises(RevisionOrderError, match="expected revision 1"):
        pipeline.apply_revision(
            _notice(
                "gap-2",
                revision=2,
                replaces=["a"],
                creates=[_rep("b", 0.0, 100.0)],
            )
        )
    with pytest.raises(UnknownRepetitionError):
        pipeline.recompute_repetition("does-not-exist", 0)
    with pytest.raises(RevisionOrderError, match="ahead"):
        pipeline.recompute_repetition("a", 1)

