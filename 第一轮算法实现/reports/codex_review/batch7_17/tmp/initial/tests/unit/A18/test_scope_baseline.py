"""baseline scope：A18 独立重算 A03 保存预测与期望值（不使用 A03 配对逻辑）。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from tests.integration.a18_acceptance.runner import run_scope

ROOT = Path(__file__).resolve().parents[3]


def test_baseline_scope_passes_12_of_12():
    result = run_scope("baseline")
    assert result["status"] == "pass", [
        (c["id"], c["status"], c.get("first_deviation")) for c in result["checks"] if c["status"] != "pass"
    ]
    assert result["summary"] == {
        "total": 12, "pass": 12, "fail": 0, "blocked": 0, "not_run": 0, "not_applicable": 0
    }
    assert result["defects"] == []


def test_frozen_baseline_numbers_from_task_book_and_independent_match():
    result = run_scope("baseline")
    checks = {check["id"]: check for check in result["checks"]}
    assert checks["BL-02"]["actual"] == {"FLEX": 3092, "三路": 3079, "三路加FLEX拆分": 3139}
    assert checks["BL-03"]["actual"] == {
        "n_ref": 3173,
        "n_pred": 3139,
        "start_matched": 3139,
        "double_boundary_tp": 3106,
        "tail": 33,
        "joint_tp": 3052,
    }
    f1 = checks["BL-04"]["actual"]
    assert [f1["start"]["numerator"], f1["start"]["denominator"]] == [6278, 6312]
    assert [f1["double_boundary"]["numerator"], f1["double_boundary"]["denominator"]] == [6212, 6312]
    assert [f1["joint"]["numerator"], f1["joint"]["denominator"]] == [6104, 6312]
    assert checks["BL-06"]["actual"] == {"checked": 9310, "mismatches": 0, "missing": 0}
    assert checks["BL-07"]["actual"] == {
        "fold_count": 20,
        "test_count_each": 5,
        "fold0_test_rows": [2, 22, 42, 62, 82],
        "a03_mismatches": [],
    }
    assert checks["BL-08"]["actual"]["joint_tp_delta_sum"] == 109
    assert checks["BL-08"]["actual"]["conservation_ok"] is True
    assert checks["BL-09"]["actual"]["mismatches"] == 0
    assert checks["BL-10"]["actual"]["mismatches"] == 0
    assert checks["BL-10"]["actual"]["given_mismatches"] == 0


def test_per_fold_values_cover_all_20_subjects_and_sum_to_overall():
    result = run_scope("baseline")
    checks = {check["id"]: check for check in result["checks"]}
    assert checks["BL-08"]["actual"]["folds"] == 20
    golden = json.loads(
        (ROOT / "tests/fixtures/acceptance/expected/baseline_golden.v1.json").read_text(encoding="utf-8")
    )
    folds = golden["folds"]
    assert len(folds) == 20
    assert [f["held_out_subject"] for f in folds] == sorted(f["held_out_subject"] for f in folds)
    assert sum(f["main_BP"]["joint_tp"] for f in folds) == 3052
    assert sum(f["three_route_BP"]["joint_tp"] for f in folds) == 2943
    assert sum(f["joint_tp_delta_main_minus_three_route"] for f in folds) == 109


def test_baseline_scope_does_not_load_a03_or_business_modules_in_clean_process():
    code = (
        "import sys;"
        "from tests.integration.a18_acceptance.runner import run_scope;"
        "r=run_scope('baseline');"
        "assert r['status']=='pass', r['status'];"
        "forbidden={'evaluation','datasets','smartmuscle'};"
        "loaded=sorted(forbidden & set(sys.modules));"
        "assert not loaded, loaded;"
        "print('clean-baseline-ok')"
    )
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    proc = subprocess.run(
        [sys.executable, "-B", "-c", code], cwd=str(ROOT), env=env,
        capture_output=True, text=True, timeout=120,
    )
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert "clean-baseline-ok" in proc.stdout


def test_golden_input_fingerprints_are_pinned_to_inputs():
    golden = json.loads(
        (ROOT / "tests/fixtures/acceptance/expected/baseline_golden.v1.json").read_text(encoding="utf-8")
    )
    assert set(golden["inputs"]) == {
        "references", "sessions", "auto_predictions", "historical_auto_table",
        "given_predictions", "given_metrics",
    }
    for info in golden["inputs"].values():
        assert len(info["sha256"]) == 64
        assert info["rows"] > 0
