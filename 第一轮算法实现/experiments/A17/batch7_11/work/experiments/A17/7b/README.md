# A17 7B · 证据目录（experiments/A17/7b/）

交付版本 `A17-B7B-R1`，2026-12-21。全部为本轮实测（Node v24.15.0 / Python 3.13.9）。
主题：SMB1 原始包 → A02 风格分箱水位 → A08 causal streaming → 只读影子候选；
重复修订/分相仅用**注入中间量局部测试**（不是端到端 JS）。

## 一键复现（从 E）

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A17/7b/build_7b_reference.py
node deployment/cli/run_7b_parity.mjs
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A17/7b/verify_local_injection_7b.py
node --test deployment/tests/*.test.mjs
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A17/ -q
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A17/7b/finalize_7b.py
```

## 文件

| 文件 | 内容 |
|---|---|
| `fixed_smb1_stream_7b.v1.json` | 合成 75 箱原始 SMB1 流（50/10/5 样本、100 ms；前 55 箱 = A00 7A A08 向量量化，后 20 箱 = seed 2026122101 静息样；`sha256`） |
| `python_reference_7b.v1.json` | Python 端到端 oracle：decode summaries + channel hashes、75 步 ingest coverage/watermark、75 boxes/1 candidate、A09 重复/修订、A11 分相、routePaths 6 例 |
| `node_7b_replay_result.json` | JS `ShadowSession` 实际输出：75 步步长记录、boxes、candidate、final、stats、snapshot、routing |
| `parity_7b_result.json` | 原始流 Python↔JS：**29/29 checks**（decode 7/ingest 9/detector 7/routing 6），`first_divergence=null`，`max_abs_diff_any_float=0` |
| `local_injection_7b_result.json` | **注入中间量局部**：JS candidate → Python A09/A11：**18/18**；`method=INJECTED_INTERMEDIATE_LOCAL_ONLY`, `not_end_to_end=true` |
| `build_7b_reference.py` / `.log` | 构建固定流与 Python reference（只写本目录） |
| `verify_local_injection_7b.py` | 局部注入验证脚本 |
| `run_7b_parity.log`、`build_7b_reference.log` | CLI 输出日志 |
| `pytest_7b.log` / `pytest_7b.xml` | 17 passed（7A+7B；含 6 个 node 文件 51 tests） |
| `node_test_7b.log` | `node --test deployment/tests/*.test.mjs`：51 tests / 51 pass / 0 fail |
| `w_unchanged_7b.json` | W 5 文件 hash 与 7A 相同（未改 W） |
| `final_verification_7b.json`、`file_manifest_7b.sha256` | 收尾命令 exit 码/耗时/日志 + A17 授权路径清单 |
| `finalize_7b.py` | 收尾脚本（重跑全部 7B 命令、抓日志、写 hash 清单） |

## 关键实测数字

- Python raw end-to-end（真实 A02→A08→A09→A11）：candidate
  `a08:emg_imu:a17-7b-demo:c1` `[5000,5700)` closed/complete，score `0.6856902356902358`，
  `available_at_ms=5800`、`onset_available_at_ms=5100`；A09 first counts
  `completed_roundtrip=1,event_units=1`；event `rep-a08:emg_imu:a17-7b-demo:c1` rev1
  `countable=true, count_class=completed_roundtrip`；重复 changed=false rev1；
  rev2 end 5650；conflict `CANDIDATE_REVISION_CONFLICT`；order `CANDIDATE_REVISION_ORDER`；
  history revisions `[1,2]`；A11 turn 5560、phases `concentric [5000,5560)`,
  `eccentric [5560,5700)`, pending, `four_stage_complete=false`。
- JS shadow：75 boxes、1 candidate、`stats={blocksDecoded:75, boxes:75, candidates:1,
  ledgerWrites:0, countWrites:0, promptWrites:0, audioCalls:0}`；parity **29/29**，最大值差 **0**。
- Node tests 51/51；pytest 17 passed；7A regression 86/86；export --check 16/16。
- **仅局部（不是端到端）**：local injection 18/18，A09/A11 未移植 JS。

## 边界

- 7C（提示/抑制/接管/回退）**未做**；7B 无 takeover。
- JS 未做 A09 账本/A11 分相；A02 ClockFit 未移植（identity only）。
- 未改 W；`deployment/patches/w_shadow_wiring.proposed.patch` 只是未应用提案。
- 无真机/真实视频/真实到达时钟/A18 第7批独立验收/A19。
- 固定流是合成数据（非人体）；结果不是泛化性能结论。

> 说明：`file_manifest_7b.sha256` 是 7B 交付时的历史快照；7C 已修改 deployment/src/index.mjs 等文件，当前全量清单以 `../7c/file_manifest_7c.sha256` 为准。
