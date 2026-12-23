"""A17 batch7_03 phase 1 · A17.1 A17.2 A17.3a A17.3b A17.4 stream regressions."""
from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
D = E / "experiments/A17/repair3"


def j(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def test_before_stream_output_equals_the_codex_review_baseline():
    before = j(D / "before/stream_node_before.json")
    review = j(E / "reports/codex_review/batch7_03/stream.json")
    assert before == review
    assert before["reordered"]["deliveredCandidates"][0]["end_ms"] == 6200
    assert before["flex50"]["stats"]["boxes"] == 78
    assert before["flex72"]["final"]["watermark_ms"] is None
    assert before["lost54"]["deliveredCandidates"] == []
    assert before["falseString"]["mode"] == "emg_imu_flex"


def test_after_stream_closes_A17_1_to_4():
    s = j(D / "after/stream_node_after.json")
    ev = lambda x: [(c["start_ms"], c["end_ms"], c["status"]) for c in s[x]["deliveredCandidates"]]
    assert ev("ordered") == ev("reordered") == [(5000, 5100, "interrupted")]
    assert s["reordered"]["stats"]["boxes"] == s["ordered"]["stats"]["boxes"] == 52
    for name in ("flex50", "flex72"):
        assert s[name]["stats"]["boxes"] == 75
        assert s[name]["repeatedBoxes"] == []
        assert s[name]["final"]["watermark_ms"] == 7500
        assert ev(name) == ev("normal")
    assert s["lost54"]["stats"]["candidates"] == len(s["lost54"]["deliveredCandidates"]) == 1
    assert s["activeEnd"]["final"]["complete"] is False
    assert s["activeEnd"]["repeat"]["complete"] is False
    assert s["falseString"]["mode"] == s["falseBoolean"]["mode"] == "emg_imu"


def test_after_verify_has_no_A17_failures():
    v = j(D / "after/verify_after.json")
    for k in ("A17.1", "A17.2", "A17.3a", "A17.3b", "A17.4"):
        assert v["checks"][k] is True, k
