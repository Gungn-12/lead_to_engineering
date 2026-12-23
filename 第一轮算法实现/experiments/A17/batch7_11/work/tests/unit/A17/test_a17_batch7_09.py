"""A17 batch7_09 · Standards 1: first-packet loss + initial jump + later delta + swap."""
from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
D = E / "experiments/A17/batch7_09"


def j(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def difficult(q):
    return q["missing"] and q["initial"] != 0 and q["delta"] != 0


def test_before_order_matches_review_and_28_of_36_match():
    before = j(D / "before/order_before.json")
    review = j(E / "reports/codex_review/batch7_09/order.json")
    assert before == review
    assert len(before) == 36
    assert sum(q["equal_candidates"] for q in before) == 28
    q = next(x for x in before if x["missing"] and x["initial"] == 100 and x["cut"] == 52 and x["delta"] == -5)
    assert q["ordered"]["events"] == [[5200, 5300, "interrupted"]]
    assert q["swapped"]["events"] == []


def test_after_order_all36_equal_and_controls_true():
    after = j(D / "after/order_after.json")
    before = j(D / "before/order_before.json")
    assert len(after) == 36
    assert all(q["equal_candidates"] for q in after)
    assert all(q["ordered"] == before[i]["ordered"] for i, q in enumerate(after))
    for q in after:
        assert q["ordered"]["warnings"] == [] and q["swapped"]["warnings"] == []
        if difficult(q):
            assert q["ordered"]["events"] == [[5100 + q["initial"], q["cut"] * 100 + q["initial"], "interrupted"]]
    v = j(D / "after/verify_after.json")
    for k in ("control.decode", "control.order", "control.signal", "A17.cut52", "A17.cut53"):
        assert v["checks"][k] is True, k
    assert v["matched"] == 36 and v["candidate_matches"] == 36


def test_after_previous_verifies_and_live08_are_green():
    assert j(D / "after/verify08_live_after.json")["failed"] == []
    assert j(D / "before/verify08_live_before.json")["failed"] == []
    # Extra guards recorded by the copied live regression are green in after.
    for k in ("control.seq_aligned", "A17.emg", "A17.imu", "A17.wrap_emg", "A17.wrap_common", "control.no_loss"):
        assert j(D / "after/verify08_live_after.json")["checks"][k] is True, k
