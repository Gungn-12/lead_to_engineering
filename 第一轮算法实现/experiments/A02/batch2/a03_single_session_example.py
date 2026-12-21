#!/usr/bin/env python3
"""交给 A03 的单场调用样例：只读 D，取 SIM01/curl，加载一场三路原生流。

运行（从 E）::

    PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A02/batch2/a03_single_session_example.py

A03 用法要点
------------
1. ``load_index(D/场次索引.csv)`` → ``SessionSource``（保留原始行序 / index_row）。
   标签字段留在 ``source.index_meta`` 与 ``LoadedSession`` 的管理视图中；
2. ``load_session(source)`` 默认 mode="csv" → 三路原生会话毫秒物理量；
3. 要给训练/推理器的输入用 ``sess.inference_view()``：匿名 session_id、
   匿名 stream/continuity id，**不含** subject/exercise、目录、计划值；
4. 采样网格：EMG 500 Hz（2 ms）、IMU 100 Hz（10 ms）、FLEX 50 Hz（20 ms）。
   ``t_session_ms`` 是会话时间；``t_device_us`` 只有 wire 模式才有；
5. 模型/阈值/划分不在本模块；不要读取 ``windows.csv`` 的计划边界喂给推理器。
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

E = Path(__file__).resolve().parents[3]
if str(E) not in sys.path:
    sys.path.insert(0, str(E))

from smartmuscle.acquisition import load_index, load_session  # noqa: E402

D = E.parent / "05_训练数据与评估" / "五动作成品数据与评估"


def main() -> int:
    index = load_index(D / "场次索引.csv")
    assert len(index) == 100
    # A03 可用 (subject, exercise) 定位；source.index_row 是原表 0 起的数据行号。
    source = next(s for s in index if s.subject == "SIM01" and s.exercise == "curl")

    sess = load_session(source)  # 默认 csv：精确物理量 + 会话 t_ms，无设备时钟
    print("session_id:", sess.session_id, "| source_kind:", sess.source_kind)
    print("sample_counts:", sess.sample_counts)
    for ch in ("emg", "imu", "flex"):
        s = sess.streams[ch]
        print(
            f"  {ch}: n={len(s)} fs={s.sample_rate_hz} Hz units={s.units} "
            f"t[0]={s.t_session_ms[0]} t[-1]={s.t_session_ms[-1]} "
            f"first={s.values[0]} raw={None if s.raw is None else s.raw[0]} filtered={s.filtered}"
        )
    print("coverage_right_ms:", {k: v.coverage_right_ms for k, v in sess.coverage.items()})
    print("gaps:", len(sess.gaps), "| diagnostics:", len(sess.diagnostics))

    # ---- 交给推理器的去标签视图 ----
    view = sess.inference_view()
    print("inference view session_id:", view.session_id)
    print("inference view summary:", json.dumps(view.summary(), ensure_ascii=False))
    assert not hasattr(view, "exercise") and not hasattr(view, "subject")
    assert "curl" not in json.dumps(view.summary()).lower()

    # ---- A03 可以直接读的数组（原生、未滤波；EMG 未高通）----
    emg = sess.streams["emg"]
    assert len(emg.values) == 180000
    assert emg.t_session_ms[0] == 0.0 and emg.t_session_ms[-1] == 359998.0
    assert emg.values[0] == -5.905

    out = {
        "a03_call": "load_session(load_index(D/场次索引.csv)[row]) -> LoadedSession",
        "row": source.index_row,
        "subject": sess.subject,
        "exercise": sess.exercise,
        "source_kind": sess.source_kind,
        "sample_counts": sess.sample_counts,
        "emg_first_last_ms": [emg.t_session_ms[0], emg.t_session_ms[-1]],
        "inference_session_id": view.session_id,
        "inference_view_summary": view.summary(),
        "coverage_right_ms": {k: v.coverage_right_ms for k, v in sess.coverage.items()},
        "gaps": len(sess.gaps),
        "diagnostics": len(sess.diagnostics),
    }
    print("A03_SINGLE_SESSION_EXAMPLE_OK")
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
