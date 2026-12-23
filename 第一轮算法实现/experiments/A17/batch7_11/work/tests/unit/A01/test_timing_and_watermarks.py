from __future__ import annotations

import copy
import json

import pytest

from smartmuscle.core import (
    WatermarkLedger,
    box_closed,
    coverage_right_ms,
    from_json,
    is_visible,
    map_device_time_us,
    to_json,
    validate_records,
)


BIG_US = "9007199254740993"


def test_coverage_right_is_n_samples_mapped_after_device_time_arithmetic(
    base_by_id
):
    stream = base_by_id["stream-emg-1"]
    clock = base_by_id["clock-emg-1"]
    # 5 samples at 500 Hz cover 10 ms.  Last sample is at 8 ms; receipt is not
    # the coverage convention and is deliberately supplied separately.
    assert coverage_right_ms(stream, clock, first_sample_index=0, sample_count=5) == 10.0
    first = coverage_right_ms(stream, clock, first_sample_index=0, sample_count=1)
    assert first == 2.0
    assert coverage_right_ms(stream, clock, first_sample_index=10, sample_count=5) == 30.0
    # The base fixture's 250 samples cover 500 ms, not the 498 ms last sample.
    assert base_by_id["cov-emg-1"]["coverage_right_ms"] == 500.0
    assert base_by_id["cov-emg-1"]["available_at_ms"] == 510.0
    # The coverage right edge may equal the exclusive end of the clock's
    # validity interval; one more sample may not.
    assert coverage_right_ms(stream, clock, first_sample_index=0, sample_count=15000) == 30000.0
    with pytest.raises(ValueError):
        coverage_right_ms(stream, clock, first_sample_index=0, sample_count=15001)


def test_affine_map_preserves_big_microseconds_and_clock_rollback_boundary(base_by_id):
    old = base_by_id["clock-emg-1"]
    new = base_by_id["clock-emg-2"]
    assert map_device_time_us(old, BIG_US) == 0.0
    assert map_device_time_us(old, str(int(BIG_US) + 1000)) == 1.0
    old_last_us = str(int(BIG_US) + 30_000_000)
    # old valid interval is half-open [0,30000) -> boundary sample is rejected.
    with pytest.raises(ValueError):
        map_device_time_us(old, old_last_us)
    # the new segment was opened exactly at the rollback boundary.
    assert new["valid_from_ms"] == 30000.0
    assert new["sequence"] == 1
    assert map_device_time_us(new, "9007199254741000") == 30000.0

    scaled = copy.deepcopy(old)
    scaled["rate"] = 1.0001
    scaled["valid_to_ms"] = 60000.0
    assert map_device_time_us(scaled, str(int(BIG_US) + 1000)) == pytest.approx(1.0001)


def test_visibility_and_box_closure_are_checked_on_the_session_timeline(base_by_id):
    wm = base_by_id["wm-path-base-1"]
    assert isinstance(wm["watermark_ms"], float)
    assert wm["watermark_ms"] == min(
        base_by_id[cid]["coverage_right_ms"] for cid in wm["coverage_ids"]
    )
    assert wm["available_at_ms"] == 510.0
    assert is_visible(wm, 510.0)
    assert not is_visible(wm, 509.999)
    assert box_closed(wm, 500.0, as_of_ms=510.0)
    assert not box_closed(wm, 501.0, as_of_ms=510.0)
    assert not box_closed(wm, 500.0, as_of_ms=509.999)
    assert not box_closed(wm, 500.0, as_of_ms=510.0, components_complete=False)
    # An entity definition has no available_at_ms and is not time gated.
    assert is_visible(base_by_id["sess-demo"], 0)


def test_watermark_event_boundary_visible_time_and_revision_time_serialize_separately(
    valid_by_id,
):
    # A split child has three distinct times and the parent link is independent.
    child = valid_by_id["rep-split-a"]
    assert (child["event_time_ms"], child["available_at_ms"], child["revision_time_ms"]) == (
        12700.0,
        16400.0,
        16500.0,
    )
    restored = from_json(to_json(child))
    assert restored["event_time_ms"] == 12700.0
    assert restored["available_at_ms"] == 16400.0
    assert restored["revision_time_ms"] == 16500.0
    assert restored["supersedes"] == ["rep-long-1"]
    # Coverage adds a fourth, distinct right-boundary time.
    cov = valid_by_id["cov-emg-1"]
    restored_cov = from_json(to_json(cov))
    assert restored_cov["coverage_right_ms"] == 500.0
    assert restored_cov["available_at_ms"] == 510.0
    assert restored_cov["revision_time_ms"] == 515.0
    assert restored_cov["coverage_right_ms"] < restored_cov["available_at_ms"] < restored_cov["revision_time_ms"]


