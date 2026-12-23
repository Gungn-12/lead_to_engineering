#!/usr/bin/env python3
"""batch7_13 A16: independent six-threshold equality probe + in-memory negative control.

Reads configs/A16/coaching.v1.json and the 7C expected/config references.
Never writes the config; only writes threshold_probe.json in D.
"""
from __future__ import annotations

import copy
import datetime as _dt
import hashlib
import json
import os
from pathlib import Path

E = Path(__file__).resolve().parents[3]
D = Path(__file__).resolve().parent
CFG = E / "configs/A16/coaching.v1.json"
EXPECTED = E / "tests/fixtures/acceptance/batch7_7c/expected.v1.json"
CFG7 = E / "configs/A17/7c.config.json"


def sha(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def main() -> int:
    before_sha = sha(CFG)
    cfg = json.loads(CFG.read_text(encoding="utf-8"))
    expected = json.loads(EXPECTED.read_text(encoding="utf-8"))["7C-01"]
    cfg7 = json.loads(CFG7.read_text(encoding="utf-8"))
    keys = sorted(expected["thresholds"])
    current = {key: cfg["values"].get(key) for key in keys}
    from_7c = {key: cfg7["thresholds_from_a16"].get(key) for key in keys}
    keys_matching_expected = [key for key in keys if current[key] == expected["thresholds"][key]]
    keys_matching_7c = [key for key in keys if current[key] == from_7c[key]]

    # In-memory-only negative control: change one referenced threshold in a deep copy.
    mutated = copy.deepcopy(cfg)
    injected_key = "feedback_min_evidence_quality"
    old_value = mutated["values"][injected_key]
    new_value = 0.61
    mutated["values"][injected_key] = new_value
    mutated_thresholds = {key: mutated["values"][key] for key in keys}
    changed_keys = [key for key in keys if mutated_thresholds[key] != expected["thresholds"][key]]
    after_sha = sha(CFG)

    result = {
        "schema_version": "a16.batch7_13.threshold_probe.v1",
        "role": "A16",
        "batch": "batch7_13",
        "checked_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
        "cwd": os.getcwd(),
        "threshold_keys": keys,
        "current_values": current,
        "expected_values": expected["thresholds"],
        "a17_7c_thresholds_from_a16": from_7c,
        "thresholds_equal_expected": current == expected["thresholds"],
        "thresholds_equal_a17_7c": current == from_7c,
        "keys_matching_expected": keys_matching_expected,
        "keys_matching_a17_7c": keys_matching_7c,
        "thresholds_equal_a16_recomputed": current == expected["thresholds"] == from_7c,
        "negative_control": {
            "in_memory_only": True,
            "injected_key": injected_key,
            "before": old_value,
            "after": new_value,
            "changed_keys_detected": changed_keys,
            "any_change_detected": bool(changed_keys),
            "expected_detected": changed_keys == [injected_key],
        },
        "disk_config_sha256_before": before_sha,
        "disk_config_sha256_after": after_sha,
        "disk_config_unchanged": before_sha == after_sha,
        "source_hashes": {
            "configs/A16/coaching.v1.json": before_sha,
            "tests/fixtures/acceptance/batch7_7c/expected.v1.json": sha(EXPECTED),
            "configs/A17/7c.config.json": sha(CFG7),
        },
    }
    (D / "threshold_probe.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    print(json.dumps({
        "thresholds_equal_a16_recomputed": result["thresholds_equal_a16_recomputed"],
        "negative_control_any_change_detected": result["negative_control"]["any_change_detected"],
        "negative_control_expected_detected": result["negative_control"]["expected_detected"],
        "disk_config_unchanged": result["disk_config_unchanged"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
