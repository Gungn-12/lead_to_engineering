"""A17 batch7_08 · Standards 1: independently-started u32 channel seq origins and wrap."""
from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
D = E / "experiments/A17/batch7_08"


def j(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


def group(row):
    a, b = row["shift"][0], row["shift"][1]
    if a > 10000:
        return "wrap_common" if b else "wrap_emg"
    if a and not b:
        return "emg"
    if b and not a:
        return "imu"
    return "control"


def test_before_seq_is_review_baseline_16_of_36_equal():
    before = j(D / "before/seq_before.json")
    review = j(E / "reports/codex_review/batch7_08/seq.json")
    assert before == review
    assert len(before) == 36
    assert sum(r["equal_candidates"] for r in before) == 16
    row = next(r for r in before if r["cut"] == 51 and r["shift"] == [50, 0, 0] and r["delta"] == -5)
    assert row["ordered"]["events"] == [[5000, 5100, "interrupted"]]
    assert row["swapped"]["events"] == []


def test_after_seq_all_36_equal_with_group_controls_and_no_loss():
    after = j(D / "after/seq_after.json")
    before = j(D / "before/seq_before.json")
    assert len(after) == 36
    assert all(r["equal_candidates"] for r in after)
    counts = {"control": 12, "emg": 6, "imu": 6, "wrap_emg": 6, "wrap_common": 6}
    for g, n in counts.items():
        rows = [r for r in after if group(r) == g]
        assert len(rows) == n and all(r["equal_candidates"] for r in rows)
    for i, r in enumerate(after):
        assert r["ordered"] == before[i]["ordered"]
        assert r["swapped"]["events"] == r["ordered"]["events"]
    assert next(r for r in after if r["cut"] == 51 and r["shift"] == [50, 0, 0] and r["delta"] == -5)["swapped"]["events"] == [[5000, 5100, "interrupted"]]


def test_after_verify_live_checks_A17_and_controls():
    v = j(D / "after/verify_live_after.json")
    for k in ("control.seq_aligned", "A17.emg", "A17.imu", "A17.wrap_emg", "A17.wrap_common", "control.no_loss"):
        assert v["checks"][k] is True, k
    assert v["checks"]["control.normal"] is True
    assert not [x for x in v["failed"] if x.startswith("A17")]


def test_after_previous_verifies_and_saved_baseline():
    assert j(D / "after/verify07_after.json")["failed"] == []
    assert j(D / "after/verify06_after.json")["failed"] == []
    assert j(D / "after/verify04_after.json")["failed"] == []
    assert j(D / "after/verify03_after.json")["failed"] == []
    # --saved intentionally still reads the old review seq.json and must fail.
    assert j(D / "after/verify_saved_after.json")["failed"]  # sanity: not a live result