def _coverage(base_by_id, template_id, new_id, sample_count, available, revision_time,
              *, continuity=None, clock=None, right_override=None):
    coverage = copy.deepcopy(base_by_id[template_id])
    coverage["id"] = new_id
    coverage["sample_count"] = sample_count
    coverage["available_at_ms"] = available
    coverage["revision_time_ms"] = revision_time
    if continuity is not None:
        coverage["continuity_id"] = continuity
    if clock is not None:
        coverage["clock_segment_id"] = clock
    if right_override is None:
        stream = base_by_id[coverage["stream_id"]]
        clock_record = base_by_id[coverage["clock_segment_id"]]
        coverage["coverage_right_ms"] = coverage_right_ms(
            stream,
            clock_record,
            first_sample_index=coverage["first_sample_index"],
            sample_count=sample_count,
        )
    else:
        coverage["coverage_right_ms"] = right_override
    coverage["source_ids"] = [coverage["stream_id"]]
    return coverage


def _watermark(base_by_id, new_id, coverage_records, *, available, revision_time,
               watermark_ms=None, session_id=None, path_id=None):
    wm = copy.deepcopy(base_by_id["wm-path-base-1"])
    wm["id"] = new_id
    wm["revision"] = 1
    if session_id is not None:
        wm["session_id"] = session_id
    if path_id is not None:
        wm["path_id"] = path_id
    wm["coverage_ids"] = [coverage["id"] for coverage in coverage_records]
    wm["required_stream_ids"] = sorted(coverage["stream_id"] for coverage in coverage_records)
    wm["source_ids"] = list(wm["coverage_ids"])
    wm["watermark_ms"] = (
        min(coverage["coverage_right_ms"] for coverage in coverage_records)
        if watermark_ms is None
        else watermark_ms
    )
    wm["available_at_ms"] = available
    wm["revision_time_ms"] = revision_time
    return wm


def _ledger_covers(valid_records):
    return [record for record in valid_records if record["record_type"] == "coverage_boundary"]


