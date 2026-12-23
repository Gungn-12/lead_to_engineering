"""Algorithm 18: monotone one-to-one bilateral upper-arm pairing.

The DP compares ``match(i,j)``, ``skip_left(i)`` and ``skip_right(j)`` at
every cell, initializes the first row/column with cumulative unmatched costs,
and keeps the two best *distinct* alignments.  A near tie (best/runner-up gap
at or below the configured margin) is rejected wholesale: A15 emits no
accepted relation and only single-member unpaired receipts.  A09 remains the
sole owner of repetition counts and bilateral-group records.
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from typing import Any, Iterable, Mapping, Sequence

from .config import PairingLimits, resolve_limits
from .errors import CoordinationInputError
from .inputs import canonical_mode, normalize_side_event
from .models import BilateralMatch, PairingResult, SideEvent, UnpairedEvent

_MATCH_EPS = 1e-12


def _canonical(value: Any) -> str:
    return json.dumps(
        value,
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
        allow_nan=False,
    )


def _sha(text: str, length: int = 16) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:length]


def _add_issue(event: SideEvent, code: str) -> SideEvent:
    if code in event.eligibility_issues:
        return event
    return replace(event, eligibility_issues=event.eligibility_issues + (code,))


def _iter_events(values: Any) -> list[Any]:
    if values is None:
        return []
    if isinstance(values, Mapping) or isinstance(values, (str, bytes)):
        if isinstance(values, (str, bytes)):
            raise CoordinationInputError(
                "side event list must contain mappings", code="invalid_input"
            )
        return [values]
    try:
        return list(values)
    except TypeError as exc:
        raise CoordinationInputError(
            "side event collection must be iterable", code="invalid_input"
        ) from exc


def _normalize_side(
    values: Any,
    *,
    expected_side: str,
    mode: str,
    limits: PairingLimits,
) -> tuple[list[SideEvent], int]:
    normalized: list[SideEvent] = []
    counts: dict[str, SideEvent] = {}
    duplicate_count = 0
    for index, item in enumerate(_iter_events(values)):
        event = normalize_side_event(item, expected_side=expected_side, index=index)
        if event.mode is not None and event.mode != mode:
            event = _add_issue(event, "declared_mode_mismatch")
        if limits.session_id is not None and event.session_id != limits.session_id:
            event = _add_issue(event, "session_context_mismatch")
        if limits.set_id is not None and event.set_id != limits.set_id:
            event = _add_issue(event, "set_context_mismatch")
        if (
            limits.clock_group_id is not None
            and event.clock_group_id != limits.clock_group_id
        ):
            event = _add_issue(event, "clock_context_mismatch")
        previous = counts.get(event.id)
        if previous is not None:
            if previous.to_dict() == event.to_dict():
                duplicate_count += 1
                continue
            raise CoordinationInputError(
                f"event id {event.id!r} appears more than once on the {expected_side} input "
                "with different revision/content",
                code="duplicate_side_event_conflict",
            )
        counts[event.id] = event
        normalized.append(event)
    return normalized, duplicate_count


def _result_digest(
    left: Sequence[SideEvent],
    right: Sequence[SideEvent],
    *,
    mode: str,
    limits: PairingLimits,
) -> str:
    payload = {
        "algorithm_version": limits.algorithm_version,
        "config_version": limits.config_version,
        "mode": mode,
        "limits": limits.numeric_dict(),
        "left": [event.to_dict() for event in left],
        "right": [event.to_dict() for event in right],
    }
    return _sha(_canonical(payload), 24)


def _next_group_token(version: str, left: SideEvent, right: SideEvent) -> str:
    return _sha(
        f"{version}|pair|{left.id}@{left.revision}|{right.id}@{right.revision}", 24
    )


def _unpaired_receipt(
    event: SideEvent,
    *,
    pairing_version: str,
    mode: str,
    reason: str,
    status: str,
) -> dict[str, Any]:
    """Build A01 evidence with at most one member (A09 can never group it)."""

    token = _sha(
        f"{pairing_version}|unpaired|{event.side}|{event.id}@{event.revision}|{reason}",
        24,
    )
    event_time = max(event.event_time_ms, event.end_ms)
    available = max(event.available_at_ms, event_time)
    revision_time = max(event.revision_time_ms, available)
    record: dict[str, Any] = {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": f"ev-a15-bil-{token}",
        "revision": 1,
        "source_ids": [event.id],
        "event_time_ms": event_time,
        "available_at_ms": available,
        "revision_time_ms": revision_time,
        "kind": "bilateral_relation_receipt",
        "interval": {"start_ms": event.start_ms, "end_ms": event.end_ms},
        "status": status,
        "payload": {
            "pairing_version": pairing_version,
            "pairing_status": "unpaired",
            "reason": reason,
            "summary_suggestion": "keep_independent_unpaired",
            "mode": mode,
            "member_ids": [event.id],
            "member_roles": {event.id: event.side},
            "side": event.side,
            "side_revision": event.revision,
        },
    }
    if status != "available":
        record["reason"] = reason
    return record


def _paired_receipt(
    match: BilateralMatch,
    *,
    pairing_version: str,
    mode: str,
) -> dict[str, Any]:
    left = match.left_event
    right = match.right_event
    token = _next_group_token(pairing_version, left, right)
    event_time = max(left.end_ms, right.end_ms)
    available = max(left.available_at_ms, right.available_at_ms, event_time)
    revision_time = max(left.revision_time_ms, right.revision_time_ms, available)
    if mode == "synchronous":
        suggestion = "count_as_one_bilateral_parent"
    else:
        # A09 still owns whether to materialise the optional round parent.
        suggestion = "optional_alternating_round_parent_keep_side_counts"
    return {
        "schema_version": "1.0.0",
        "record_type": "evidence",
        "id": f"ev-a15-bil-{token}",
        "revision": 1,
        "source_ids": [left.id, right.id],
        "event_time_ms": event_time,
        "available_at_ms": available,
        "revision_time_ms": revision_time,
        "kind": "bilateral_relation_receipt",
        "interval": {
            "start_ms": min(left.start_ms, right.start_ms),
            "end_ms": max(left.end_ms, right.end_ms),
        },
        "status": "available",
        "payload": {
            "pairing_version": pairing_version,
            "pairing_status": "paired",
            "group_event_id": match.group_event_id,
            "role": "bilateral_parent",
            "member_ids": [left.id, right.id],
            "member_roles": {left.id: "left", right.id: "right"},
            "left_id": left.id,
            "left_revision": left.revision,
            "right_id": right.id,
            "right_revision": right.revision,
            "left_index": match.left_index,
            "right_index": match.right_index,
            "mode": mode,
            "summary_suggestion": suggestion,
            "counts_as_single_event_suggestion": True,
            "match_cost": match.cost,
            "left_minus_right_onset_ms": match.lag_ms,
            "interval_overlap_ms": match.overlap_ms,
            "interval_iou": match.iou,
        },
    }


def _unpaired_receipts(
    left: Sequence[SideEvent],
    right: Sequence[SideEvent],
    *,
    pairing_version: str,
    mode: str,
    reason_for: Mapping[tuple[str, str], str],
    status_for: Mapping[tuple[str, str], str] | None = None,
    only_keys: set[tuple[str, str]] | None = None,
) -> list[dict[str, Any]]:
    receipts: list[dict[str, Any]] = []
    for event in (*left, *right):
        key = (event.side, event.id)
        if only_keys is not None and key not in only_keys:
            continue
        reason = reason_for.get(key, "unpaired")
        status = (status_for or {}).get(key, "available")
        receipts.append(
            _unpaired_receipt(
                event,
                pairing_version=pairing_version,
                mode=mode,
                reason=reason,
                status=status,
            )
        )
    return receipts


def _match_features(
    left: SideEvent, right: SideEvent, limits: PairingLimits
) -> dict[str, Any]:
    lag = float(left.onset_ms if left.onset_ms is not None else left.start_ms) - float(
        right.onset_ms if right.onset_ms is not None else right.start_ms
    )
    overlap = max(
        0.0, min(left.end_ms, right.end_ms) - max(left.start_ms, right.start_ms)
    )
    union = max(left.end_ms, right.end_ms) - min(left.start_ms, right.start_ms)
    iou = overlap / union if union > 0.0 else 0.0
    iou = min(1.0, max(0.0, iou))
    cost = limits.time_cost_weight * (
        abs(lag) / limits.max_time_diff_ms
    ) + limits.overlap_cost_weight * (1.0 - iou)
    feasible = (
        abs(lag) <= limits.max_time_diff_ms + _MATCH_EPS
        and iou >= limits.min_overlap_iou - _MATCH_EPS
        and cost <= limits.max_match_cost + _MATCH_EPS
    )
    return {
        "lag_ms": lag,
        "overlap_ms": overlap,
        "iou": iou,
        "cost": cost,
        "feasible": feasible,
    }


def _top_two(
    candidates: Iterable[tuple[float, tuple[tuple[int, int], ...]]],
) -> list[tuple[float, tuple[tuple[int, int], ...]]]:
    best_by_matches: dict[tuple[tuple[int, int], ...], float] = {}
    for cost, matches in candidates:
        old = best_by_matches.get(matches)
        if old is None or cost < old:
            best_by_matches[matches] = cost
    ordered = sorted(best_by_matches.items(), key=lambda item: (item[1], item[0]))
    return [(cost, matches) for matches, cost in ordered[:2]]


def _alignments(
    left: Sequence[SideEvent],
    right: Sequence[SideEvent],
    limits: PairingLimits,
) -> tuple[
    list[tuple[float, tuple[tuple[int, int], ...]]],
    list[list[dict[str, Any] | None]],
]:
    n, m = len(left), len(right)
    matrix: list[list[dict[str, Any] | None]] = [[None] * m for _ in range(n)]
    for i, left_event in enumerate(left):
        for j, right_event in enumerate(right):
            matrix[i][j] = _match_features(left_event, right_event, limits)
    dp: list[list[list[tuple[float, tuple[tuple[int, int], ...]]]]] = [
        [[] for _ in range(m + 1)] for _ in range(n + 1)
    ]
    dp[0][0] = [(0.0, ())]
    for i in range(1, n + 1):
        dp[i][0] = [(i * limits.skip_left_cost, ())]
    for j in range(1, m + 1):
        dp[0][j] = [(j * limits.skip_right_cost, ())]
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            candidates: list[tuple[float, tuple[tuple[int, int], ...]]] = []
            feature = matrix[i - 1][j - 1]
            if feature is not None and feature["feasible"]:
                for cost, matches in dp[i - 1][j - 1]:
                    candidates.append(
                        (cost + float(feature["cost"]), matches + ((i - 1, j - 1),))
                    )
            for cost, matches in dp[i - 1][j]:
                candidates.append((cost + limits.skip_left_cost, matches))
            for cost, matches in dp[i][j - 1]:
                candidates.append((cost + limits.skip_right_cost, matches))
            dp[i][j] = _top_two(candidates)
    return dp[n][m], matrix


def _base_result(
    *,
    status: str,
    mode: str,
    pairing_version: str,
    limits: PairingLimits,
    left: Sequence[SideEvent],
    right: Sequence[SideEvent],
    matches: tuple[BilateralMatch, ...] = (),
    unpaired: tuple[UnpairedEvent, ...] = (),
    receipts: Sequence[Mapping[str, Any]] = (),
    blocking_reasons: Sequence[str] = (),
    ambiguity: dict[str, Any] | None = None,
    input_reordered: bool = False,
    duplicate_input_count: int = 0,
) -> PairingResult:
    return PairingResult(
        status=status,
        mode=mode,
        pairing_version=pairing_version,
        algorithm_version=limits.algorithm_version,
        config_version=limits.config_version,
        session_id=limits.session_id
        or (left[0].session_id if left else (right[0].session_id if right else None)),
        set_id=limits.set_id
        or (left[0].set_id if left else (right[0].set_id if right else None)),
        matches=matches,
        unpaired=unpaired,
        receipts=tuple(dict(item) for item in receipts),
        blocking_reasons=tuple(blocking_reasons),
        ambiguity=ambiguity,
        limits=limits.to_dict(),
        input_reordered=input_reordered,
        duplicate_input_count=duplicate_input_count,
    )


def _mark_blocked(
    left: list[SideEvent],
    right: list[SideEvent],
    *,
    cross_reasons: Sequence[str],
    mode: str,
    pairing_version: str,
    limits: PairingLimits,
    input_reordered: bool,
    duplicate_count: int,
) -> PairingResult:
    blocking = sorted(
        {issue for event in (*left, *right) for issue in event.eligibility_issues}
        | set(cross_reasons)
    )
    reason_for: dict[tuple[str, str], str] = {}
    status_for: dict[tuple[str, str], str] = {}
    for event in (*left, *right):
        reasons = list(event.eligibility_issues)
        if not reasons:
            reasons = list(cross_reasons) or ["eligibility_unverified"]
        reason_for[(event.side, event.id)] = reasons[0]
        status_for[(event.side, event.id)] = "unavailable"
    receipts = _unpaired_receipts(
        left,
        right,
        pairing_version=pairing_version,
        mode=mode,
        reason_for=reason_for,
        status_for=status_for,
    )
    unpaired = tuple(
        UnpairedEvent(
            id=event.id,
            revision=event.revision,
            side=event.side,
            reason=reason_for[(event.side, event.id)],
            input_index=index,
        )
        for index, event in enumerate(left)
    ) + tuple(
        UnpairedEvent(
            id=event.id,
            revision=event.revision,
            side=event.side,
            reason=reason_for[(event.side, event.id)],
            input_index=index,
        )
        for index, event in enumerate(right)
    )
    return _base_result(
        status="blocked",
        mode=mode,
        pairing_version=pairing_version,
        limits=limits,
        left=left,
        right=right,
        unpaired=unpaired,
        receipts=receipts,
        blocking_reasons=blocking,
        input_reordered=input_reordered,
        duplicate_input_count=duplicate_count,
    )


def _pair_synchronous(
    left: list[SideEvent],
    right: list[SideEvent],
    *,
    mode: str,
    limits: PairingLimits,
    pairing_version: str,
    input_reordered: bool,
    duplicate_count: int,
) -> PairingResult:
    if not left and not right:
        return _base_result(
            status="empty",
            mode=mode,
            pairing_version=pairing_version,
            limits=limits,
            left=left,
            right=right,
            input_reordered=input_reordered,
            duplicate_input_count=duplicate_count,
        )
    alignments, matrix = _alignments(left, right, limits)
    best_cost, best_matches = alignments[0]
    runner = alignments[1] if len(alignments) > 1 else None
    ambiguity: dict[str, Any] | None = None
    if runner is not None:
        runner_cost, runner_matches = runner
        gap = runner_cost - best_cost
        if gap <= limits.ambiguity_margin + _MATCH_EPS:
            ambiguity = {
                "reason": "near_tied_optimal_alignments",
                "best_cost": best_cost,
                "runner_up_cost": runner_cost,
                "cost_gap": gap,
                "ambiguity_margin": limits.ambiguity_margin,
                "best_alignment": [
                    {"left_id": left[i].id, "right_id": right[j].id}
                    for i, j in best_matches
                ],
                "runner_up_alignment": [
                    {"left_id": left[i].id, "right_id": right[j].id}
                    for i, j in runner_matches
                ],
            }
            # Reject all pair suggestions on a near tie; emit only single-side
            # receipts so A09 cannot materialise an arbitrary one of the two.
            reason_for = {
                (event.side, event.id): "ambiguous_pairing_near_tie"
                for event in (*left, *right)
            }
            status_for = {
                (event.side, event.id): "pending" for event in (*left, *right)
            }
            unpaired = tuple(
                UnpairedEvent(
                    id=e.id,
                    revision=e.revision,
                    side=e.side,
                    reason="ambiguous_pairing_near_tie",
                    input_index=i,
                )
                for i, e in enumerate(left)
            ) + tuple(
                UnpairedEvent(
                    id=e.id,
                    revision=e.revision,
                    side=e.side,
                    reason="ambiguous_pairing_near_tie",
                    input_index=i,
                )
                for i, e in enumerate(right)
            )
            return _base_result(
                status="ambiguous",
                mode=mode,
                pairing_version=pairing_version,
                limits=limits,
                left=left,
                right=right,
                unpaired=unpaired,
                receipts=_unpaired_receipts(
                    left,
                    right,
                    pairing_version=pairing_version,
                    mode=mode,
                    reason_for=reason_for,
                    status_for=status_for,
                ),
                blocking_reasons=("near_tied_optimal_alignments",),
                ambiguity=ambiguity,
                input_reordered=input_reordered,
                duplicate_input_count=duplicate_count,
            )

    accepted: list[BilateralMatch] = []
    matched_left: set[int] = set()
    matched_right: set[int] = set()
    for i, j in best_matches:
        feature = matrix[i][j]
        assert feature is not None
        accepted.append(
            BilateralMatch(
                group_event_id=f"bg-a15-{_next_group_token(pairing_version, left[i], right[j])}",
                pairing_version=pairing_version,
                left_event=left[i],
                right_event=right[j],
                left_index=i,
                right_index=j,
                cost=float(feature["cost"]),
                lag_ms=float(feature["lag_ms"]),
                overlap_ms=float(feature["overlap_ms"]),
                iou=float(feature["iou"]),
            )
        )
        matched_left.add(i)
        matched_right.add(j)

    unpaired_list: list[UnpairedEvent] = []
    for i, event in enumerate(left):
        if i in matched_left:
            continue
        if not right:
            reason = "counterpart_side_empty"
        elif any((matrix[i][j] or {}).get("feasible") for j in range(len(right))):
            reason = "not_selected_by_unique_monotonic_alignment"
        else:
            reason = "no_compatible_counterpart_within_limits"
        unpaired_list.append(
            UnpairedEvent(
                id=event.id,
                revision=event.revision,
                side=event.side,
                reason=reason,
                input_index=i,
            )
        )
    for j, event in enumerate(right):
        if j in matched_right:
            continue
        if not left:
            reason = "counterpart_side_empty"
        elif any((matrix[i][j] or {}).get("feasible") for i in range(len(left))):
            reason = "not_selected_by_unique_monotonic_alignment"
        else:
            reason = "no_compatible_counterpart_within_limits"
        unpaired_list.append(
            UnpairedEvent(
                id=event.id,
                revision=event.revision,
                side=event.side,
                reason=reason,
                input_index=j,
            )
        )

    receipts = [
        _paired_receipt(match, pairing_version=pairing_version, mode=mode)
        for match in accepted
    ]
    reason_for = {(item.side, item.id): item.reason for item in unpaired_list}
    receipts.extend(
        _unpaired_receipts(
            left,
            right,
            pairing_version=pairing_version,
            mode=mode,
            reason_for=reason_for,
            only_keys=set(reason_for),
        )
    )
    # A stable, human-friendly receipt order independent of input arrival.
    receipts.sort(
        key=lambda item: (
            item["payload"].get("pairing_status") != "paired",
            item["payload"].get("member_ids", []),
            item["id"],
        )
    )
    if not accepted:
        status = "unpaired"
    elif not unpaired_list:
        status = "matched"
    else:
        status = "partial"
    return _base_result(
        status=status,
        mode=mode,
        pairing_version=pairing_version,
        limits=limits,
        left=left,
        right=right,
        matches=tuple(accepted),
        unpaired=tuple(unpaired_list),
        receipts=receipts,
        blocking_reasons=("no_feasible_match",)
        if not accepted and (left or right)
        else (),
        input_reordered=input_reordered,
        duplicate_input_count=duplicate_count,
    )


def _pair_alternating(
    left: list[SideEvent],
    right: list[SideEvent],
    *,
    limits: PairingLimits,
    pairing_version: str,
    input_reordered: bool,
    duplicate_count: int,
) -> PairingResult:
    """Independent alternating rule: strict chronological L/R turn adjacency.

    It deliberately does *not* use synchronous max-lag, overlap-IoU or match
    cost thresholds.  A same-side adjacency after a missing packet is an
    ambiguity (which turn lost its counterpart?), never an ordinal hard-pair
    of L_k to R_{k+1}.  A complete strict alternating run is grouped as
    adjacent opposite-side rounds; per-side counts remain A09's business.
    """

    if not (left or right):
        return _base_result(
            status="empty",
            mode="alternating",
            pairing_version=pairing_version,
            limits=limits,
            left=left,
            right=right,
            input_reordered=input_reordered,
            duplicate_input_count=duplicate_count,
        )
    if not left or not right:
        reason = "counterpart_side_empty"
        reason_for = {(e.side, e.id): reason for e in (*left, *right)}
        unpaired = tuple(
            UnpairedEvent(
                id=e.id, revision=e.revision, side=e.side, reason=reason, input_index=i
            )
            for i, e in enumerate(left)
        ) + tuple(
            UnpairedEvent(
                id=e.id, revision=e.revision, side=e.side, reason=reason, input_index=i
            )
            for i, e in enumerate(right)
        )
        return _base_result(
            status="unpaired",
            mode="alternating",
            pairing_version=pairing_version,
            limits=limits,
            left=left,
            right=right,
            unpaired=unpaired,
            receipts=_unpaired_receipts(
                left,
                right,
                pairing_version=pairing_version,
                mode="alternating",
                reason_for=reason_for,
            ),
            blocking_reasons=("counterpart_side_empty",),
            input_reordered=input_reordered,
            duplicate_input_count=duplicate_count,
        )
    timeline = sorted(
        [("left", i, event) for i, event in enumerate(left)]
        + [("right", i, event) for i, event in enumerate(right)],
        key=lambda item: (item[2].start_ms, item[2].end_ms, item[2].side, item[2].id),
    )
    break_at = [
        index
        for index in range(1, len(timeline))
        if timeline[index][0] == timeline[index - 1][0]
    ]
    if break_at:
        reason = "alternating_sequence_break_not_safely_pairable"
        ambiguity = {
            "reason": reason,
            "break_after_timeline_positions": break_at,
            "timeline": [
                {
                    "side": side,
                    "id": event.id,
                    "revision": event.revision,
                    "start_ms": event.start_ms,
                }
                for side, _index, event in timeline
            ],
        }
        unpaired = tuple(
            UnpairedEvent(
                id=event.id,
                revision=event.revision,
                side=event.side,
                reason=reason,
                input_index=index,
            )
            for i, event in enumerate(left)
            for index in (i,)
        ) + tuple(
            UnpairedEvent(
                id=event.id,
                revision=event.revision,
                side=event.side,
                reason=reason,
                input_index=index,
            )
            for i, event in enumerate(right)
            for index in (i,)
        )
        reason_for = {(e.side, e.id): reason for e in (*left, *right)}
        status_for = {(e.side, e.id): "pending" for e in (*left, *right)}
        return _base_result(
            status="ambiguous",
            mode="alternating",
            pairing_version=pairing_version,
            limits=limits,
            left=left,
            right=right,
            unpaired=unpaired,
            receipts=_unpaired_receipts(
                left,
                right,
                pairing_version=pairing_version,
                mode="alternating",
                reason_for=reason_for,
                status_for=status_for,
            ),
            blocking_reasons=(reason,),
            ambiguity=ambiguity,
            input_reordered=input_reordered,
            duplicate_input_count=duplicate_count,
        )
    overlap_violation = None
    for index in range(len(timeline) - 1):
        prev = timeline[index][2]
        nxt = timeline[index + 1][2]
        overlap = prev.end_ms - nxt.start_ms
        if overlap > limits.alternating_max_overlap_ms + _MATCH_EPS:
            overlap_violation = (index, prev, nxt, overlap)
            break
    if overlap_violation is not None:
        reason = "alternating_turns_overlap_mode_suspect"
        reason_for = {(e.side, e.id): reason for e in (*left, *right)}
        status_for = {(e.side, e.id): "unavailable" for e in (*left, *right)}
        unpaired = tuple(
            UnpairedEvent(
                id=e.id, revision=e.revision, side=e.side, reason=reason, input_index=i
            )
            for i, e in enumerate(left)
        ) + tuple(
            UnpairedEvent(
                id=e.id, revision=e.revision, side=e.side, reason=reason, input_index=i
            )
            for i, e in enumerate(right)
        )
        return _base_result(
            status="blocked",
            mode="alternating",
            pairing_version=pairing_version,
            limits=limits,
            left=left,
            right=right,
            unpaired=unpaired,
            receipts=_unpaired_receipts(
                left,
                right,
                pairing_version=pairing_version,
                mode="alternating",
                reason_for=reason_for,
                status_for=status_for,
            ),
            blocking_reasons=(reason,),
            input_reordered=input_reordered,
            duplicate_input_count=duplicate_count,
        )

    matches: list[BilateralMatch] = []
    unmatched_reason: dict[tuple[str, str], str] = {}
    for pos in range(0, len(timeline) - 1, 2):
        side_a, index_a, event_a = timeline[pos]
        side_b, index_b, event_b = timeline[pos + 1]
        if side_a == side_b:
            continue
        if side_a == "left":
            li, le = index_a, event_a
            ri, re_ = index_b, event_b
        else:
            li, le = index_b, event_b
            ri, re_ = index_a, event_a
        feature = _match_features(le, re_, limits)
        matches.append(
            BilateralMatch(
                group_event_id=f"bg-a15-{_next_group_token(pairing_version, le, re_)}",
                pairing_version=pairing_version,
                left_event=le,
                right_event=re_,
                left_index=li,
                right_index=ri,
                cost=0.0,
                lag_ms=float(le.onset_ms if le.onset_ms is not None else le.start_ms)
                - float(re_.onset_ms if re_.onset_ms is not None else re_.start_ms),
                overlap_ms=float(feature["overlap_ms"]),
                iou=float(feature["iou"]),
            )
        )
    if len(timeline) % 2 == 1:
        side_tail, index_tail, event_tail = timeline[-1]
        unmatched_reason[(side_tail, event_tail.id)] = "no_alternating_counterpart_tail"
    matched_keys = {("left", match.left_event.id) for match in matches} | {
        ("right", match.right_event.id) for match in matches
    }
    for event in (*left, *right):
        if (event.side, event.id) not in matched_keys and (
            event.side,
            event.id,
        ) not in unmatched_reason:
            unmatched_reason[(event.side, event.id)] = (
                "not_selected_by_alternating_rule"
            )
    reason_by_key = {
        ("left", match.left_event.id): "paired_alternating_round" for match in matches
    }
    reason_by_key.update(
        {
            ("right", match.right_event.id): "paired_alternating_round"
            for match in matches
        }
    )
    receipts = [
        _paired_receipt(match, pairing_version=pairing_version, mode="alternating")
        for match in matches
    ]
    unmatched_events = [
        event for event in (*left, *right) if (event.side, event.id) in unmatched_reason
    ]
    for event in unmatched_events:
        receipts.append(
            _unpaired_receipt(
                event,
                pairing_version=pairing_version,
                mode="alternating",
                reason=unmatched_reason[(event.side, event.id)],
                status="available",
            )
        )
    # A09-safe ordering is not semantically relevant; keep chronological.
    receipts.sort(
        key=lambda item: (
            item["payload"].get("pairing_status") != "paired",
            item["payload"].get("member_ids", []),
            item["id"],
        )
    )
    unpaired = tuple(
        UnpairedEvent(
            id=e.id,
            revision=e.revision,
            side=e.side,
            reason=unmatched_reason[(e.side, e.id)],
            input_index=(i if e.side == "left" else i),
        )
        for i, e in enumerate(left)
        if (e.side, e.id) in unmatched_reason
    ) + tuple(
        UnpairedEvent(
            id=e.id,
            revision=e.revision,
            side=e.side,
            reason=unmatched_reason[(e.side, e.id)],
            input_index=i,
        )
        for i, e in enumerate(right)
        if (e.side, e.id) in unmatched_reason
    )
    status = (
        "matched"
        if matches and not unpaired
        else ("partial" if matches else "unpaired")
    )
    return _base_result(
        status=status,
        mode="alternating",
        pairing_version=pairing_version,
        limits=limits,
        left=left,
        right=right,
        matches=tuple(matches),
        unpaired=unpaired,
        receipts=receipts,
        blocking_reasons=("no_alternating_counterpart",)
        if not matches and (left or right)
        else (),
        input_reordered=input_reordered,
        duplicate_input_count=duplicate_count,
    )


def pair_bilateral(
    left: Iterable[Any] | Mapping[str, Any] | None,
    right: Iterable[Any] | Mapping[str, Any] | None,
    mode: str = "synchronous",
    limits: Mapping[str, Any] | PairingLimits | None = None,
) -> PairingResult:
    """Pair independently detected left/right upper-arm events one-to-one.

    Parameters
    ----------
    left, right:
        Iterables (or one mapping) of A09-style side records or dataclasses
        exposing ``to_dict``.  Required identity/timing: ``id``, integer
        ``revision >= 1``, ``side``, non-empty integer-valid [
        ``start_ms,end_ms)``.  Required eligibility evidence: canonical
        ``body_site="upper_arm"``, node-specific ``calibration_id`` +
        ``calibration_version`` + ``reference_id``, one shared
        ``clock_group_id`` verified by A02/L1, ``session_id``, ``set_id`` and
        ``countable=True``.  A09 ``RepetitionEvent.to_dict()`` can be wrapped
        as ``{"event": event, "calibration_id": ..., ...}`` to attach metadata
        without modifying A09.  Optional movement timing fields: ``onset_ms``
        (defaults to ``start_ms``), ``top_entry_ms``/``peak_ms``,
        ``top_exit_ms``, ``rom``.
    mode:
        ``"synchronous"`` uses the monotone DP with max timing deviation,
        overlap, match/skip costs and ambiguity margin.  ``"alternating"``
        switches to the independent strict chronological turn rule (no sync
        max-lag / cost thresholds).
    limits:
        ``None`` reads ``configs/A15/coordination.v1.json``.  A mapping
        overrides named numeric thresholds and may assert ``session_id`` /
        ``set_id`` / ``clock_group_id``.  Unknown keys are rejected.

    Returns
    -------
    PairingResult
        All values are session-timeline ms on the left-minus-right convention.
        ``receipts`` are A01 Evidence suggestions for
        ``RepetitionLedger.ingest_pairing_receipts``.  A near tie yields
        ``status="ambiguous"``, zero accepted matches, and single-member
        unpaired receipts only.  Structural errors raise
        :class:`CoordinationInputError`; evidence gaps block rather than guess.
    """

    canonical = canonical_mode(mode)
    resolved = resolve_limits(limits)
    left_norm, left_dupes = _normalize_side(
        left, expected_side="left", mode=canonical, limits=resolved
    )
    right_norm, right_dupes = _normalize_side(
        right, expected_side="right", mode=canonical, limits=resolved
    )
    duplicate_count = left_dupes + right_dupes
    left_ids = {event.id for event in left_norm}
    right_ids = {event.id for event in right_norm}
    if left_ids & right_ids:
        raise CoordinationInputError(
            "a side member id may appear on only one side: "
            + ", ".join(sorted(left_ids & right_ids)),
            code="duplicate_member_id_across_sides",
        )

    left_sorted = sorted(
        left_norm, key=lambda e: (e.start_ms, e.end_ms, e.id, e.revision)
    )
    right_sorted = sorted(
        right_norm, key=lambda e: (e.start_ms, e.end_ms, e.id, e.revision)
    )
    input_reordered = [e.id for e in left_sorted] != [e.id for e in left_norm] or [
        e.id for e in right_sorted
    ] != [e.id for e in right_norm]

    # Cross-record assertions that are not visible on an individual event.
    cross_reasons: set[str] = set()
    for attr, code in (
        ("session_id", "session_ids_not_comparable"),
        ("set_id", "set_ids_not_comparable"),
        ("clock_group_id", "clock_domains_not_comparable"),
    ):
        present = {
            getattr(e, attr)
            for e in (*left_sorted, *right_sorted)
            if getattr(e, attr) is not None
        }
        if len(present) > 1:
            cross_reasons.add(code)
    left_calibrations = {
        e.calibration_id for e in left_sorted if e.calibration_id is not None
    }
    right_calibrations = {
        e.calibration_id for e in right_sorted if e.calibration_id is not None
    }
    left_references = {
        e.reference_id for e in left_sorted if e.reference_id is not None
    }
    right_references = {
        e.reference_id for e in right_sorted if e.reference_id is not None
    }
    if left_calibrations & right_calibrations:
        cross_reasons.add("calibration_not_independent_across_sides")
    if left_references & right_references:
        cross_reasons.add("reference_not_independent_across_sides")
    for code, attr in (
        ("session_context_mismatch", "session_id"),
        ("set_context_mismatch", "set_id"),
        ("clock_context_mismatch", "clock_group_id"),
    ):
        expected = getattr(resolved, attr)
        if expected is not None and any(
            getattr(e, attr) != expected for e in (*left_sorted, *right_sorted)
        ):
            cross_reasons.add(code)

    pairing_version = f"{resolved.algorithm_version}:{_result_digest(left_sorted, right_sorted, mode=canonical, limits=resolved)}"
    any_ineligible = any(e.eligibility_issues for e in (*left_sorted, *right_sorted))
    if any_ineligible or cross_reasons:
        return _mark_blocked(
            left_sorted,
            right_sorted,
            cross_reasons=sorted(cross_reasons),
            mode=canonical,
            pairing_version=pairing_version,
            limits=resolved,
            input_reordered=input_reordered,
            duplicate_count=duplicate_count,
        )
    if canonical == "alternating":
        return _pair_alternating(
            left_sorted,
            right_sorted,
            limits=resolved,
            pairing_version=pairing_version,
            input_reordered=input_reordered,
            duplicate_count=duplicate_count,
        )
    return _pair_synchronous(
        left_sorted,
        right_sorted,
        mode="synchronous",
        limits=resolved,
        pairing_version=pairing_version,
        input_reordered=input_reordered,
        duplicate_count=duplicate_count,
    )


__all__ = ["pair_bilateral"]
