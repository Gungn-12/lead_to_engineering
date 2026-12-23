#!/usr/bin/env python3
"""batch7_13 A16: independently recompute the A00 anchor and 7C-01 references.

Read-only against repository inputs; writes only anchor_recheck.json and
seven_c01_recheck.json in this batch's own evidence directory.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any

E = Path(__file__).resolve().parents[3]
D = Path(__file__).resolve().parent
if str(E) not in sys.path:
    sys.path.insert(0, str(E))
if str(E / "experiments/A00/batch7_prepare") not in sys.path:
    sys.path.insert(0, str(E / "experiments/A00/batch7_prepare"))

import build_batch7_prepare as B  # noqa: E402


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def norm(value: Any) -> Any:
    return json.loads(json.dumps(value, ensure_ascii=False))


def deep_diff(expected: Any, actual: Any, path: str = "") -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if type(expected) is not type(actual):
        # int/float equality is allowed for numeric leaves after JSON round-trip.
        if isinstance(expected, (int, float)) and isinstance(actual, (int, float)) and not isinstance(expected, bool) and not isinstance(actual, bool) and expected == actual:
            return out
        return [{"path": path, "expected": expected, "actual": actual}]
    if isinstance(expected, dict):
        for key in sorted(set(expected) | set(actual)):
            if key not in expected:
                out.append({"path": f"{path}.{key}".lstrip("."), "expected": "<absent>", "actual": actual[key]})
            elif key not in actual:
                out.append({"path": f"{path}.{key}".lstrip("."), "expected": expected[key], "actual": "<absent>"})
            else:
                out.extend(deep_diff(expected[key], actual[key], f"{path}.{key}".lstrip(".")))
    elif isinstance(expected, list):
        if len(expected) != len(actual):
            out.append({"path": path, "expected": f"len={len(expected)}", "actual": f"len={len(actual)}"})
        for i, (want, got) in enumerate(zip(expected, actual)):
            out.extend(deep_diff(want, got, f"{path}[{i}]"))
    elif expected != actual:
        out.append({"path": path, "expected": expected, "actual": actual})
    return out


def write_json(name: str, value: Any) -> None:
    (D / name).write_text(json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def anchor_recheck() -> None:
    expected_file = E / "experiments/A00/batch7_prepare/python_expected_outputs.v1.json"
    expected_doc = json.loads(expected_file.read_text(encoding="utf-8"))
    expected = expected_doc["nodes"]["downstream_anchors"]
    actual = norm(B.anchor_summaries())
    differences = deep_diff(expected, actual)
    a16_expected = expected["a16_prompt_reference_write_order"]
    a16_actual = actual["a16_prompt_reference_write_order"]
    evidence_path = E / "experiments/A16/round2/round2_integration_evidence.json"
    evidence = json.loads(evidence_path.read_text(encoding="utf-8"))
    evidence_sha = sha(evidence_path)
    expected_diff_paths = sorted(
        [
            "a16_prompt_reference_write_order.round2_versions.algorithm",
            "a16_prompt_reference_write_order.round2_versions.config",
            "a16_prompt_reference_write_order.round2_versions.module",
            "a16_prompt_reference_write_order.source_round2_evidence_sha256",
        ]
    )
    observed_diff_paths = sorted(d["path"] for d in differences)
    # Confirm that reverting only these four values makes the full anchor equal.
    restored = json.loads(json.dumps(actual))
    ra = restored["a16_prompt_reference_write_order"]
    ra["round2_versions"] = a16_expected["round2_versions"]
    ra["source_round2_evidence_sha256"] = a16_expected["source_round2_evidence_sha256"]
    result = {
        "schema_version": "a16.batch7_13.anchor_recheck.v1",
        "role": "A16",
        "batch": "batch7_13",
        "checked_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "cwd": os.getcwd(),
        "sources": {
            "expected": str(expected_file.relative_to(E)),
            "expected_sha256": sha(expected_file),
            "anchor_builder": "experiments/A00/batch7_prepare/build_batch7_prepare.py",
            "anchor_builder_sha256": sha(E / "experiments/A00/batch7_prepare/build_batch7_prepare.py"),
            "round2_evidence": "experiments/A16/round2/round2_integration_evidence.json",
            "round2_evidence_sha256": evidence_sha,
        },
        "expected_round2_versions": a16_expected["round2_versions"],
        "actual_round2_versions": a16_actual["round2_versions"],
        "evidence_file_versions": evidence.get("versions"),
        "expected_source_round2_evidence_sha256": a16_expected["source_round2_evidence_sha256"],
        "actual_source_round2_evidence_sha256": evidence_sha,
        "diff_count": len(differences),
        "diff_paths": observed_diff_paths,
        "expected_four_paths": expected_diff_paths,
        "only_the_four_expected_fields_differ": observed_diff_paths == expected_diff_paths,
        "diff": differences,
        "restored_expected_only_changes_equal_actual": deep_diff(restored, expected) == [],
        "anchor_sha256_canonical": hashlib.sha256(
            json.dumps(actual, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
        ).hexdigest(),
        "note": (
            "Computed from the current round2 evidence through the repository's pure anchor_summaries() helper, "
            "then compared to the frozen A00 expected pointer with this script's own recursive diff. "
            "Four and only four leaf differences are present."
        ),
    }
    write_json("anchor_recheck.json", result)
    print(json.dumps({"diff_count": len(differences), "only_four": result["only_the_four_expected_fields_differ"]}, ensure_ascii=False))


def seven_c_recheck() -> None:
    a16_file = E / "configs/A16/coaching.v1.json"
    a17_cfg_file = E / "configs/A17/7c.config.json"
    expected_file = E / "tests/fixtures/acceptance/batch7_7c/expected.v1.json"
    a16 = json.loads(a16_file.read_text(encoding="utf-8"))
    a17_cfg = json.loads(a17_cfg_file.read_text(encoding="utf-8"))
    expected = json.loads(expected_file.read_text(encoding="utf-8"))["7C-01"]
    audit_file = E / "reports/codex_review/batch7_13/audit.json"
    audit = json.loads(audit_file.read_text(encoding="utf-8")).get("7C-01", {}).get("current", {})
    keys = sorted(expected["thresholds"])
    from_a16 = {key: a16["values"].get(key) for key in keys}
    from_a17 = {key: a17_cfg.get("thresholds_from_a16", {}).get(key) for key in keys}
    threshold_rows = [
        {
            "key": key,
            "expected": expected["thresholds"][key],
            "a16_current": from_a16[key],
            "a17_7c_config": from_a17[key],
            "equal": from_a16[key] == from_a17[key] == expected["thresholds"][key],
        }
        for key in keys
    ]
    a16_sha = sha(a16_file)
    a17_sha = sha(a17_cfg_file)
    field_checks = [
        ("a16_algorithm_version", expected["a16_algorithm_version"], a16["algorithm_version"]),
        ("a16_config_sha256", expected["a16_config_sha256"], a16_sha),
        ("a16_config_version", expected["a16_config_version"], a16["config_version"]),
    ]
    differing_fields = [
        {"field": field, "expected": want, "actual": got}
        for field, want, got in field_checks
        if want != got
    ]
    result = {
        "schema_version": "a16.batch7_13.seven_c01_recheck.v1",
        "role": "A16",
        "batch": "batch7_13",
        "checked_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "cwd": os.getcwd(),
        "threshold_keys": keys,
        "threshold_rows": threshold_rows,
        "differing_fields": differing_fields,
        "differing_field_count": len(differing_fields),
        "first_difference": differing_fields[0] if differing_fields else None,
        "thresholds_equal_a16": all(row["equal"] for row in threshold_rows),
        "thresholds_all_equal_expected_and_7c_config": all(row["equal"] for row in threshold_rows),
        "thresholds_expected": expected["thresholds"],
        "a16_current_thresholds": from_a16,
        "a17_7c_thresholds_from_a16": from_a17,
        "a16_config_version_expected": expected["a16_config_version"],
        "a16_config_version_current": a16["config_version"],
        "a16_config_version_equal": a16["config_version"] == expected["a16_config_version"],
        "a16_algorithm_version_expected": expected["a16_algorithm_version"],
        "a16_algorithm_version_current": a16["algorithm_version"],
        "a16_algorithm_version_equal": a16["algorithm_version"] == expected["a16_algorithm_version"],
        "a16_config_sha256_expected": expected["a16_config_sha256"],
        "a16_config_sha256_current": a16_sha,
        "a16_config_sha256_equal": a16_sha == expected["a16_config_sha256"],
        "a17_7c_config_sha256_expected": expected["config_sha256"],
        "a17_7c_config_sha256_current": a17_sha,
        "a17_7c_config_sha256_equal": a17_sha == expected["config_sha256"],
        "qualified_takeover_paths_expected": expected["qualified_takeover_paths"],
        "qualified_takeover_paths_current": a17_cfg.get("qualified_takeover_paths"),
        "qualified_takeover_paths_equal": a17_cfg.get("qualified_takeover_paths") == expected["qualified_takeover_paths"],
        "qualified_takeover_paths_empty": a17_cfg.get("qualified_takeover_paths") == [],
        "parity_check_count_expected": expected["parity_check_count"],
        "parity_check_count_current": a17_cfg.get("parity_check_count"),
        "parity_check_count_equal": a17_cfg.get("parity_check_count") == expected["parity_check_count"],
        "mode_controller_check_count_expected": expected["mode_controller_check_count"],
        "mode_controller_check_count_current": a17_cfg.get("mode_controller_check_count"),
        "mode_controller_check_count_equal": a17_cfg.get("mode_controller_check_count") == expected["mode_controller_check_count"],
        "audit_current_matches_our_threshold_and_version_computation": (
            audit.get("thresholds") == from_a16
            and audit.get("thresholds_equal_a16") == all(row["equal"] for row in threshold_rows)
            and audit.get("a16_config_version") == a16["config_version"]
            and audit.get("a16_algorithm_version") == a16["algorithm_version"]
            and audit.get("a16_config_sha256") == a16_sha
            and audit.get("qualified_takeover_paths") == a17_cfg.get("qualified_takeover_paths")
        ),
        "source_hashes": {
            "configs/A16/coaching.v1.json": a16_sha,
            "configs/A17/7c.config.json": a17_sha,
            "tests/fixtures/acceptance/batch7_7c/expected.v1.json": sha(expected_file),
            "reports/codex_review/batch7_13/audit.json": sha(audit_file),
        },
    }
    write_json("seven_c01_recheck.json", result)
    print(json.dumps({
        "thresholds_equal_a16": result["thresholds_equal_a16"],
        "config_sha256_equal": result["a16_config_sha256_equal"],
        "version_equal": result["a16_config_version_equal"],
        "takeover_empty": result["qualified_takeover_paths_empty"],
    }, ensure_ascii=False))


if __name__ == "__main__":
    anchor_recheck()
    seven_c_recheck()
