"""Pure splitting rules for A09.

Two branches are intentionally kept separate:

``historical``
    The offline rule of ``06_算法研究与复算/复算长段拆分.py``.  For a main
    interval ``[a,b)`` scan the sorted adjacent FLEX activity gaps ``[u,v)``;
    only when ``a+500 <= u < v <= b-500`` cut ``[a,u)`` and continue at
    ``a=v``; always emit the tail ``[a,b)``.  The 500 ms bound is a
    *subsegment* length requirement, not a global drop rule: a 300 ms main
    segment without a gap stays one candidate.  No calibration, release or
    direction evidence is read (offline research only).

``deployment``
    The historical candidate gaps are only cut after an A04
    ``bottom_release`` with valid calibration/polarity (``split_allowed=True``)
    AND an independent ``direction_roundtrip`` evidence with
    ``roundtrip_trusted=True``.  ``top_hold`` is routed to A11 and never cut;
    missing/conflicting/pending evidence freezes the whole event as pending
    (T2: no single-rep prompt or reference update); unavailable/indeterminate
    FLEX evidence refuses the split and the main segment remains one event.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, Sequence

from .evidence import NormalizedEvidence

HISTORICAL_BRANCH = "historical"
DEPLOYMENT_BRANCH = "deployment"

GATE_ALLOW = "allow"
GATE_TOP_HOLD = "top_hold"
GATE_REFUSE_UNCALIBRATED = "refuse_uncalibrated"
GATE_REFUSE_INDETERMINATE = "refuse_indeterminate"
GATE_PENDING = "pending"


@dataclass(frozen=True)
class Gap:
    """A FLEX activity gap (the candidate bottom rest) ``[start_ms,end_ms)``."""

    start_ms: float
    end_ms: float

    @property
    def interval(self) -> tuple[float, float]:
        return (self.start_ms, self.end_ms)


def flex_gaps_from_intervals(intervals: Iterable[Sequence[float]]) -> tuple[Gap, ...]:
    """Adjacent gaps of sorted FLEX activity intervals, exactly like R script.

    ``sorted(intervals)`` sorts by start then end; only positive gaps
    (``previous_end < next_start``) are kept.
    """

    ordered = sorted((float(pair[0]), float(pair[1])) for pair in intervals)
    gaps: list[Gap] = []
    for (_, previous_end), (next_start, _) in zip(ordered, ordered[1:]):
        if previous_end < next_start:
            gaps.append(Gap(previous_end, next_start))
    return tuple(gaps)


@dataclass(frozen=True)
class HistoricalSplit:
    segments: tuple[tuple[float, float], ...]
    cuts: tuple[tuple[float, float], ...]


def historical_split_interval(
    start_ms: float,
    end_ms: float,
    gaps: Iterable[Sequence[float]] | Iterable[Gap],
    *,
    min_subsegment_ms: float = 500.0,
) -> HistoricalSplit:
    """Reference implementation of ``复算长段拆分.py::split`` for one main interval."""

    if not (start_ms < end_ms):
        raise ValueError("main interval must satisfy start_ms < end_ms")
    gap_pairs = sorted(
        (float(gap.start_ms), float(gap.end_ms)) if isinstance(gap, Gap) else (float(gap[0]), float(gap[1]))
        for gap in gaps
    )
    a = float(start_ms)
    b = float(end_ms)
    segments: list[tuple[float, float]] = []
    cuts: list[tuple[float, float]] = []
    for u, v in gap_pairs:
        if not (u < v):
            continue
        if a + min_subsegment_ms <= u and v <= b - min_subsegment_ms:
            segments.append((a, u))
            cuts.append((u, v))
            a = v
    segments.append((a, b))
    return HistoricalSplit(tuple(segments), tuple(cuts))


@dataclass(frozen=True)
class GateOutcome:
    """Result of evaluating the deployment gate for one candidate gap."""

    status: str
    reason: str
    evidence_ids: tuple[str, ...] = ()

    @property
    def allows_split(self) -> bool:
        return self.status == GATE_ALLOW


def _calibration_ok(evidence: NormalizedEvidence) -> bool:
    """Calibration + polarity gate derived from A04 ``FlexEvidence`` fields."""

    if evidence.flex_valid is False:
        return False
    if evidence.flex_polarity is not None and evidence.flex_polarity not in (-1, 1):
        return False
    if "flex_polarity" in evidence.raw and evidence.raw.get("flex_polarity") is None:
        return False
    if evidence.directional_features_available is False:
        return False
    if not evidence.calibration_version:
        return False
    return True


def _flex_category(evidence: NormalizedEvidence) -> str:
    """One category per FlexEvidence; mixed categories mean conflict."""

    if evidence.status == "unavailable" or evidence.decision == "unavailable":
        return "unavailable"
    if evidence.decision == "top_hold":
        return "top_hold"
    if evidence.decision == "pending_release":
        return "pending_release"
    if evidence.decision == "bottom_release":
        if evidence.split_allowed is True and evidence.status == "available" and _calibration_ok(evidence):
            return "bottom_release"
        return "unusable_bottom_release"
    if evidence.status == "pending":
        return "pending_release"
    return "indeterminate"


def evaluate_gap_gate(
    gap: Gap | Sequence[float],
    evidences: Sequence[NormalizedEvidence],
) -> GateOutcome:
    """Classify one gap under the deployment branch.

    ``evidences`` are the normalised ``flex_release`` and
    ``direction_roundtrip`` items whose interval matched this gap.
    """

    gap_start, gap_end = (gap.start_ms, gap.end_ms) if isinstance(gap, Gap) else (float(gap[0]), float(gap[1]))
    flex = sorted((item for item in evidences if item.kind == "flex_release"), key=lambda item: item.evidence_id)
    directions = sorted(
        (item for item in evidences if item.kind == "direction_roundtrip"), key=lambda item: item.evidence_id
    )
    all_ids = tuple(sorted({item.evidence_id for item in (*flex, *directions)}))

    if not flex and not directions:
        return GateOutcome(GATE_PENDING, "release_evidence_missing")
    if not flex:
        return GateOutcome(GATE_PENDING, "release_evidence_missing", all_ids)

    categories = sorted({_flex_category(item) for item in flex})
    if len(categories) > 1:
        return GateOutcome(GATE_PENDING, "evidence_conflict", all_ids)
    category = categories[0]

    if category == "top_hold":
        return GateOutcome(GATE_TOP_HOLD, "top_hold_route_a11", all_ids)
    if category == "pending_release":
        return GateOutcome(GATE_PENDING, "pending_release_wait_reload", all_ids)
    if category == "unavailable":
        reasons = sorted({item.reason or "unavailable" for item in flex})
        return GateOutcome(GATE_REFUSE_UNCALIBRATED, "flex_uncalibrated:" + ",".join(reasons), all_ids)
    if category == "unusable_bottom_release":
        return GateOutcome(GATE_REFUSE_UNCALIBRATED, "bottom_release_not_authorised", all_ids)
    if category == "indeterminate":
        return GateOutcome(GATE_REFUSE_INDETERMINATE, "release_evidence_indeterminate", all_ids)

    # category == bottom_release: independent direction round-trip check.
    if not directions:
        return GateOutcome(GATE_PENDING, "direction_evidence_missing", all_ids)
    values = {item.roundtrip_trusted for item in directions}
    if None in values:
        return GateOutcome(GATE_PENDING, "direction_evidence_invalid", all_ids)
    if len(values) > 1:
        return GateOutcome(GATE_PENDING, "evidence_conflict", all_ids)
    if values == {True}:
        return GateOutcome(GATE_ALLOW, "bottom_release_and_roundtrip_confirmed", all_ids)
    return GateOutcome(GATE_PENDING, "direction_roundtrip_not_trusted", all_ids)


def evidence_matches_gap(
    evidence: NormalizedEvidence,
    gap: Gap,
    tolerance_ms: float,
) -> bool:
    """True when the evidence interval equals the gap within tolerance."""

    if evidence.interval is None:
        return False
    start, end = evidence.interval
    return abs(start - gap.start_ms) <= tolerance_ms and abs(end - gap.end_ms) <= tolerance_ms


__all__ = [
    "HISTORICAL_BRANCH",
    "DEPLOYMENT_BRANCH",
    "GATE_ALLOW",
    "GATE_TOP_HOLD",
    "GATE_REFUSE_UNCALIBRATED",
    "GATE_REFUSE_INDETERMINATE",
    "GATE_PENDING",
    "Gap",
    "HistoricalSplit",
    "GateOutcome",
    "flex_gaps_from_intervals",
    "historical_split_interval",
    "evaluate_gap_gate",
    "evidence_matches_gap",
]
