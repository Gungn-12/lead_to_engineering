"""A17 batch7_11 · Standards 1: rollback visibility must cover all lower bounds."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]


def run(name):
    p = subprocess.run(["node", f"reports/codex_review/batch7_11/{name}.mjs"], cwd=str(E), capture_output=True, text=True, timeout=300)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout)


def counts(rows):
    out = {}
    for mode in ("absent", "regular", "variable"):
        pairs = [(s, e) for r in rows if r["mode"] == mode for s in r["steps"] for e in s["events"] if e["status"] == "interrupted"]
        out[mode] = dict(
            n=len(pairs),
            before_event=sum(e["available_at_ms"] < e["event_time_ms"] for _, e in pairs),
            before_onset=sum(e["available_at_ms"] < e["onset_available_at_ms"] for _, e in pairs),
            before_end=sum(e["available_at_ms"] < e["end_ms"] for _, e in pairs),
        )
    return out


def test_before_time_has_review_failure_counts():
    rows = json.loads((E / "reports/codex_review/batch7_11/time.json").read_text())
    assert len(rows) == 72
    c = counts(rows)
    assert c["absent"] == {"n": 20, "before_event": 4, "before_onset": 6, "before_end": 8}
    assert c["regular"] == {"n": 20, "before_event": 2, "before_onset": 4, "before_end": 4}
    assert c["variable"] == {"n": 20, "before_event": 0, "before_onset": 0, "before_end": 0}


def test_live_time_after_all_lower_bounds_and_controls():
    rows = run("time")
    assert len(rows) == 72
    c = counts(rows)
    assert all(v["n"] == 20 and v["before_event"] == 0 and v["before_onset"] == 0 and v["before_end"] == 0 for v in c.values())
    assert all(r["violates_contract"] is False and r["invalid"] is False for r in rows)
    assert sum(r["interrupts"] for r in rows) == 60
    assert all(r["interrupts"] == 0 for r in rows if r["delta"] == 0)
    for r in rows:
        for s in r["steps"]:
            for e in s["events"]:
                if e["status"] == "interrupted":
                    assert e["available_at_ms"] >= max(e["event_time_ms"], e["onset_available_at_ms"], e["end_ms"], s["arrivalMs"] or 0)


def test_live_gap30_preserved():
    gap = run("gap")
    assert len(gap) == 30 and all(x["ok"] and x["same"] for x in gap)
    assert all(x["repeat"] == ["duplicate", 0] for x in gap)
