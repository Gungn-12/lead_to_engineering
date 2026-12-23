"""A17 batch7_02 phase 1 · S3a/S3b/S4a/S4b/S4c edge regressions."""
from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
D = E / "experiments/A17/repair2"


def j(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def test_before_edge_output_is_the_codex_review_baseline_exactly():
    before = j(D / "before/edge_node_before.json")
    review = j(E / "reports/codex_review/batch7_02/edge_node.json")
    assert before == review
    assert before["switchNegative"]["stats"]["boxes"] == 1
    assert before["switchSame"]["stats"]["boxes"] == 1
    assert before["missingPolarity"]["mode"] == "emg_imu_flex"
    assert before["reordered"]["closure"]["closed"] is True
    assert before["gapAtEnd"]["detector_ms"] == 100
    assert before["gapAtEnd"]["final_pending"] is None
    assert before["offsetGap"]["gaps"] == [["emg", 100, 200], ["imu", 100, 200], ["flex", 100, 200]]


def test_after_edge_output_closes_S3a_S3b_S4a_S4b_S4c():
    after = j(D / "after/edge_node_after.json")
    # S3a
    assert after["switchNegative"]["stats"]["boxes"] == 75
    assert after["switchNegative"]["detector_ms"] == 7500
    assert after["switchNegative"].get("first_diag") is None
    assert after["switchSame"]["stats"]["boxes"] == 75
    assert after["switchSame"]["detector_ms"] == 7500
    # S3b
    assert after["missingPolarity"]["code"] == "A17_FLEX_POLARITY_REQUIRED"
    assert after["missingAtStart"]["code"] == "A17_FLEX_POLARITY_REQUIRED"
    # S4a
    assert after["ordered"]["closure"]["closed"] is False
    assert after["reordered"]["closure"]["closed"] is False
    assert after["reordered"]["closure"]["reason"] == "residual_box"
    # S4b
    assert after["gapAtEnd"]["detector_ms"] == 300
    assert after["gapAtEnd"]["stats"]["boxes"] == 2
    assert after["gapAtEnd"]["stats"]["acceptedSteps"] == 2
    # S4c
    assert after["offsetGap"]["gaps"] == [["emg", 1100, 1200], ["imu", 1100, 1200], ["flex", 1100, 1200]]


def test_after_edge_preserves_normal_and_negative_start_baseline():
    after = j(D / "after/edge_node_after.json")
    assert after["normal"]["stats"]["boxes"] == 75
    assert after["normal"]["stats"]["candidates"] == 1
    assert after["negativeStart"]["stats"]["boxes"] == 75
    assert after["negativeStart"]["polarity"] == -1
    assert after["normal"]["complete"] is True and after["normal"]["coverage_complete"] is True
