"""A18 独立匹配器的最小反例与错误行为。期望值来自手算/规则推演 fixture。"""

from __future__ import annotations

import ast
import json
from pathlib import Path

import pytest

from tests.integration.a18_acceptance.matcher import (
    AcceptanceMatchError,
    match_events_independent,
)

CASES = json.loads(
    (
        Path(__file__).resolve().parents[3]
        / "tests/fixtures/acceptance/expected/matcher_cases.v1.json"
    ).read_text(encoding="utf-8")
)


def _close(a, b):
    if isinstance(a, (int, float)) and isinstance(b, (int, float)) and not isinstance(a, bool):
        return a == pytest.approx(b, abs=1e-9)
    return a == b


@pytest.mark.parametrize("case", CASES["cases"], ids=lambda c: c["id"])
def test_matcher_counterexample_expectations(case):
    kwargs = {}
    if "start_tolerance_ms" in case:
        kwargs["start_tolerance_ms"] = case["start_tolerance_ms"]
    if "end_tolerance_ms" in case:
        kwargs["end_tolerance_ms"] = case["end_tolerance_ms"]
    result = match_events_independent(
        case["references"], case["predictions"], require_class=case.get("require_class"), **kwargs
    )
    for key, expected in case.get("expected_counts", {}).items():
        assert result.counts[key] == expected, (case["id"], key)
    for expected_row in case.get("expected_rows", []):
        ri, pi = expected_row.get("reference_index"), expected_row.get("prediction_index")
        found = [
            row
            for row in result.rows
            if row["reference_index"] == ri and row["prediction_index"] == pi
        ]
        assert len(found) == 1, (case["id"], ri, pi, found)
        got = found[0]
        for key, expected in expected_row.items():
            if key in ("reference_index", "prediction_index"):
                continue
            assert _close(got.get(key), expected), (case["id"], key, got.get(key), expected)
    for key, pair in case.get("expected_f1_numerator_denominator", {}).items():
        block = result.f1[key]
        assert [block["numerator"], block["denominator"]] == pair, (case["id"], key)
    for key in case.get("expected_f1_null", []):
        block = result.f1[key]
        assert block["value"] is None and block["reason"] == "denominator_zero", (case["id"], key)


@pytest.mark.parametrize("case", CASES["error_cases"], ids=lambda c: c["id"])
def test_matcher_error_codes(case):
    kwargs = {}
    if "start_tolerance_ms" in case:
        kwargs["start_tolerance_ms"] = case["start_tolerance_ms"]
    with pytest.raises(AcceptanceMatchError) as info:
        match_events_independent(case["references"], case["predictions"], **kwargs)
    assert info.value.code == case["expected_error"]


def test_nonfinite_and_bool_times_are_rejected():
    with pytest.raises(AcceptanceMatchError) as info:
        match_events_independent(
            [{"reference_id": "r", "start_ms": float("nan"), "end_ms": 2000}], []
        )
    assert info.value.code == "invalid_event_time"
    with pytest.raises(AcceptanceMatchError) as info:
        match_events_independent(
            [{"reference_id": "r", "start_ms": True, "end_ms": 2000}], []
        )
    assert info.value.code == "invalid_event_time"


def test_negative_end_tolerance_rejected():
    with pytest.raises(AcceptanceMatchError) as info:
        match_events_independent([], [], end_tolerance_ms=-0.001)
    assert info.value.code == "invalid_tolerance"


def test_no_class_inputs_means_joint_is_unavailable_not_zero():
    result = match_events_independent(
        [{"reference_id": "r", "start_ms": 1000, "end_ms": 2000}],
        [{"prediction_id": "p", "start_ms": 1000, "end_ms": 2000}],
    )
    assert result.class_scored is False
    assert result.f1["joint"] is None
    assert result.counts["joint_tp"] is None
    assert result.counts["joint_fn"] is None
    assert result.counts["double_boundary_tp"] == 1


def test_rows_keep_signed_errors_and_no_zero_fill():
    result = match_events_independent(
        [{"reference_id": "r", "start_ms": 1000, "end_ms": 2000, "class_label": "curl"}],
        [{"prediction_id": "p", "start_ms": 400, "end_ms": 500, "predicted_class": "curl"}],
    )
    fn = next(row for row in result.rows if row["status"] == "fn")
    fp = next(row for row in result.rows if row["status"] == "fp")
    for row in (fn, fp):
        assert row["start_error_ms"] is None and row["end_error_ms"] is None
        assert row["boundary_ok"] is None and row["joint_success"] is False

    result = match_events_independent(
        [{"reference_id": "r", "start_ms": 1000, "end_ms": 2000, "class_label": "curl"}],
        [{"prediction_id": "p", "start_ms": 1100, "end_ms": 1900, "predicted_class": "curl"}],
    )
    row = next(row for row in result.rows if row["status"] == "tp")
    assert row["start_error_ms"] == 100.0 and row["end_error_ms"] == -100.0


def test_matcher_and_baseline_modules_do_not_import_a03_or_business_layers():
    base = Path(__file__).resolve().parents[3] / "tests/integration/a18_acceptance"
    forbidden = {"evaluation", "datasets", "smartmuscle"}
    for name in ("matcher.py", "baseline_acceptance.py"):
        tree = ast.parse((base / name).read_text(encoding="utf-8"))
        imported: set[str] = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imported.update(alias.name.split(".")[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imported.add(node.module.split(".")[0])
        assert not (imported & forbidden), (name, imported & forbidden)
