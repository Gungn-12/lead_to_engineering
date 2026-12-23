#!/usr/bin/env python3
"""负控：只在内存中把 batch3 expected 的 A04-02 relative_drop 改为 0.9。

确认独立验收器会给出 fail + first_deviation，不改 fixture、不改上游；
输出 experiments/A18/batch3/negative_control.json（不是上游缺陷）。
"""
from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.integration.a18_acceptance import batch3  # noqa: E402


def main() -> int:
    original_load = batch3.load_json

    def tampered(path):
        data = original_load(path)
        if str(path).endswith("batch3/expected.v1.json"):
            data = copy.deepcopy(data)
            data["checklist"]["A04-02"]["relative_drop"] = 0.9
        return data

    batch3.load_json = tampered
    try:
        result = batch3.run_batch3_acceptance(ROOT)
    finally:
        batch3.load_json = original_load

    failed = [
        {"checklist_id": item_id, "subcheck": sub["name"], "first_deviation": sub["first_deviation"]}
        for item_id, item in result["by_id"].items()
        for sub in item["subchecks"]
        if sub["status"] == "fail"
    ]
    payload = {
        "schema_version": "a18.acceptance.batch3.negative_control.v1",
        "purpose": "自验验收器能检测期望篡改并带 first_deviation；不是上游缺陷，不改 A04/A05/A08、不改 expected fixture",
        "mutation": "in-memory: expected.checklist.A04-02.relative_drop 0.8 -> 0.9",
        "summary": result["summary"],
        "failed": failed,
        "minimal_failure_examples": result["minimal_failure_examples"],
    }
    out = ROOT / "experiments/A18/batch3/negative_control.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    assert result["by_id"]["A04-02"]["status"] == "fail"
    assert failed and failed[0]["first_deviation"] is not None
    print(f"negative control OK: {failed[0]['checklist_id']} {failed[0]['subcheck']}")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