def test_watermark_ledger_duplicate_advance_rewind_and_session_switch(valid_records, base_by_id):
    ledger = WatermarkLedger(_ledger_covers(valid_records))
    initial = ledger.observe(base_by_id["wm-path-base-1"])
    assert initial.status == "initial" and initial.accepted and initial.state_changed
    assert initial.effective_watermark_ms == 500.0
    again = ledger.observe(copy.deepcopy(base_by_id["wm-path-base-1"]))
    assert again.status == "duplicate" and again.accepted and not again.state_changed
    assert again.effective_watermark_ms == 500.0

    # A different session with the same path token starts its own state.
    other = copy.deepcopy(base_by_id["wm-path-base-1"])
    other["id"] = "wm-other-session-1"
    other["session_id"] = "sess-other"
    other_result = ledger.observe(other)
    assert other_result.status == "initial" and other_result.accepted
    assert ledger.current("sess-demo", "activity_main")["watermark_ms"] == 500.0
    assert ledger.current("sess-other", "activity_main")["watermark_ms"] == 500.0

    cov_emg_2 = _coverage(base_by_id, "cov-emg-1", "cov-emg-2-step", 300, 620.0, 630.0)
    cov_imu_2 = _coverage(base_by_id, "cov-imu-1", "cov-imu-2-step", 60, 620.0, 630.0)
    ledger.register_coverage(cov_emg_2)
    ledger.register_coverage(cov_imu_2)
    advance = _watermark(
        base_by_id,
        "wm-advance-1",
        [cov_emg_2, cov_imu_2],
        available=620.0,
        revision_time=630.0,
    )
    assert advance["watermark_ms"] == 600.0
    advanced = ledger.observe(advance)
    assert advanced.status == "advance" and advanced.accepted and advanced.state_changed
    assert ledger.current("sess-demo", "activity_main")["watermark_ms"] == 600.0

    # Late/out-of-order insertion in the same continuity cannot pull the
    # watermark back, even with a later availability timestamp.
    cov_emg_lower = _coverage(base_by_id, "cov-emg-1", "cov-emg-lower", 275, 640.0, 650.0)
    cov_imu_lower = _coverage(base_by_id, "cov-imu-1", "cov-imu-lower", 55, 640.0, 650.0)
    ledger.register_coverage(cov_emg_lower)
    ledger.register_coverage(cov_imu_lower)
    late = _watermark(
        base_by_id,
        "wm-late-lower-1",
        [cov_emg_lower, cov_imu_lower],
        available=640.0,
        revision_time=650.0,
    )
    rewound = ledger.observe(late)
    assert rewound.status == "rewound" and not rewound.accepted and not rewound.state_changed
    assert ledger.current("sess-demo", "activity_main")["watermark_ms"] == 600.0

    same = _watermark(
        base_by_id,
        "wm-same-value-1",
        [cov_emg_2, cov_imu_2],
        available=640.0,
        revision_time=650.0,
    )
    unchanged = ledger.observe(same)
    assert unchanged.status == "unchanged" and unchanged.accepted and not unchanged.state_changed

    # Same id/revision with a changed payload must not be mistaken for a
    # duplicate.  It is rejected instead of overwriting the original.
    conflicting = copy.deepcopy(advance)
    conflicting["note"] = "changed after delivery"
    conflict = ledger.observe(conflicting)
    assert conflict.status == "duplicate_conflict" and not conflict.accepted

    snapshot_json = json.dumps(ledger.snapshot(), ensure_ascii=False)
    assert "sess-other" in snapshot_json
    assert ledger.current("sess-demo", "activity_main")["last_record_id"] == "wm-advance-1"
    assert ledger.current("sess-other", "activity_main")["last_record_id"] == "wm-other-session-1"


def test_watermark_ledger_reset_after_discontinuity_and_no_segment_revival(valid_records, base_by_id):
    ledger = WatermarkLedger(_ledger_covers(valid_records))
    assert ledger.observe(base_by_id["wm-path-base-1"]).status == "initial"
    cov_emg_2 = _coverage(base_by_id, "cov-emg-1", "cov-emg-2-step", 300, 620.0, 630.0)
    cov_imu_2 = _coverage(base_by_id, "cov-imu-1", "cov-imu-2-step", 60, 620.0, 630.0)
    ledger.register_coverage(cov_emg_2)
    ledger.register_coverage(cov_imu_2)
    assert ledger.observe(
        _watermark(base_by_id, "wm-advance-1", [cov_emg_2, cov_imu_2], available=620.0, revision_time=630.0)
    ).status == "advance"

    # New continuity ids mean a new signature (a new monotone epoch).  The
    # first watermark of that epoch may be numerically lower than the old one.
    cov_emg_new = _coverage(
        base_by_id, "cov-emg-1", "cov-emg-after-gap", 25, 800.0, 810.0,
        continuity="cont-emg-2", right_override=50.0,
    )
    cov_imu_new = _coverage(
        base_by_id, "cov-imu-1", "cov-imu-after-gap", 5, 800.0, 810.0,
        continuity="cont-imu-2", right_override=50.0,
    )
    ledger.register_coverage(cov_emg_new)
    ledger.register_coverage(cov_imu_new)
    reset_wm = _watermark(
        base_by_id, "wm-after-gap-1", [cov_emg_new, cov_imu_new],
        available=800.0, revision_time=810.0,
    )
    reset = ledger.observe(reset_wm)
    assert reset.status == "new_segment" and reset.accepted and reset.state_changed
    assert reset.effective_watermark_ms == 50.0
    assert ledger.current("sess-demo", "activity_main")["watermark_ms"] == 50.0

    # In the new continuity the same no-rewind rule applies.
    cov_emg_new_lower = _coverage(
        base_by_id, "cov-emg-1", "cov-emg-after-gap-lower", 20, 820.0, 830.0,
        continuity="cont-emg-2", right_override=40.0,
    )
    cov_imu_new_lower = _coverage(
        base_by_id, "cov-imu-1", "cov-imu-after-gap-lower", 4, 820.0, 830.0,
        continuity="cont-imu-2", right_override=40.0,
    )
    ledger.register_coverage(cov_emg_new_lower)
    ledger.register_coverage(cov_imu_new_lower)
    lower_new = _watermark(
        base_by_id, "wm-after-gap-lower", [cov_emg_new_lower, cov_imu_new_lower],
        available=820.0, revision_time=830.0, watermark_ms=40.0,
    )
    assert ledger.observe(lower_new).status == "rewound"

    # Returning to the old continuity signature is rejected as stale.
    old_again = _watermark(
        base_by_id, "wm-old-segment-again", [cov_emg_2, cov_imu_2],
        available=850.0, revision_time=860.0,
    )
    stale = ledger.observe(old_again)
    assert stale.status == "stale_segment" and not stale.accepted
    assert ledger.current("sess-demo", "activity_main")["watermark_ms"] == 50.0

    snap = ledger.snapshot()
    state = snap["sessions"]["sess-demo"]["activity_main"]
    assert state["watermark_ms"] == 50.0
    assert state["closed_signatures"]


