"""A17 batch7_06 · Standards 1: clock overlap/rollback/order must not lose candidates."""
from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
D = E / "experiments/A17/batch7_06"


def j(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def test_before_clock_is_the_review_baseline_and_only_12_of_30_equal():
    before = j(D / "before/clock_before.json")
    review = j(E / "reports/codex_review/batch7_06/clock.json")
    assert before == review
    assert len(before) == 30
    assert sum(r["ok"] for r in before) == 12
    row = next(r for r in before if r["cut"] == 51 and r["omit"] is None and r["delta"] == -5)
    assert row["ordered"]["events"] == [[5000, 5100, "interrupted"]]
    assert row["reversed"]["events"] == []
    assert row["ordered"]["count"] == 52 and row["reversed"]["count"] == 51


def test_after_all_30_pairs_equal_within_validation_and_no_loss():
    after = j(D / "after/clock_after.json")
    before = j(D / "before/clock_before.json")
    assert len(after) == 30 and all(r["ok"] for r in after)
    for i, r in enumerate(after):
        assert r["reversed"] == r["ordered"]
        assert r["ordered"] == before[i]["ordered"]  # ordered non-loss baseline unchanged
        assert r["ordered"]["count"] > 0
    row = next(r for r in after if r["cut"] == 51 and r["omit"] is None and r["delta"] == -5)
    assert row["reversed"]["events"] == [[5000, 5100, "interrupted"]]
    assert row["reversed"]["count"] == row["ordered"]["count"] == 52
    assert row["reversed"]["watermark"] == 5295


def test_after_verifies_A17_and_preserves_previous_rounds():
    v06 = j(D / "after/verify06_after.json")
    assert v06["clock_pairs"] == 30 and v06["clock_equal"] == 30
    assert all(v06["checks"].get(k) is True for k in (
        "control.0", "control.1000", "A17.-5", "A17.-100", "A17.reset", "control.interrupted"))
    assert not [x for x in v06["failed"] if x.startswith("A17")]
    assert j(D / "after/verify04_after.json")["failed"] == []
    assert j(D / "after/verify03_after.json")["failed"] == []
