"""A18 验收自身的回归：结果确定性、golden 可重建、篡改期望会产生缺陷单。"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

from tests.integration.a18_acceptance import baseline_acceptance
from tests.integration.a18_acceptance.runner import run_acceptance, run_scope

ROOT = Path(__file__).resolve().parents[2]


def test_run_acceptance_is_deterministic_without_timestamp():
    a = run_acceptance(include_timestamp=False)
    b = run_acceptance(include_timestamp=False)
    assert a == b
    assert a["totals"]["checks"] == 66
    assert a["defect_count"] == 0


def test_expected_values_regenerate_byte_identically():
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", "experiments/A18/batch2_round1/build_expected.py"],
        cwd=str(ROOT), env=env, capture_output=True, text=True, timeout=180,
    )
    assert proc.returncode == 0, (proc.stdout[-2000:], proc.stderr[-2000:])
    assert "DIFF" not in proc.stdout and "MISSING" not in proc.stdout
    assert proc.stdout.count("OK ") == 9


def test_tampered_expected_value_produces_defect_with_required_fields(monkeypatch):
    real_load = baseline_acceptance.load_json

    def tampered(path):
        data = real_load(path)
        if Path(path).name == "baseline_golden.v1.json":
            data = copy.deepcopy(data)
            data["historical"]["task_numbers"]["double_boundary_tp"] = 99999
        return data

    monkeypatch.setattr(baseline_acceptance, "load_json", tampered)
    result = run_scope("baseline")
    assert result["status"] == "fail"
    failed_ids = [c["id"] for c in result["checks"] if c["status"] == "fail"]
    assert failed_ids == ["BL-03"]
    assert len(result["defects"]) == 1
    defect = result["defects"][0]
    for key in (
        "id", "severity", "scope", "check_id", "title", "input", "command",
        "expected", "actual", "first_deviation", "impact", "owner", "regression",
    ):
        assert key in defect and defect[key] is not None, key
    assert defect["severity"] == "high"
    assert defect["owner"] == "A03"
    assert defect["status"] == "open"
    assert defect["expected"]["double_boundary_tp"] == 99999
    assert defect["actual"]["double_boundary_tp"] == 3106
    assert defect["first_deviation"] == {"double_boundary_tp": [99999, 3106]}


def test_tampering_one_matcher_input_breaks_the_fixed_boundary_claim():
    # 最小反例：把 M-02 的 pred.start 从 1500 改成 1500.001，500ms 含等号不再成立
    from tests.integration.a18_acceptance.matcher import match_events_independent

    ref = [{"reference_id": "r", "start_ms": 1000, "end_ms": 2000, "class_label": "curl"}]
    ok = match_events_independent(
        ref, [{"prediction_id": "p", "start_ms": 1500, "end_ms": 2500, "predicted_class": "curl"}],
        require_class=True,
    )
    bad = match_events_independent(
        ref, [{"prediction_id": "p", "start_ms": 1500.001, "end_ms": 2500, "predicted_class": "curl"}],
        require_class=True,
    )
    assert ok.counts["double_boundary_tp"] == 1 and ok.rows[0]["status"] == "tp"
    assert bad.counts["double_boundary_tp"] == 0 and bad.counts["start_matched"] == 0
    assert [row["status"] for row in bad.rows] == ["fn", "fp"]
    assert bad.rows[0]["start_error_ms"] is None and bad.rows[1]["end_error_ms"] is None