def test_watermark_ledger_accepts_new_clock_segment_but_never_reopens_old_one(
    valid_records, base_by_id
):
    ledger = WatermarkLedger(_ledger_covers(valid_records))
    assert ledger.observe(base_by_id["wm-path-base-1"]).status == "initial"
    # A new clock segment is a new signature: the path can establish a fresh
    # waterline even if its numeric value is lower.  (The full collection
    # validator separately checks that the matching stream/clock record is
    # real; the ledger is the local monotonicity gate only.)
    cov_emg_new = _coverage(
        base_by_id, "cov-emg-1", "cov-emg-after-clock", 25, 900.0, 910.0,
        clock="clock-emg-2", continuity="cont-emg-after-clock", right_override=25.0,
    )
    ledger.register_coverage(cov_emg_new)
    wm_after_clock = _watermark(
        base_by_id, "wm-after-clock-1", [cov_emg_new, base_by_id["cov-imu-1"]],
        available=900.0, revision_time=910.0,
    )
    result = ledger.observe(wm_after_clock)
    assert result.status == "new_segment" and result.accepted
    assert result.effective_watermark_ms == 25.0
    # The old clock/continuity signature may not be revived by a late packet.
    revived = _watermark(
        base_by_id, "wm-revive-old-clock", [base_by_id["cov-emg-1"], base_by_id["cov-imu-1"]],
        available=920.0, revision_time=930.0,
    )
    stale = ledger.observe(revived)
    assert stale.status == "stale_segment" and not stale.accepted


def test_watermark_ledger_rejects_stale_visibility_and_invalid_records(valid_records, base_by_id):
    ledger = WatermarkLedger(_ledger_covers(valid_records))
    assert ledger.observe(base_by_id["wm-path-base-1"]).status == "initial"
    # An otherwise higher snapshot cannot become visible in the past.
    early = copy.deepcopy(base_by_id["wm-path-base-1"])
    early["id"] = "wm-early-visibility"
    early["available_at_ms"] = 505.0
    early["revision_time_ms"] = 515.0
    result = ledger.observe(early)
    assert result.status == "stale_visibility" and not result.accepted

    bad = copy.deepcopy(base_by_id["wm-path-base-1"])
    bad.pop("watermark_ms")
    invalid = ledger.observe(bad)
    assert invalid.status == "invalid"
    assert invalid.violations


def test_validate_records_enforces_revision_increase_and_conflict_rules(base_records, base_by_id):
    revised = copy.deepcopy(base_by_id["metric-count-set"])
    revised["revision"] = 2
    revised["revision_time_ms"] = 9000.0
    revised["value"] = 2
    ok = validate_records(base_records + [revised], require_sources=True)
    assert ok.valid, [e.to_dict() for e in ok.errors[:4]]

    early_revision = copy.deepcopy(revised)
    early_revision["revision_time_ms"] = 7250.0  # not after old revision 7250
    early_revision["available_at_ms"] = 7200.0
    bad = validate_records(base_records + [early_revision])
    assert "REVISION_ORDER" in {e.code for e in bad.errors}

    duplicate_conflict = copy.deepcopy(revised)
    duplicate_conflict["value"] = 999
    bad2 = validate_records(base_records + [revised, duplicate_conflict])
    assert "REVISION_CONFLICT" in {e.code for e in bad2.errors}
