# A17 7A · 证据目录（experiments/A17/7a/）

交付版本 `A17-B7A-R1`，2026-12-21。全部为本轮实测（Node v24.15.0 / Python 3.13.9）。

## 一键复现（从 E）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/export_model.py --write
PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/make_fixture_bundles.py
PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/export_model.py --check
node deployment/cli/run_parity_7a.mjs
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A17/7a/build_evidence_7a.py
node deployment/cli/real_threshold_parity_7a.mjs
node deployment/cli/demo_first_divergence_7a.mjs
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A17/ -q
node --test deployment/tests/*.test.mjs
```

## 文件

| 文件 | 内容 |
|---|---|
| `source_audit_7a.json` | 读取源 SHA、冻结清单计数、W `filters.js` 与 A07 SOS 系数相等、W 加载顺序/全局对象/旧过滤位置、A05 不可导出 |
| `real_threshold_cases_7a.json` | 真实 A10/A08 树的 float32 精确阈值：`x==threshold` / next float32 up / next float32 down 的向量与 Python gold |
| `real_threshold_parity_7a_result.json` | Node 对上述 9 个检查全部通过（max abs diff 1.11e-16） |
| `node_parity_7a_result.json` | A00 固定向量 86 checks 结果：全部通过，`first_divergence=null`；含 JS 实际特征/概率/类别 |
| `node_parity_7a_run.log` | 上述 CLI 的控制台摘要 |
| `first_divergence_demo.json` / `.log` | 最小失败输入（第 3 个期望值 +1e-6）与 comparator 报告的首个偏差 `a10.feature.values[2]` |
| `failure_inputs_7a.json` | 拒绝类用例的输入与稳定错误码（维度、列序、缺通道、错配 MDF、截断、平票、阈值相等…） |
| `node_test_7a.log` | `node --test deployment/tests/*.test.mjs` 输出：31 tests / 31 pass / 0 fail |
| `pytest_7a.log` | `python3 -B -m pytest -p no:cacheprovider tests/unit/A17/ -q` 输出：11 passed |
| `export_write.log` | `deployment/export_model.py --write` 输出（bundle 摘要） |
| `export_check_7a.log` | `deployment/export_model.py --check` 输出：`{"checked":16,"problems":[],"ok":true}` |
| `pytest_7a.xml` | pytest JUnit XML（11 tests，0 failures） |
| `final_verification_7a.json` | 本轮 6 条收尾命令的退出码/耗时/日志（`all_exit_zero=true`） |
| `finalize_7a.py` | 收尾脚本：跑全部命令、抓日志、清 tmp、写 file_manifest |
| `build_evidence_7a.py` | 生成 source audit / threshold cases / failure inputs（只写本目录） |
| `tmp_js_tests/` | Node 测试时的临时拷贝，测试结束自行删除；本目录仅可能残留空目录 |
| `file_manifest.sha256` | A17 授权路径内全部交付文件的 SHA-256 清单（最后生成） |

## 关键实测数字

- node parity：86 checks（16 float_array + 1 float_scalar + 69 discrete）；
  A10 feature `max_abs_diff=1.7763568394002505e-15`，A10 probabilities `1.1102230246251565e-16`；
  A08 7 mode 的 float32 tail 特征与正类概率 `max_abs_diff=0`，tail SHA 全等；
  active mask / n_candidates 全等。
- A10 固定样例：`predicted_class=lateral_raise`、`confidence≈0.5746001341702143`、
  `n_windows=2`、`window_start_ms=[1000,1256]`。
- real threshold parity：9 checks 全通过，`max_abs_diff=1.1102230246251565e-16`。
- node tests：31/31；pytest：11/11。

## 边界

仅 7A。`processBlock` / `finalizeSet` 抛 `A17_7B_NOT_IMPLEMENTED`；未做 7B 流/事件、7C 提示/
接管；未改 W；没有真机、真实视频、A18 验收或 A19。

> 说明：本目录的 `file_manifest.sha256` 是 **7A 交付时** 的历史快照；7B 已修改 `deployment/src/index.mjs` 等文件，当前全量清单以 `experiments/A17/7b/file_manifest_7b.sha256` 为准。
