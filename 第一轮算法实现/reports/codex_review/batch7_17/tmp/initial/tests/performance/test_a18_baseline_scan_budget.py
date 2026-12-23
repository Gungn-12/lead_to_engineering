"""本机回归预算（不是服务 SLA）：全量 baseline 独立重算应在宽松预算内完成。

真实流式延迟 P50/P95、峰值内存、冷启动/稳态等待需 A08/A17 等交付后测，本批未运行。
"""

from __future__ import annotations

import time
from pathlib import Path

from tests.integration.a18_acceptance.runner import run_scope

ROOT = Path(__file__).resolve().parents[2]


def test_baseline_independent_scan_is_within_generous_local_budget():
    started = time.perf_counter()
    result = run_scope("baseline")
    elapsed = time.perf_counter() - started
    assert result["status"] == "pass"
    assert elapsed < 30.0, elapsed
    print(f"baseline independent scan: {elapsed:.3f}s (local single-run budget only)")
