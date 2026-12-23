"""Candidate normalisation, same-source copy collapse and same-object grouping.

Rules (deterministic and order-independent):

* A candidate id + revision is the message identity: replay is idempotent,
  conflicting payload at the same revision is rejected.
* Forward copies of one original source (same source key, side, kind and
  interval) collapse to ONE observation; their evidence/source ids are unioned.
* Candidates for one side are grouped by connected overlap into same-object
  clusters (sort order is only for stable provenance).  A candidate belongs to
  at most one cluster.
* One long candidate bridging two disjoint shorter candidates is flagged
  ``ambiguous_one_to_many`` and is never counted as a sum of views: it becomes
  one pending review leaf.
* ``side`` is never guessed: left/right buckets never merge with each other.
  This is what keeps alternating (per-side) counting separate until an A15
  relationship receipt explicitly pairs two members.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from dataclasses import dataclass, replace
from typing import Any, Mapping, Sequence

from .errors import CandidateInputError
from .models import COUNT_CLASSES, SourceObservation

VALID_SIDES = ("left", "right", "midline", "unknown", "not_applicable")
ORIGINS = ("main", "flex", "vision")
_ID_RE = re.compile(r"[^A-Za-z0-9_.:-]+")
_MAX_ID_LENGTH = 128


def _canonical(raw: Any) -> str:
    return json.dumps(raw, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)


def _number(raw: Mapping[str, Any], key: str, *, default: float | None = None) -> float:
    value = raw.get(key, default)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise CandidateInputError(f"{key} must be a finite number", code="CANDIDATE_INPUT_INVALID")
    return float(value)


def _optional_number(raw: Mapping[str, Any], key: str) -> float | None:
    if key not in raw or raw.get(key) is None:
        return None
    value = raw.get(key)
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise CandidateInputError(f"{key} must be a finite number when present")
    if float(value) < 0:
        raise CandidateInputError(f"{key} must be >= 0 ms")
    return float(value)


def sanitize_id_token(value: str) -> str:
    cleaned = _ID_RE.sub("-", value).strip("-")
    return cleaned or "x"


def make_event_id(candidate_id: str) -> str:
    """Deterministic, A01-id-safe event id based on the primary candidate id."""

    token = sanitize_id_token(candidate_id)
    base = f"rep-{token}"
    if len(base) > _MAX_ID_LENGTH:
        digest = hashlib.sha1(candidate_id.encode("utf-8")).hexdigest()[:10]
        base = base[: _MAX_ID_LENGTH - 11] + "-" + digest
    return base


def normalize_candidate(raw: Mapping[str, Any], *, origin: str) -> SourceObservation:
    """Validate and freeze one candidate mapping (A01 record or A08 dict)."""

    if origin not in ORIGINS:
        raise CandidateInputError(f"unknown origin {origin!r}")
    if not isinstance(raw, Mapping):
        raise CandidateInputError("candidate must be a mapping")
    record = dict(raw)
    candidate_id = record.get("id") or record.get("candidate_id") or record.get("record_id")
    if not isinstance(candidate_id, str) or not candidate_id.strip():
        raise CandidateInputError("candidate requires a non-empty id/candidate_id")
    start = _number(record, "start_ms")
    end = _number(record, "end_ms")
    if not start < end:
        raise CandidateInputError(f"candidate {candidate_id!r}: start_ms must be < end_ms")
    if start < 0:
        raise CandidateInputError(f"candidate {candidate_id!r}: start_ms must be >= 0")
    side = record.get("side", "unknown")
    if side not in VALID_SIDES:
        raise CandidateInputError(f"candidate {candidate_id!r}: invalid side {side!r}")
    revision = record.get("revision", 1)
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1:
        raise CandidateInputError(f"candidate {candidate_id!r}: revision must be an integer >= 1")
    source_path = record.get("source_path") or record.get("path_id") or record.get("mode") or origin
    source_path = str(source_path)
    source_ids = record.get("source_ids")
    if source_ids is None:
        source_ids = [source_path]
    if isinstance(source_ids, str):
        source_ids = [source_ids]
    if not isinstance(source_ids, (list, tuple)) or not source_ids:
        raise CandidateInputError(f"candidate {candidate_id!r}: source_ids must be a non-empty list")
    source_ids = tuple(str(item) for item in source_ids)
    # Source identity for the same-source copy collapse.  A13 candidate records
    # carry camera ids in source_ids (they cannot add a non-schema device field);
    # an explicit device field still wins, otherwise the source_ids token set is
    # the original-source identity (A08 path tokens behave identically).
    explicit_source = (
        record.get("source_device_id") or record.get("device_id") or record.get("source_id")
    )
    if isinstance(explicit_source, str) and explicit_source:
        source_key = explicit_source
    else:
        source_key = "|".join(source_ids) if source_ids else source_path
    evidence_ids = record.get("evidence_ids") or ()
    if isinstance(evidence_ids, str):
        evidence_ids = [evidence_ids]
    evidence_ids = tuple(str(item) for item in evidence_ids)
    kind = record.get("kind")
    if not isinstance(kind, str) or not kind:
        kind = {"main": "activity", "flex": "flex_activity", "vision": "visual_repetition"}[origin]
    available = record.get("available_at_ms", end)
    if available is None:
        available = end
    if isinstance(available, bool) or not isinstance(available, (int, float)) or not math.isfinite(float(available)):
        raise CandidateInputError(f"candidate {candidate_id!r}: available_at_ms must be a finite number")
    event_time = record.get("event_time_ms", start)
    if event_time is None:
        event_time = start
    if not isinstance(event_time, (int, float)) or isinstance(event_time, bool) or not math.isfinite(float(event_time)):
        raise CandidateInputError(f"candidate {candidate_id!r}: event_time_ms must be a finite number")
    score = record.get("score", 1.0)
    if isinstance(score, bool) or not isinstance(score, (int, float)) or not 0.0 <= float(score) <= 1.0:
        raise CandidateInputError(f"candidate {candidate_id!r}: score must be within [0,1]")
    complete = record.get("complete")
    if complete is not None and not isinstance(complete, bool):
        raise CandidateInputError(f"candidate {candidate_id!r}: complete must be bool when present")
    outcome_hint = record.get("count_class") or record.get("outcome_hint")
    if outcome_hint is not None and outcome_hint not in COUNT_CLASSES:
        raise CandidateInputError(f"candidate {candidate_id!r}: invalid outcome hint {outcome_hint!r}")
    session_id = record.get("session_id")
    measurement_point = (
        record.get("measurement_point")
        or record.get("body_site")
        or record.get("site")
        or record.get("sensor_site")
    )
    if measurement_point is not None and not isinstance(measurement_point, str):
        measurement_point = str(measurement_point)
    start_uncertainty = record.get("start_uncertainty_ms")
    end_uncertainty = record.get("end_uncertainty_ms")
    uncertainty = record.get("uncertainty_ms")
    if start_uncertainty is None and uncertainty is not None:
        start_uncertainty = uncertainty
    if end_uncertainty is None and uncertainty is not None:
        end_uncertainty = uncertainty
    start_uncertainty = _bound_uncertainty(start_uncertainty, "start_uncertainty_ms")
    end_uncertainty = _bound_uncertainty(end_uncertainty, "end_uncertainty_ms")
    return SourceObservation(
        candidate_id=candidate_id,
        origin=origin,
        source_key=str(source_key),
        source_ids=source_ids,
        source_path=source_path,
        kind=kind,
        side=side,
        start_ms=start,
        end_ms=end,
        event_time_ms=float(event_time),
        available_at_ms=float(available),
        score=float(score),
        evidence_ids=evidence_ids,
        start_uncertainty_ms=start_uncertainty,
        end_uncertainty_ms=end_uncertainty,
        measurement_point=measurement_point,
        binding_segment_id=record.get("binding_segment_id") or record.get("binding_id"),
        clock_segment_id=record.get("clock_segment_id"),
        revision=revision,
        complete=complete,
        outcome_hint=outcome_hint,
        session_id=session_id if isinstance(session_id, str) else None,
        raw_digest=hashlib.sha1(_canonical(record).encode("utf-8")).hexdigest(),
    )


def _bound_uncertainty(value: Any, label: str) -> float | None:
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)):
        raise CandidateInputError(f"{label} must be a finite number")
    if float(value) < 0:
        raise CandidateInputError(f"{label} must be >= 0 ms")
    return float(value)


def copy_key(observation: SourceObservation) -> tuple[Any, ...]:
    """Forward-copy identity: original source + side + kind + exact interval."""

    return (
        observation.source_key,
        observation.side,
        observation.kind,
        round(observation.start_ms, 6),
        round(observation.end_ms, 6),
    )


def collapse_copies(
    observations: Sequence[SourceObservation],
) -> tuple[tuple[SourceObservation, ...], dict[str, tuple[str, ...]]]:
    """Collapse same-source copies; union evidence/source ids on the canonical.

    Returns ``(canonical_observations, members_by_canonical_id)`` where the
    second mapping lists every duplicate candidate id in arrival-independent
    sorted order.
    """

    grouped: dict[tuple[Any, ...], list[SourceObservation]] = {}
    for observation in observations:
        grouped.setdefault(copy_key(observation), []).append(observation)
    canonical: list[SourceObservation] = []
    members: dict[str, tuple[str, ...]] = {}
    for key in sorted(grouped, key=str):
        items = sorted(grouped[key], key=lambda item: (item.candidate_id, item.revision))
        primary = items[0]
        if len(items) > 1:
            evidence_ids = tuple(sorted({eid for item in items for eid in item.evidence_ids}))
            source_ids = tuple(sorted({sid for item in items for sid in item.source_ids}))
            primary = replace(primary, evidence_ids=evidence_ids, source_ids=source_ids)
        canonical.append(primary)
        members[primary.candidate_id] = tuple(item.candidate_id for item in items)
    canonical.sort(key=lambda item: (item.start_ms, item.end_ms, item.candidate_id))
    return tuple(canonical), members


@dataclass(frozen=True)
class CandidateCluster:
    """One same-object grouping of candidate observations (same side bucket)."""

    base_id: str
    primary: SourceObservation
    members: tuple[SourceObservation, ...]
    anchor_members: tuple[SourceObservation, ...]
    start_ms: float
    end_ms: float
    side: str
    ambiguous: bool
    ambiguous_detail: str | None


def _intervals_overlap(a: SourceObservation, b: SourceObservation) -> bool:
    return max(a.start_ms, b.start_ms) < min(a.end_ms, b.end_ms)


_UNKNOWN_SIDES = ("unknown", "not_applicable")


def cluster_observations(observations: Sequence[SourceObservation]) -> tuple[CandidateCluster, ...]:
    """Connected-overlap grouping within each side bucket (deterministic).

    An ``unknown``/``not_applicable`` side component is attached only when its
    interval overlaps exactly ONE known-side component; otherwise it stays its
    own cluster.  This never guesses between left and right (both overlapping
    means no attachment), but lets a camera that does not report side join the
    single arm-ring event it clearly overlaps.
    """

    buckets: dict[str, list[SourceObservation]] = {}
    for observation in observations:
        buckets.setdefault(observation.side, []).append(observation)
    components_list: list[tuple[str, list[SourceObservation]]] = []
    for side, items in buckets.items():
        items = sorted(items, key=lambda item: (item.start_ms, item.end_ms, item.candidate_id))
        parent = list(range(len(items)))

        def find(node: int) -> int:
            while parent[node] != node:
                parent[node] = parent[parent[node]]
                node = parent[node]
            return node

        def union(left: int, right: int) -> None:
            a, b = find(left), find(right)
            if a != b:
                parent[max(a, b)] = min(a, b)

        for i in range(len(items)):
            for j in range(i + 1, len(items)):
                if _intervals_overlap(items[i], items[j]):
                    union(i, j)
        components: dict[int, list[SourceObservation]] = {}
        for position, item in enumerate(items):
            components.setdefault(find(position), []).append(item)
        for component in components.values():
            component = sorted(component, key=lambda item: (item.start_ms, item.end_ms, item.candidate_id))
            components_list.append((side, component))

    active = [True] * len(components_list)
    ambiguous_unknown: set[int] = set()

    def span(component: Sequence[SourceObservation]) -> tuple[float, float]:
        return (min(item.start_ms for item in component), max(item.end_ms for item in component))

    for index, (side, component) in enumerate(components_list):
        if side not in _UNKNOWN_SIDES:
            continue
        unknown_start, unknown_end = span(component)
        hits = []
        for other_index, (other_side, other_component) in enumerate(components_list):
            if other_index == index or not active[other_index] or other_side in _UNKNOWN_SIDES:
                continue
            other_start, other_end = span(other_component)
            if max(unknown_start, other_start) < min(unknown_end, other_end):
                hits.append(other_index)
        if len(hits) == 1:
            target = hits[0]
            merged = list(components_list[target][1]) + list(component)
            components_list[target] = (components_list[target][0], merged)
            active[index] = False
        elif len(hits) > 1:
            ambiguous_unknown.add(index)

    clusters: list[CandidateCluster] = []
    for index, (side, component) in enumerate(components_list):
        if not active[index]:
            continue
        component = sorted(component, key=lambda item: (item.start_ms, item.end_ms, item.candidate_id))
        anchor = [item for item in component if item.origin == "main"] or [
            item for item in component if item.origin == "vision"
        ]
        if not anchor:
            continue
        primary = min(anchor, key=lambda item: (item.start_ms, item.end_ms, item.candidate_id))
        start = min(item.start_ms for item in anchor)
        end = max(item.end_ms for item in anchor)
        disjoint_pair = None
        for i in range(len(component)):
            for j in range(i + 1, len(component)):
                left, right = component[i], component[j]
                if left.end_ms <= right.start_ms or right.end_ms <= left.start_ms:
                    disjoint_pair = (left, right)
                    break
            if disjoint_pair:
                break
        detail = None
        if disjoint_pair is not None:
            detail = (
                f"one_to_many_candidate_review:{disjoint_pair[0].candidate_id}"
                f"/{disjoint_pair[1].candidate_id}"
            )
        if index in ambiguous_unknown and detail is None:
            detail = "ambiguous_side_review:overlaps_multiple_side_clusters"
        clusters.append(
            CandidateCluster(
                base_id=make_event_id(primary.candidate_id),
                primary=primary,
                members=tuple(component),
                anchor_members=tuple(anchor),
                start_ms=float(start),
                end_ms=float(end),
                side=side,
                ambiguous=disjoint_pair is not None or index in ambiguous_unknown,
                ambiguous_detail=detail,
            )
        )
    clusters.sort(key=lambda item: (item.start_ms, item.end_ms, item.base_id))
    return tuple(clusters)


__all__ = [
    "VALID_SIDES",
    "ORIGINS",
    "normalize_candidate",
    "make_event_id",
    "sanitize_id_token",
    "copy_key",
    "collapse_copies",
    "CandidateCluster",
    "cluster_observations",
]
