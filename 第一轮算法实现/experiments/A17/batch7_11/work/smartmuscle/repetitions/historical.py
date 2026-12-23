"""Read-only replay of the historical offline split baseline (batch 4 evidence).

This module reproduces the scoring of ``06_算法研究与复算/复算长段拆分.py`` on
the saved predictions in
``05_训练数据与评估/五动作成品数据与评估/评估/事件匹配明细.csv``.  It is an
offline research check only: it uses the historical (unprotected) split rule
and never a deployment decision.
"""

from __future__ import annotations

import csv
from collections import defaultdict
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

from .splitting import flex_gaps_from_intervals, historical_split_interval

HISTORICAL_EVENT_DETAIL = (
    "05_训练数据与评估/五动作成品数据与评估/评估/事件匹配明细.csv"
)
HISTORICAL_SPLIT_CSV = "06_算法研究与复算/长段拆分对照.csv"
MAIN_MODE = "EMG+IMU+FLEX"


def read_event_detail(path: str | Path) -> list[dict[str, str]]:
    with Path(path).open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


def _group(rows: Iterable[Mapping[str, str]], main_mode: str):
    predictions: dict[tuple[str, str], dict[str, list[tuple[int, int]]]] = defaultdict(
        lambda: defaultdict(list)
    )
    references: dict[tuple[str, str], list[tuple[int, int]]] = defaultdict(list)
    for row in rows:
        key = (row["subject"], row["exercise"])
        mode = row["mode"]
        if row.get("pred_on_ms"):
            predictions[key][mode].append((int(float(row["pred_on_ms"])), int(float(row["pred_off_ms"]))))
        if mode == main_mode and row.get("ref_on_ms"):
            references[key].append((int(float(row["ref_on_ms"])), int(float(row["ref_off_ms"]))))
    return predictions, references


def _score(truth: Sequence[tuple[int, int]], out: Sequence[tuple[int, int]], tolerance_ms: int) -> dict[str, int]:
    """Greedy start-tolerance matching identical to the reference ``score``."""

    pairs = sorted(
        (abs(a - c), i, j)
        for i, (a, _) in enumerate(truth)
        for j, (c, _) in enumerate(out)
        if abs(a - c) <= tolerance_ms
    )
    seen: set[int] = set()
    used: set[int] = set()
    errors: list[int] = []
    for _, i, j in pairs:
        if i not in seen and j not in used:
            seen.add(i)
            used.add(j)
            errors.append(abs(truth[i][1] - out[j][1]))
    n = len(truth)
    p = len(out)
    tp = len(errors)
    good = sum(1 for error in errors if error <= tolerance_ms)
    return {
        "n_ref": n,
        "n_pred": p,
        "start_tp": tp,
        "start_fn": n - tp,
        "start_fp": p - tp,
        "double_boundary_tp": good,
        "double_boundary_fn": n - good,
        "double_boundary_fp": p - good,
        "end_error_gt_1000": sum(1 for error in errors if error > 1000),
        "count_err": abs(p - n),
    }


def _ratio(num: int, den: int) -> float | None:
    return None if den == 0 else num / den


def _metrics(total: Mapping[str, int]) -> dict[str, Any]:
    n = total["n_ref"]
    p = total["n_pred"]
    tp = total["start_tp"]
    good = total["double_boundary_tp"]
    return {
        **dict(total),
        "start_f1": _ratio(2 * tp, n + p),
        "double_boundary_f1": _ratio(2 * good, n + p),
    }


def replay_historical_split(
    rows: Sequence[Mapping[str, str]],
    *,
    main_mode: str = MAIN_MODE,
    helper_modes: Sequence[str] = ("FLEX",),
    tolerance_ms: int = 500,
    min_subsegment_ms: float = 500.0,
) -> dict[str, Any]:
    """Recompute before/after counts for the saved predictions (no writing)."""

    predictions, references = _group(rows, main_mode)
    before = defaultdict(int)
    after = defaultdict(int)
    for key, by_mode in predictions.items():
        main = sorted(by_mode.get(main_mode, []))
        truth = sorted(references.get(key, []))
        for name, value in _score(truth, main, tolerance_ms).items():
            before[name] += value
        helper_intervals = [sorted(by_mode.get(mode, [])) for mode in helper_modes]
        gaps_list = []
        for sequence in helper_intervals:
            gaps_list.extend(flex_gaps_from_intervals(sequence))
        gaps = sorted(gaps_list, key=lambda gap: (gap.start_ms, gap.end_ms))
        split_events: list[tuple[int, int]] = []
        for start, end in main:
            result = historical_split_interval(start, end, gaps, min_subsegment_ms=min_subsegment_ms)
            split_events.extend(result.segments)
        for name, value in _score(truth, sorted(split_events), tolerance_ms).items():
            after[name] += value

    result = {
        "main_mode": main_mode,
        "helper_modes": list(helper_modes),
        "tolerance_ms": tolerance_ms,
        "min_subsegment_ms": min_subsegment_ms,
        "n_sessions": len(predictions),
        "before": _metrics(before),
        "after": _metrics(after),
        "expected": {
            "before_n_pred": 3079,
            "after_n_pred": 3139,
            "after_double_boundary_tp": 3106,
        },
    }
    for block in ("before", "after"):
        result[block]["count_mae"] = result[block]["count_err"] / len(predictions) if predictions else None
    return result


def check_expected(result: Mapping[str, Any]) -> bool:
    return (
        result["before"]["n_pred"] == 3079
        and result["after"]["n_pred"] == 3139
        and result["after"]["double_boundary_tp"] == 3106
        and result["after"]["start_fn"] == 34
        and result["after"]["start_fp"] == 0
    )


__all__ = [
    "HISTORICAL_EVENT_DETAIL",
    "HISTORICAL_SPLIT_CSV",
    "read_event_detail",
    "replay_historical_split",
    "check_expected",
]
