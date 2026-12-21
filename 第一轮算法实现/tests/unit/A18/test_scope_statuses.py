"""scope 状态语义：通过的仅是 contracts/baseline；后四个未交付 scope 一律 not_run。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.integration.a18_acceptance.runner import run_acceptance, run_scope

ROOT = Path(__file__).resolve().parents[3]
RULES = json.loads((ROOT / "configs/A18/acceptance_rules.v1.json").read_text(encoding="utf-8"))


def test_all_scope_statuses_and_totals():
    result = run_acceptance(include_timestamp=False)
    assert result["scope_status"] == {
        "contracts": "pass",
        "baseline": "pass",
        "causal": "not_run",
        "integration": "not_run",
        "parity": "not_run",
        "support": "not_run",
    }
    assert result["totals"] == {
        "checks": 66,
        "pass": 22,
        "fail": 0,
        "blocked": 0,
        "not_run": 44,
        "not_applicable": 0,
    }
    assert result["exit_code"] == 0
    assert result["defects"] == []


@pytest.mark.parametrize("scope", ["causal", "integration", "parity", "support"])
def test_not_run_scopes_are_explicit_and_never_counted_as_pass(scope):
    result = run_scope(scope)
    assert result["status"] == "not_run"
    assert result["summary"]["pass"] == 0
    assert result["summary"]["not_run"] == result["summary"]["total"]
    for check in result["checks"]:
        assert check["status"] == "not_run"
        assert check["actual"] is None
        assert check["reason"]
        assert check["missing_upstream"], check["id"]
        assert check["expected"] is not None, check["id"]


def test_every_rule_id_has_exactly_one_check_and_owner():
    for scope in ("contracts", "baseline", "causal", "integration", "parity", "support"):
        ids = [c["id"] for c in RULES["scopes"][scope]["checks"]]
        assert len(ids) == len(set(ids))
        result = run_scope(scope)
        assert [c["id"] for c in result["checks"]] == ids
        assert all(c["owner"] for c in result["checks"])
        assert all(c["requirement"] for c in result["checks"])


def test_only_the_two_implemented_scopes_are_pass_capable_this_round():
    result = run_acceptance(include_timestamp=False)
    assert {s for s, st in result["scope_status"].items() if st == "pass"} == {"contracts", "baseline"}
    assert "contracts/baseline" in result["combining"]
    assert "未运行" in result["scopes"]["causal"]["status_zh"]
