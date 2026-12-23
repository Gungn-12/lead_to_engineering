from __future__ import annotations

import pytest
import numpy as np

from smartmuscle.core import validate_record
from smartmuscle.emg_quality import (
    RawRecording,
    RepWindow,
    assess_rep,
    result_to_evidence_record,
    to_quality_flag_record,
)
from tests.unit.A05._helpers import fixed_model
from tests.unit.A05.test_causal import _rest_prefix, _two_artifact_chunks


def test_rep_hit_and_t1_hit_adapt_to_schema_valid_quality_flags_and_evidence():
    emp = np.arange(120, dtype=float) * 2.0
    emg = 50.0 * np.sin(2.0 * np.pi * 10.0 * emp / 1000.0) + 5.0
    accel = np.zeros((21, 3), dtype=float)
    accel[:, 0] = np.arange(21, dtype=float) * 0.25
    flex = 100.0 + 2.0 * np.arange(11, dtype=float)
    raw = RawRecording(emg_uv=emg, accel_m_s2=accel, flex_adc=flex)
    rep = RepWindow(0.0, 200.0, rep_id="rep-17")
    hit = assess_rep(raw, rep, fixed_model(0.75, feature_set=9))
    flag = to_quality_flag_record(
        hit, record_id="A05-QF-rep-17", revision=1, source_ids=["emg-1"],
        event_time_ms=0.0, available_at_ms=200.0, revision_time_ms=200.0,
    )
    assert flag is not None and validate_record(flag).valid
    assert flag["record_type"] == "quality_flag" and flag["status"] == "active"
    assert flag["affected_ids"] == ["rep-17"]
    assert flag["metric_keys"] == ["emg.local.*", "emg.cross_modal.*"]
    assert 0.0 <= flag["quality"] <= 1.0
    ev = result_to_evidence_record(
        hit, record_id="A05-EV-rep-17", revision=1, source_ids=["emg-1"],
        event_time_ms=0.0, available_at_ms=200.0, revision_time_ms=200.0,
    )
    assert validate_record(ev).valid and ev["kind"] == "emg_quality_rep_assessment"
    assert ev["payload"]["result"]["probability"] == pytest.approx(0.75)

    clean = assess_rep(raw, rep, fixed_model(0.2, feature_set=9))
    assert to_quality_flag_record(
        clean, record_id="A05-QF-clean", revision=1, source_ids=["emg-1"],
        event_time_ms=0.0, available_at_ms=200.0,
    ) is None

    state, _, _, _, seq0, t0 = _rest_prefix()
    stream_hit = _two_artifact_chunks(state, seq0, t0)[1]
    assert stream_hit.status == "suspected"
    stream_flag = to_quality_flag_record(
        stream_hit, record_id="A05-QF-stream-hit", revision=1, source_ids=["emg-1"],
        affected_ids=["session-sess-1"], event_time_ms=1600.0, available_at_ms=1600.0,
        revision_time_ms=1600.0,
    )
    assert stream_flag is not None and validate_record(stream_flag).valid
    assert stream_flag["status"] == "active"
    assert stream_flag["affected_ids"] == ["session-sess-1"]
    stream_ev = result_to_evidence_record(
        stream_hit, record_id="A05-EV-stream-hit", revision=1, source_ids=["emg-1"],
        event_time_ms=1600.0, available_at_ms=1600.0,
    )
    assert validate_record(stream_ev).valid and stream_ev["kind"] == "emg_quality_t1_screen"
    assert stream_ev["interval"] == {"start_ms": 1400.0, "end_ms": 1600.0}


def test_unavailable_evidence_is_valid_and_no_quality_flag_is_invented():
    raw = RawRecording(emg_uv=np.zeros(99), flex_adc=None)
    unavailable = assess_rep(raw, RepWindow(0.0, 200.0, rep_id="bad"), fixed_model(0.75, feature_set=9))
    assert unavailable.status == "unavailable"
    assert to_quality_flag_record(
        unavailable, record_id="A05-QF-none", revision=1, source_ids=["emg-1"],
        event_time_ms=0.0, available_at_ms=200.0,
    ) is None
    ev = result_to_evidence_record(
        unavailable, record_id="A05-EV-bad", revision=1, source_ids=["emg-1"],
        event_time_ms=0.0, available_at_ms=200.0,
    )
    assert validate_record(ev).valid and ev["status"] == "unavailable"
    assert "quality" not in ev
    with pytest.raises(ValueError):
        result_to_evidence_record(
            unavailable, record_id="bad", revision=1, source_ids=[], event_time_ms=0.0,
            available_at_ms=200.0,
        )
