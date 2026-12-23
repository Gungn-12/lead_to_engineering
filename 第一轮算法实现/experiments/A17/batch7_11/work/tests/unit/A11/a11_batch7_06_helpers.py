"""Real-A09 event/revision adapters for the batch-7.06 A11 regression."""

from __future__ import annotations

import importlib.util
from pathlib import Path
from typing import Any

from a11_batch5_helpers import a13_curl, fallback_signals
from smartmuscle.phase import turn_candidates
from smartmuscle.repetitions import RepetitionLedger

E = Path(__file__).resolve().parents[3]


def a09_other_helpers():
    path = E / "tests/unit/A09/a09_helpers.py"
    spec = importlib.util.spec_from_file_location("a11_b7_06_a09_helpers", path)
    if spec is None or spec.loader is None:
        raise RuntimeError("A09 helper fixture is unavailable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


HELPERS = a09_other_helpers()


def a09_main_candidate(cid: str, end_ms: float, *, revision: int = 1) -> dict[str, Any]:
    return HELPERS.main_candidate(cid, 0.0, end_ms, revision=revision)


def a09_revision_ledger():
    """Two real A09 revisions of the same id; return only the active leaf view."""

    ledger = RepetitionLedger(
        session_id="sess-a13-synth", set_id="a11-b7-06-revision"
    )
    first = ledger.ingest_candidates(
        main=[a09_main_candidate("m", 1200.0, revision=1)]
    )
    e1 = first.events[0]
    c1 = turn_candidates(e1, fallback_signals(1200), strategy="extended")
    ledger.ingest_candidates(main=[a09_main_candidate("m", 1400.0, revision=2)])
    active = ledger.active_reps().events
    if len(active) != 1 or active[0].revision != 2:
        raise AssertionError("A09 did not expose exactly the active revision-2 leaf")
    e2 = active[0]
    c2 = turn_candidates(e2, fallback_signals(1400), strategy="extended")
    return ledger, e1, e2, c1, c2


def a13_qualified_curl(*, occlude_cycle: bool = False):
    return a13_curl(
        [(45.0, 165.0)],
        occluded_cycles=(0,) if occlude_cycle else (),
    )
