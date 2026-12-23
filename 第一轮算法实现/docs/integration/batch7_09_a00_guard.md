# A00 · batch7_09 并行补修 · 离线装配的采样与时间防护（A00-B7-09-GUARD-1）

| 项 | 值 |
|---|---|
| 记录 | **`A00-B7-09-GUARD-1`**；依据 `reports/repair09/a00.md`、`reports/codex_review/batch7_09/三角色补修验收.md`；沿用 `A00-B7-08-REPAIR-1` |
| 日期 | 2026-12-23 · Asia/Shanghai |
| 范围 | 仅 A00 的防御性改进（Spec 3）：A02 内存返回边界；真实 CSV 加载器已拒绝这些非原生网格。**仅默认 CSV、原生网格、连续时钟的离线部分链**；无生产/整体验收 |
| 结论 | 在 A02 clock 校验后、A08/A09 前新增严格原生采样/有限覆盖检查；`guard.py` 的 half/nonfinite/right_nan 两入口均变为拒绝，`normal` 两入口仍到达检测，`shift`/`later` 仍拒绝；`batch7_09 verify.py` 修后 exit0（15/15 checks、6/6 synthetic_A00_rejected true、control.native true）；旧 7_08 16 项回归仍 exit0。 |

## 1. 修前证据（先于源码修改）

- 按指令把 `reports/codex_review/batch7_09/{verify08.py,boundaries.py,seq.mjs}` 原样复制到
  `experiments/A00/batch7_09/live_verify08/`，从 E 运行该副本（不带 `--saved`）；
  `TMPDIR=E/experiments/A00/batch7_09/tmp`，`PYTHONDONTWRITEBYTECODE=1`。
- 修前运行 `reports/codex_review/batch7_09/verify.py`（不带 `--saved`）：**exit 1**，
  `failed=[A11.insert,A11.replace,A11.session,A11.event_record,A11.record_event,A17.cut52,A17.cut53]`；
  **`synthetic_A00_rejected` 六项全 false**；`control.native=true`。保存
  `verify_before.json/.err/.exit`。修前 `guard.py` 也保存 `guard_before.json`：
  normal 两路 `rejected=false`（到达 `_run_detection`），shift/later 两路 true，
  half_offline/half_chunks=false，nonfinite_*-=false，right_nan_*=false。
- 修前 `verify08.py` copied 运行：exit0，16/16 回归通过（`verify08_before.json`）。
- 修前在测试文件加入 21 条参数化守卫测试后运行：**15 failed / 20 passed**（35 项），
  失败包含 8 个降频（单路/三路 × 两入口）、0/None 频率、coverage NaN/None 等；
  日志 `pytest_offline_assembly_before.log`、`test_results_offline_assembly_before.xml`。
  这是真实修前失败输出，未用当前结果冒充修前。
- 修前 A11 源码摘要等于 `reports/codex_review/batch7_09/reviewed.sha256`；修前 A11 正在
  并行改。快照见 §5。

## 2. 最小修复（只改 `smartmuscle/pipeline/offline_assembly.py`）

- `validate_offline_clock` 先安全转换 `sample_rate_hz`：非数/None/NaN/Inf/<=0 均抛
  `OfflineInputError("<channel>: sample_rate_hz ... is not a finite positive number")`，
  不再出现 ZeroDivisionError 或让 NaN 穿过比较；`_clock_array` 的缺失/非数值时标
  也转成 `OfflineInputError`。原有正跳拒绝、短步长、回拨/重叠和容差保留。
