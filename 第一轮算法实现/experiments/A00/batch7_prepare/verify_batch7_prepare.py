#!/usr/bin/env python3
"""Recompute and verify A00 batch-7 preparation vectors against current Python.

Run from E:
  PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_prepare/verify_batch7_prepare.py

Writes verification_result.v1.json under the same directory when --write is given.
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_batch7_prepare as B  # noqa: E402


def _norm(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False))


def _load(name: str) -> Any:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def _approx_equal(a: Any, b: Any) -> bool:
    """Deep compare with declared tolerance for floats (probs vary by ~1 ulp)."""

    if isinstance(a, bool) or isinstance(b, bool):
        return a is b
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        return math.isclose(float(a), float(b), rel_tol=1e-9, abs_tol=1e-12)
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_approx_equal(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(_approx_equal(x, y) for x, y in zip(a, b))
    return a == b


def verify_all() -> dict[str, Any]:
    fixed_input = _load("fixed_replay_input.v1.json")
    expected = _load("python_expected_outputs.v1.json")
    inventory = _load("frozen_source_models.v1.json")
    status = _load("contract_dependency_status.v1.json")
    input_sha = B.sha_file(HERE / "fixed_replay_input.v1.json")
    checks: dict[str, bool] = {}
    checks["fixed_replay_input_sha_matches_expected_pointer"] = (
        expected["fixed_replay_input_sha256"] == input_sha
    )
    checks["decode_matches_current_python"] = _approx_equal(
        _norm(B.expected_decode(fixed_input["a02_decode"]["line"])),
        expected["nodes"]["a02_decode"],
    )
    a07_fixture = json.loads(
        (E / "experiments/A07/fixed_vectors/js_parity_input.json").read_text(encoding="utf-8")
    )
    checks["a07_filter_matches_current_python"] = _approx_equal(
        _norm(B.expected_a07_filter(a07_fixture)), expected["nodes"]["a07_filter"]
    )
    sample = json.loads(
        (E / "experiments/A07/samples/a10_whole_session_feature_sample.v1.json").read_text(encoding="utf-8")
    )
    checks["a10_whole_session_features_and_classification_match"] = _approx_equal(
        _norm(B.expected_a10_whole_session(sample)),
        expected["nodes"]["a07_whole_session_features_and_a10_classification"],
    )
    checks["a08_7_modes_match_current_python"] = _approx_equal(
        _norm(B.expected_a08(fixed_input)), expected["nodes"]["a08_causal_streaming"]
    )
    checks["downstream_anchors_still_match"] = _approx_equal(
        _norm(B.anchor_summaries()), expected["nodes"]["downstream_anchors"]
    )
    checks["source_model_inventory_matches_current_disk"] = _approx_equal(
        _norm(B.build_source_model_inventory()), inventory
    )
    checks["contract_dependency_status_matches_current_environment"] = _approx_equal(
        _norm(B.build_contract_dependency_status()), status
    )
    checks["inventory_all_weight_hashes_match"] = bool(
        inventory["verification"]["all_weight_hashes_match"]
    )
    checks["inventory_all_card_hashes_match"] = bool(
        inventory["verification"]["all_card_hashes_match"]
    )
    checks["inventory_no_missing_files"] = bool(inventory["verification"]["all_refs_found"])
    checks["a10_freeze_critical_artifacts_all_match"] = (
        inventory["a10_freeze_record"]["critical_artifacts_mismatches"] == 0
    )
    checks["a19_not_included"] = status.get("a19_included") is False and (
        "A19" in fixed_input.get("not_included", {})
    )
    return {
        "schema_version": "a00.batch7_prepare.verification_result.v1",
        "all_checks_ok": bool(all(checks.values())),
        "checks": checks,
        "input_sha256": input_sha,
        "model_weights_checked": inventory["verification"]["weights_checked"],
        "a08_modes": len(expected["nodes"]["a08_causal_streaming"]["modes"]),
    }


def main() -> int:
    result = verify_all()
    print(json.dumps(result, ensure_ascii=False, indent=1))
    if "--write" in sys.argv:
        B.write_json("verification_result.v1.json", result)
    return 0 if result["all_checks_ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
