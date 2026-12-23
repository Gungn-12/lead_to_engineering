# A11 · batch7_07 定向返修

任务：`reports/repair07/a11.md` + `resumea11.md` + `reports/codex_review/batch7_07/五角色并行验收.md` Standards 第 2 项。
当前版本仍 **A11-B7-R1**；上游 A09-B7-R5 / A10-B5-R1 / A13-B5-R1（与 batch7_06 同）。

## 修前 → 修后

| 项目 | 修前 | 修后 |
|---|---|---|
| `R/verify.py` | exit 1；`A11.retracted=false`, `A11.visible=false` | exit 0；13/13 checks true |
| retracted next_rep | 错误产生 `before_rep_id=rep-x`、`[3630,4500)` available=4500 | `PhaseInputError(next_rep_inactive)` |
| confirmed next_rep | 错误休息段 available=4500 | 仍生成 `[3630,4500)`，available_at_ms **7600**，before_rep_id 与 source 合法 |
| A11 测试 | 原 75 passed（batch7_06 证据） | 新增 25 项后 **100 passed** |

## 文件

- `before_edge.json`, `before_verify.json` 及对应 `.exit/.stderr`：本轮修前原始结果（exit 1）。
- `after_edge.json`, `after_verify.json` 及 `.exit/.stderr`：修后结果（exit 0）。
- `after_a11_group.log`, `pytest_results.xml`：A11 100 passed。
- `after_upstream_regression.log`：真实 A09/A10/A13 单测 268 passed（1.64s）。
- `upstream_snapshot.json`：A09/A10/A13/A11 完整版本、文件 SHA/tree SHA；A11 tree `dcbd129a...c803`。
- `result_for_a00.json`：给 A00 的结果、影响与复跑条件。
- `scope_audit.json`, `file_manifest.sha256`, `manifest_check.log`, `ruff.log`。

关键修复：`smartmuscle/phase/nextrep.py`、`resolver.py`、`types.py`；
新增 `tests/unit/A11/test_a11_batch7_07_next_rep.py`（25 项）。
完整设计、错误码、A00 接口与限制见 `docs/modules/A11.md` §11 和
`reports/handoff/A11_交接报告.md` §9。

复跑（E 根目录）：

```bash
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B reports/codex_review/batch7_07/verify.py
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider tests/unit/A11/ -q
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider tests/unit/A09 tests/unit/A10 tests/unit/A13 -q
```

本轮证据只对 `upstream_snapshot.json` 的快照成立；全库由 Codex 在隔离副本复核，
未在本共享目录运行。输入是真实当前模块 + 合成 A09 账本事件/信号，不是真实
视频/设备采集证据。