- 重写 `validate_channel_alignment`（仍在 A02、A08/A09 前）：
  - **原生频率**：从 `smartmuscle.acquisition.loader.CSV_NOMINAL_FS_HZ` 取既有标准，
    强制 EMG 500 / IMU 100 / FLEX 50 Hz（声明频率与原生允许 1e-6 相对容差）。
  - **标称与有限性**：先检查 `sample_rate_hz` 是有限正数并保留原容差；`t_session_ms`
    必须有限、样本 >=2，实际每个 step 对照 native `1000/fs`（同为 1e-6 ms 容差）。
  - **样本数**：`len(values)` 必须等于 `len(t_session_ms)`；coverage `sample_count`
    必须有限整数且等于实际样本数，并等于 `coverage_right_ms * native_rate / 1000`。
  - **覆盖与可见时间**：`coverage_right_ms`/`available_at_ms` 必须有限数值且正值一致，
    `coverage_right_ms` 须等于实际 `last_ms + native_dt`；`first_sample_index==0`；
    共同零起点和共同右界和之前相同。所有非有限值先分类原因，不进行 NaN 大小比较。
  - 失败统一为 `OfflineInputError`，消息以 `channel alignment unsupported:` 开头，
    逐通道给出原因并注明 `refusing before A08/A09`。正常返回结构仍保留
    `valid`, `common_origin_ms`, `common_coverage_right_ms`, `channels`，并新增
    `native_sample_rates_hz`/`ready_for_a08` 及每通道 `expected_sample_rate_hz` 等证据。
- **未改** A02 加载器/A08/A10/模型，不重采样、不静默重置原点、不填零；上轮已通过的
  来源绑定、局部磁场、时钟拒绝与配置保护均保留。
- 未修改根 README.md 或已有 integration_log.md（遵循 repair09 范围限制）。

## 3. 修后验证与实测

- `reports/codex_review/batch7_09/verify.py`（不带 `--saved`，从 E）修后：**exit 0，
  15/15 checks true，failed=[]，`control.native=true`**；
  `synthetic_A00_rejected` 六项全 **true**：half_offline/chunks、nonfinite_offline/chunks、
  right_nan_offline/chunks。`matched=36`；`candidate_matches=36`。保存
  `verify_after.json/.err/.exit`。
- `guard_after.json` 显示：normal_offline/normal_chunks `rejected=false`（确实到达
  `_run_detection`），shift/later 两路 true，half 两路 true，nonfinite 两路 true，
  right_nan 两路 true；典型原因：
  - half：`emg: declared sample_rate_hz 250.0 != native 500.0 Hz`、`t_session_ms actual step 4.0 ms ... != native 2.0 ms`、sample_count 90000 != 180000；
  - nonfinite：`imu: available_at_ms nan is not finite numeric`；
  - right_nan：`imu: coverage_right_ms nan is not finite numeric`；
  - shift/later 仍由原 alignment 检验拒绝。
- copied `verify08.py` 修后：**exit 0，failed=[]**（沿用上轮来源/磁场/时钟回归）。
- 测试：`tests/pipeline/test_offline_assembly.py` **36 passed**（24.00s）；
  `tests/pipeline` **99 passed / 1 failed**（24.01s；唯一历史 A16 anchor
  `test_batch7_prepare.py::test_python_expected_nodes_reproduce_on_this_machine`，未改旧期望）；
  忽略该文件 **96 passed**。新增回归包括单路/三路降频、频率 NaN/Inf/0/None、声明频率
  与网格不符、coverage 非有限/空、空流/缺流和 values 长度不符；所有拒绝用例在测试内
  同时断言 `OfflineAssembly._run_detection` 与 `RepetitionLedger` 未被调用。
- 复跑脚本：从 D 复制 `experiments/A00/batch7_08/run_offline_assembly.py`（`eb704824…0373`）
  到 D 后运行，未覆盖旧目录。SIM02 单场 29 candidates→29 events，29 全 `curl`/
  `imu9_bp`/available，phase 29 pending `vision_unavailable`，prompt0；chunks 同 29，
  归一等一致、confidence 最大差0.0。百场 **100/100、3165 candidates→3165 events**，
  3165 classification items 全 available/`imu9_bp`，alignment/magnetic windows 全 valid，
  phase 2506 available/659 pending，prompt0；事件/prompt/逐事件分类/分相/时钟与调用轨迹
  均保存于 D（`single_session_result.json`、`chunks_session_result.json`、
  `hundred_sessions_*.json`、`chunk_comparison.json`）。
