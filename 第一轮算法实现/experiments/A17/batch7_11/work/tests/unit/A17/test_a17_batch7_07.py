"""A17 batch7_07 · Standards 1: first-packet one-channel loss + clock jump + reorder."""
from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
D = E / "experiments/A17/batch7_07"


def j(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def test_before_start_is_review_baseline_with_a17_counterexample():
    before = j(D / "before/start_before.json")
    review = j(E / "reports/codex_review/batch7_07/start.json")
    assert before == review
    assert sum(r["ok"] for r in before) == 21
    row = next(r for r in before if r["cut"] == 52 and r["omit"] == "emg" and r["delta"] == -5)
    assert row["ordered"]["events"] == [[5100, 5200, "interrupted"]]
    assert row["reversed"]["events"] == []
    assert row["ordered"]["watermark"] == row["reversed"]["watermark"] == 5395
    assert row["ordered"]["count"] == row["reversed"]["count"] == 53


def test_after_start_45_equal_and_A17_verify_checks_pass():
    after = j(D / "after/start_after.json")
    before = j(D / "before/start_before.json")
    assert len(after) == 45 and all(r["ok"] for r in after)
    assert [i for i, r in enumerate(after) if r["ordered"]["events"] != r["reversed"]["events"]] == []
    for i, r in enumerate(after):
        assert r["reversed"] == r["ordered"]
        assert r["ordered"] == before[i]["ordered"]  # ordered baseline / non-loss control unchanged
    v = j(D / "after/verify07_after.json")
    assert v["clock_total"] == 45 and v["clock_equal"] == 45
    for k in ("control.clock", "control.interrupted",
              "A17.candidate_equivalence", "A17.clock_equivalence"):
        assert v["checks"][k] is True, k
    # The matrix's own no-loss controls: first-packet intact and no-jump groups.
    assert all(r["ok"] for r in after if r["omit"] is None or r["delta"] == 0)
    assert not [x for x in v["failed"] if x.startswith("A17")]
    row = next(r for r in after if r["cut"] == 52 and r["omit"] == "emg" and r["delta"] == -5)
    assert row["reversed"]["events"] == [[5100, 5200, "interrupted"]]


def test_after_previous_rounds_stay_green_clock30_flex_and_no_jump_controls():
    assert j(D / "after/verify06_after.json")["failed"] == []
    assert j(D / "after/verify04_after.json")["failed"] == []
    assert j(D / "after/verify03_after.json")["failed"] == []
    clock = j(D / "after/clock_after.json")
    assert len(clock) == 30 and all(r["ok"] for r in clock)
    # first-packet intact + no jump / reset controls remain in the 45 matrix
    after = j(D / "after/start_after.json")
    for r in after:
        if r["omit"] is None or r["delta"] == 0:
            assert r["ok"] is True
