"""负控：刻意把 baseline golden 的一个期望改错，确认 runner 会给出 fail + 结构化缺陷单。

只在进程内 monkeypatch，不写回 golden；输出到 experiments/.../negative_control_defect.json。
这是 A18 验收器自身的结构演示，不是任何上游 Agent 的缺陷。
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from tests.integration.a18_acceptance import baseline_acceptance  # noqa: E402
from tests.integration.a18_acceptance.runner import run_scope  # noqa: E402


def main() -> int:
    original_load = baseline_acceptance.load_json

    def tampered(path):
        data = original_load(path)
        if Path(path).name == "baseline_golden.v1.json" and "expected" in Path(path).parts:
            data = copy.deepcopy(data)
            data["historical"]["task_numbers"]["double_boundary_tp"] = 99999
        return data

    baseline_acceptance.load_json = tampered
    try:
        result = run_scope("baseline")
    finally:
        baseline_acceptance.load_json = original_load

    payload = {
        "schema_version": "a18.acceptance.negative_control.v1",
        "purpose": "自验缺陷单结构：只在内存中把 baseline_golden.historical.task_numbers.double_boundary_tp 改成 99999；不写回 golden、不改 A03",
        "scope_status": result["status"],
        "failed_check_ids": [c["id"] for c in result["checks"] if c["status"] == "fail"],
        "defect_count": len(result["defects"]),
        "defect": result["defects"][0] if result["defects"] else None,
        "note": "这不是上游缺陷。真正上游缺陷只有在正常数据运行中出现失败检查时才进入 reports/acceptance/.../defects.json",
    }
    out = ROOT / "experiments/A18/batch2_round1/negative_control_defect.json"
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    assert result["status"] == "fail"
    assert payload["failed_check_ids"] == ["BL-03"]
    assert payload["defect_count"] == 1
    print(f"negative control OK: {payload['failed_check_ids']} defect_count={payload['defect_count']}")
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