- 对上一轮 `batch7_08` 原值（`previous_round_comparison.json`）：labels/status/path/rep_id/
  source_ids/visible_time 差计数全 0；event snapshot/prompt/事件摘要/phase sha/input sha
  全 100 同。confidence 在本轮这次运行有 **84 事件(37 场)** 末位不同，
  最大绝对差 **2.220446049250313e-16**（第一处 sess-05d… ordinal4:
  0.9498781869176416→…18）；该计数会随进程末位抖动（reviewer 另测为42场93条），
  不把一次计数当固定。classification_sha 37 场随浮点改变、其余一致，不承诺完全同一。
  独立 reviewer compare.json 的 38/95 条/3.33e-16 仍作为上轮核对记录，未重写。
- 首差：chunks 与 offline 仍首先在 `candidates.sha256` 分叉，首个具体字段
  `events.snapshot[ordinal=1].id`（offline `rep-a08-causal-emg_imu-0000` vs chunks
  `rep-a08:emg_imu:sess-…:c1`）；29 个 event id、29 个 classification rep_id、29 个
  phase rep_id 不同，归一后 events/phase/classification items 全等（`chunk_comparison.json`）。
  零提示仅说明反馈链未接（A14/A16 仍 blocked），不是提示策略验证。

## 4. 变更与摘要

| 文件 | SHA-256 |
|---|---|
| `smartmuscle/pipeline/offline_assembly.py` | `7d552833a9cd6c6e4ace4bfba403673e25ea8f6445c843b618f7b284e177ddc8` |
| `tests/pipeline/test_offline_assembly.py` | `4f69c0fa3c9768412bff5332512f91b93564deb9582b00a4fa79fc92a4e78d27` |

`smartmuscle/pipeline/__init__.py` 未改（仍 `76048222…4d2c`）。测试 14→36；新回归见 §3。
只 A00 授权范围；未改默认启动、旧候选、历史基线、其他角色/原数据/模型。
旧 baseline `1f96240e…168e` 仍同；`batch8_baseline_digest` 未改。未跑共享全库。

## 5. A11 并行源码快照与复跑

开工基线（reviewed batch7_09）phase tree digest
`34c88c342b2fa717094c912e6d5948e326eff0449ca3516bd068866cc2474fd6`。
运行中 A11 并行更新了 `nextrep.py`、`resolver.py`、`state.py`、`types.py`；A11 于
2026-12-23 03:35:51 写出 `experiments/A11/batch7_09/result_for_a00.json` 并声明
`ready_for_independent_recheck`。当前 `/smartmuscle/phase` 10 个文件 hash 与该收据全同，
交付 tree digest `95d807acf478f26f5b52ebc1cab10839068db66310f9a2d2c75644bb8fe740bf`，
版本仍 `A11-B7-R1` / config `A11-CFG-B5-R1`。**观察到该变化后**已重跑最终
verify09/guard/verify08/单场/chunks/百场/tests（03:41 后），期间 phase 哈希稳定。
记录 `a11_source_snapshot_compare.json`；A00 未改 A11 源码、未新增 next_rep 接线。

## 6. 剩余边界 / 未覆盖

- 本改进仅防御 A02 **内存返回**边界；真实 CSV `_csv_grid_info` 原本已拒绝 half；
  不声称对其他加载源的完整保证。仅原生 500/100/50Hz、零起点、等步长、coverage 一致
  的连续时钟部分链通过，其他需由加载器/后续版本明确支持（不重采样/不猜测对齐）。
- A04/A05/A06/A13/A14/A15/A16/A17 仍 blocked；反馈、GAP-02 调用方版本化只读上下文、
  A15 排序、修订/重置/已发提示保留未接入。未做整体验收、D2 全链、A18、A19、冻结、
  生产 takeover；未跑共享全库。
- 证据全在 `experiments/A00/batch7_09/`：`verify_before.*`, `verify_after.*`,
  `guard_before.json`, `guard_after.json`, `verify08_before.*`, `verify08_after.*`,
  `pytest_*`, `test_results_*`, `run_summary.json`, 单场/块/100 JSON、比较 JSON、
  `a11_source_snapshot_compare.json`、`file_manifest.sha256`、`manifest_check.log`。
