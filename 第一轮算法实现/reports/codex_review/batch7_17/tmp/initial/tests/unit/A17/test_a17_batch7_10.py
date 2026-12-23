"""A17 batch7_10 · Standards 1-2: u32-nearest pending release and interrupted visibility."""
from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
D = E / "experiments/A17/batch7_10"


def j(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def test_before_wrap_and_visibility_match_review_failure_state():
    before = j(D / "before/wrap_before.json")
    review = j(E / "reports/codex_review/batch7_10/standards/wrap.json")
    assert before == review
    assert len(before) == 12
    v = j(D / "before/verify_before.json")
    assert v["gap_passed"] == 6 and v["early_interrupted"] == {"ordered": 24, "swapped": 0}
    assert v["checks"]["A17.wrap_finalize"] is False
    assert v["checks"]["A17.visible_ordered"] is False


def test_after_wrap_visibility_and_check_all_green():
    w = j(D / "after/wrap_after.json")
    assert len(w) == 12
    v = j(D / "after/verify_after.json")
    assert v["gap_passed"] == 12
    assert v["early_interrupted"] == {"ordered": 0, "swapped": 0}
    for k in ("A17.wrap_finalize", "A17.wrap_full_window", "A17.wrap_continuation",
              "A17.visible_ordered", "A17.visible_swapped", "control.gap",
              "control.no_jump", "control.signal_ordered", "control.signal_swapped"):
        assert v["checks"][k] is True, k
    assert v["checks"]["control.gap"] is True and v["checks"]["control.no_jump"] is True
    c = j(D / "after/check_after.json")
    assert c["failed"] == []
    assert all(c["checks"].values())


def test_after_prev_verify09_and_baseline_are_preserved():
    assert j(D / "after/verify09_after.json")["failed"] == []
    assert j(D / "after/verify09_after.json")["candidate_matches"] == 36
