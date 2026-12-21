"""A18 独立验收入口的端到端 CLI 测试（从 E 以 python -B -m 启动）。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _run(*args: str, cwd: Path = ROOT):
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, "-B", "-m", "tests.integration.a18_acceptance", *args],
        cwd=str(cwd), env=env, capture_output=True, text=True, timeout=180,
    )


def test_list_scopes_uses_frozen_scope_names():
    proc = _run("--list-scopes")
    assert proc.returncode == 0, proc.stderr
    assert proc.stdout.split() == ["contracts", "baseline", "causal", "integration", "parity", "support"]


def test_cli_contracts_and_baseline_pass_and_write_three_files(tmp_path):
    out = tmp_path / "out"
    proc = _run("--scope", "contracts", "baseline", "--out", str(out))
    assert proc.returncode == 0, (proc.stdout, proc.stderr)
    assert (out / "acceptance_result.json").is_file()
    assert (out / "acceptance_summary.md").is_file()
    assert (out / "defects.json").is_file()
    data = json.loads((out / "acceptance_result.json").read_text(encoding="utf-8"))
    assert data["scope_status"] == {"contracts": "pass", "baseline": "pass"}
    assert data["totals"]["pass"] == 22
    assert data["totals"]["not_run"] == 0
    assert data["exit_code"] == 0
    assert json.loads((out / "defects.json").read_text(encoding="utf-8")) == []
    assert "通过" in (out / "acceptance_summary.md").read_text(encoding="utf-8")


def test_cli_all_reports_unrun_scopes_with_exit_zero():
    proc = _run("--scope", "all")
    assert proc.returncode == 0, proc.stderr
    assert "causal" in proc.stdout and "未运行" in proc.stdout
    assert "not_run=44" in proc.stdout
    assert "TOTAL checks=66" in proc.stdout


def test_cli_unknown_scope_exits_2():
    proc = _run("--scope", "not-a-scope")
    assert proc.returncode == 2
    assert "unknown_scope" in proc.stderr


def test_cli_default_all_and_json_flag_is_valid_json():
    proc = _run("--json")
    assert proc.returncode == 0, proc.stderr
    start = proc.stdout.index("{")
    data = json.loads(proc.stdout[start:])
    assert data["acceptance_version"] == "A18-B2-R1"
    assert data["selected_scopes"] == [
        "contracts", "baseline", "causal", "integration", "parity", "support"
    ]
    assert data["defect_count"] == 0
