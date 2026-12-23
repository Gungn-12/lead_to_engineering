"""A17 batch7_04 · Standards 1-2: per-channel continuity and optional FLEX snapshot."""
from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
D = E / "experiments/A17/batch7_04"


def j(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def test_before_stream_equals_review_mixed_stream_baseline():
    before = j(D / "before/stream_node_before.json")
    review = j(E / "reports/codex_review/batch7_04/mixed_stream.json")
    assert before == review
    assert before["emgGapOrdered"]["watermark"] == 1900
    assert before["emgGapReversed"]["watermark"] is None
    assert before["flexReset"]["detector"]["flex"] == 200


def test_after_stream_closes_A17_required_and_flex_snapshot():
    s = j(D / "after/stream_node_after.json")
    assert s["emgGapOrdered"]["watermark"] == 1900
    assert s["emgGapReversed"]["watermark"] == 1900
    assert s["emgGapOrdered"]["boxes"] == s["emgGapReversed"]["boxes"]
    assert [i for i, st, _ in s["emgGapReversed"]["boxes"] if st == "warmup"][-3:] == [6, 17, 18]
    assert s["emgGapOrdered"]["gaps"] == s["emgGapReversed"]["gaps"] == 1
    assert s["flexReset"]["ingest"]["flex"] == 100
    assert s["flexReset"]["detector"]["flex"] == 100
    assert s["flexReset"]["watermark"] == 300
    assert s["flexReset"]["detector"]["emg"] == 300
    assert s["flexReset"]["detector"]["imu"] == 300


def test_verify_04_A17_ok_diagnostic_true_and_no_A17_failure():
    v = j(D / "after/verify_after.json")
    assert v["checks"]["A17.required"] is True
    assert v["diagnostic_flex_coverage_matches"] is True
    assert not [x for x in v["failed"] if x.startswith("A17")]
