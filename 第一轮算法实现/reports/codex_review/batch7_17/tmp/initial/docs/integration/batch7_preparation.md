# A00 · 第 7 批准备材料（A00-B7-PREP-1）

| 项 | 值 |
|---|---|
| 准备标识 | `A00-B7-PREP-1`（只做第 7 批输入/期望输出准备；**不是** 7A/7B/7C 交付或验收） |
| 日期 | 2026-12-21（Asia/Shanghai） |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2`；未改 `contracts/v1/` |
| 范围 | **无秤第 7 批，不接 A19**；没有 scale/support/weight 输入或消费方 |
| 实际交付 | `experiments/A00/batch7_prepare/`：固定回放输入、Python 期望节点、源模型清单、契约/依赖状态、验证脚本与日志；本文件；README/集成日志/交接单追加 |
| 证据等级 | 合成固定输入 + 真实本地 Python 模型/模块调用（**离线**）；无真机、无真实视频、无端侧 JS、无独立实测 |

## 1. 结论摘要

1. **固定回放输入** `experiments/A00/batch7_prepare/fixed_replay_input.v1.json`
   （SHA-256 `2de1a327644a59836459bd6934f0e543a1f1c4e23e4a3f040cfa6370842589d1`）：
   - A02：一个 SMB1 v1 块（`block_at(0)` 合成原始整数；`version=1, flags=15, counts={emg:40,imu:8,flex:4}, t0_us=0, crc16=55110`）；
   - A07：600 点因果滤波/app_legacy parity 的**已有** A07 固定向量（按路径和 SHA 引用）；
   - A08：55 个 100 ms 箱的合成三路原始输入（固定 RNG seed 20261220；与
     `experiments/A08/minimal_example.py` 相同生成顺序/值）及 7 个 causal
     deployment_full 模型引用；
   - A10：A07 官方 5000 点 EMG + 500 FLEX 整次样例（`[1000,2000)` ms；按路径
     和 SHA 引用）及 full `EMG_FLEX_WS` 模型卡引用。
2. **各关键节点的 Python 期望输出** `python_expected_outputs.v1.json`：
   - 解码：`Channels` 全值/raw、`counts/rates_hz/seq/t0_us/imu_axes/mag_valid/
     crc16/byte_length`（如 `crc16=55110, byte_length=370`）；
   - 滤波：`filtered_first8_uv`、`filtered_sha256_f64le`、`app_legacy_mdf_hz=80.078125`；
   - A07→A10 特征节点：14 维完整 names/units/values（`emg_rms_uV=14.142135623730946`,
     `emg_mdf_Hz=79.98651575314055`, `welch_n_windows=2`, window_start_ms
     `[1000,1256]`；`emg_sample_range=[500,1000]`, `emg_bin_range=[50,100]`）；
   - A10 概率/类别：`predicted_class=lateral_raise`, `confidence=0.5746001341702143`,
     `path=emg_flex_whole_session`, `model_id=a10_emg_flex_ws_full`,
     `model_version=2.0.0`, `feature_version=2.0.0+welch-v04`，5 类概率和 class_order；
   - A08 七模式：每个 mode 的 `feature_dimension`、`feature_tail_bins_50_54`
     (5× dim float32)、`feature_tail_sha256`、`probabilities_bins_50_54`、
     `active_bins_50_54`、candidate 列表；`emg_imu` 有 1 个 flushed candidate
     `[5000,5500)` score .6856902357，其余 6 模式 0 candidate；
   - 下游锚：A13→A09→A10→A11 真实模块链、A16 提示/参考写入顺序、A09↔A15 回执检查，
     供后续 7B/7C 对照；它们都是已存在证据文件的 SHA 锚点，不是本轮重新跑出的
     场景级结论。**场景 A/B 仍为 `not_run_no_single_scenario_run`**。
3. **源模型清单** `frozen_source_models.v1.json`：7 个族、**546 个模型权重 + 546 张
   卡**逐一重算 SHA-256 全部与 manifest 一致（0 失配/0 缺文件）；A10
   `FREEZE-B5-R1` 的 **54 个 critical artifacts** 全匹配。明确分类见 §3。
4. **契约/依赖状态** `contract_dependency_status.v1.json`：contract `1.0.0`，
   `INTERFACES.md` SHA `cb114e0f…4246`、`mdf_profiles.json` SHA `9299ade2…7f71`；
   Python 3.13.9、numpy 2.3.5、scikit-learn 1.7.2、joblib 1.5.2、jsonschema 4.25.0、
   pytest 8.4.2；Node **v24.15.0** 可用（仅离线 7A 对照）；**无新增依赖**；
   `vqf` 仍未安装；**A19 不包含**。
5. **实测**：`verify_batch7_prepare.py --write` 13/13 checks true；新 A00 准备测试
   **4 passed**；全库 **1249 tests: 1248 passed, 1 failed**（唯一失败为既有
   A11-B5 pin `A09-B5-R1` 的陈旧断言，owner A11，A18-B6-D01；不是本轮新增）。
   `--deselect` 该条 **1248 passed / 1 deselected**。**不得报全库全绿**。

## 2. 产物与使用方法

全部位于 `experiments/A00/batch7_prepare/`（除本文件/追加文本）：

| 文件 | 内容 / 用法 |
|---|---|
| `fixed_replay_input.v1.json` | 上述固定输入（198,462 bytes；A02 line、A08 55 箱三路原始数据、A07/A10 路径+SHA 引用） |
| `python_expected_outputs.v1.json` | 各节点期望：decode、A07 filter、14 维特征、A10 分类、A08 7 模式、下游锚；含比较规则 |
| `frozen_source_models.v1.json` | 7 源族、分类、546 权重/546 卡 SHA、A10 freeze/ critical 校验、A08 declared validation、测试夹具清单 |
| `contract_dependency_status.v1.json` | contract 文件 SHA、版本、Python/Node 与依赖版本、可选依赖状态、`a19_included=false` |
| `build_batch7_prepare.py` | 本轮唯一 builder（只写本目录）；重新生成四份 JSON 并验证 |
| `verify_batch7_prepare.py` | 读回文件，按当前 Python 重算并比较；`--write` 写 `verification_result.v1.json` |
| `verification_result.v1.json` | 13 个 checks，`all_checks_ok=true` |
| `pytest_batch7_prepare.log/.xml` | 新 A00 测试 4 passed；全库与 deselect 日志也在同目录 |
| `file_manifest.sha256` | 本准备目录交付文件 SHA 清单（不含自身） |

复现（从 E）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_prepare/build_batch7_prepare.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_prepare/verify_batch7_prepare.py --write
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/pipeline/test_batch7_prepare.py -q
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q
```

**比较容差**（写给 A17/A18）：离散字段必须全等；浮点建议 `rtol=1e-9, atol=1e-12`。
实测发现 A10 RandomForest 的 `predict_proba` 在两个同参 Python 进程间可差 **1 ULP**
（如 lateral_raise `0.5746001341702143` vs `0.5746001341702144`），所以概率浮点
**不能用 bitwise equality 要求**，不能因为 1 ULP 改期望输入或改标签。A07/A08 固定向量
可由本机 Python 逐值复算；`verification_result` 使用 `math.isclose(rel_tol=1e-9, abs_tol=1e-12)`。

## 3. 真实模型 vs 离线前瞻 vs 测试夹具

`frozen_source_models.v1.json::classification_summary`（546 条，weight+card hash 全核）：

| 分类 | 数量 | 族 | 说明 |
|---|---:|---|---|
| `real_frozen_deployment_backup_model` | 21 | A10 `deployment_backup/2.0.0` | **明确 `FROZEN_BATCH5`** / `A10-FREEZE-B5-R1`；1 个 full + 20 LOSO；`EMG_FLEX_WS`、`whole_session`、`welch_v04`、`branch=raw`、`feature_version=2.0.0+welch-v04`。full=`a10_emg_flex_ws_full`；A17 候选源仅 full。 |
| `real_causal_streaming_model` | 147 | A08 `causal_streaming/1.0.0` | 7 个 `deployment_full`（A17 候选源）+ 140 LOSO（仅评估折，不是部署 full）；所有 entry `streaming_eligible=true`；causal offsets -8..0，warmup 50 bins；A08 manifest `sha256_validation={checked:147,failed:0}`。没有单独的 freeze 记录，本快照以 manifest hash 固定（`manifest_sha256` 列在族对象）。 |
| `offline_lookahead_model` | 147 | A08 `offline_baseline/1.0.0` | 147 entries 均 `future_feature_offsets_present=true`、`streaming_eligible=false`；+2/+4 箱未来特征。**永久禁止接入 T1/A17 实时路径**；只可离线对照。 |
| `offline_research_model` | 231 | A05 given 63 + A05 auto 63 + A10 given 42 + A10 auto 63 | A05 全部 `streaming_eligible=false`（given 用全段去均值+全局峰，非因果；auto 为历史 A09 保存边界回测 `production_deployed=false`）。A10 given `deployable=false`、`history_bin256`、`feature_scope=rep`；A10 auto 的 63 是历史自动段消融/第4批 A11 接口候选（full 是 in-sample 研究，不是冻结部署验证）。**不导出端侧**。 |
| `test_fixture`（不在 models/） | — | `tests/unit/A05/_helpers.py::FixedProbabilityEstimator`、A10 `a10_helpers.py::FixedProbabilityEstimator`、A06 `test_a06_review.py::_FixedEstimator`、A08 `_helpers.py::SequenceEstimator/FirstFeatureEstimator`、A08 `test_state_machine.py::_RecordingEstimator`、A07 `test_a07_whole_session.py::_DummyEstimator` | 只在测试内存中；**不能**作为 A17 导出源。另：本准备目录 `fixed_replay_input` 也是合成夹具，不是真实受试者记录。 |

**A17 候选源（由 A00 只读清单给出，尚非 A17 bundle）**：
- A10：`models/A10/deployment_backup/2.0.0/full/EMG_FLEX_WS/{card.json,model.joblib}`
  （model_id `a10_emg_flex_ws_full`，weights SHA `8ba92140…b75d` 等完整 SHA 在
  `frozen_source_models.v1.json` 的 entry 中）；
- A08：`models/A08/causal_streaming/1.0.0/deployment_full/<7 modes>/{model_card.json,model.joblib}`；
- A05：**没有可导出端侧模型**（只有离线研究/回测族），若 A17 需要 A05 只能保留
  unavailable/说明，不得把 offline 候选冒充端侧正式模型。
- 旧 A10 `manifest.json`（105）是 B4 历史快照，不能当当前根；A10 当前根是
  `manifest.v2.json`（126=105+21）；A08 offline_baseline 是前瞻对照，不能载入 T1。

## 4. 固定输入的关键期望数值（直接复核用）

- **A02 decode**（1 个 SMB1 block，合成）：`version=1, flags=15,
  counts={"emg":40,"imu":8,"flex":4}, rates_hz={"emg":500,"imu":100,"flex":50},
  seq={"emg":0,"imu":0,"flex":0}, t0_us=0, imu_axes=9, mag_valid=True,
  crc16=55110, byte_length=370, warnings=[]`。全 3 通道 raw/values 在 JSON
  `nodes.a02_decode.channels` 里。
- **A07 filter**：600 点输入，notch50→band 4-SOS 因果；`filtered_first8_uv` 前 8 个、
  `filtered_sha256_f64le=810a58f3…1047`；`app_legacy` 结果 `mdf=80.078125 Hz,
  mnf=82.70764251920619 Hz, df=0.9765625 Hz, window_samples=512, n_windows=1`
  （JS 对照向量在 `experiments/A07/fixed_vectors/app_legacy_node_parity.v1.json`）。
- **A08 causal 7 模式**：55 箱；前 50 箱 warmup 无概率（NaN）；50–54 五个概率见
  expected `nodes.a08_causal_streaming.modes.<mode>.probabilities_bins_50_54`。
  例如 `emg_imu_flex`: `[0.40703717,0.50228374,0.48409591,0.42809944,0.46215181]`；
  `emg_imu`: `[0.68569024,0.61873667,0.67069366,0.68167097,0.58474709]`，active
  全 True 并有 candidate `a08-causal-emg_imu-0000`：[5000,5500) ms、score
  0.6856902357、`available_at_ms=5500.0`、`onset_available_at_ms=5100.0`、
  `status=flushed`、`complete=False`、reason `stream_flushed_before_exit_confirmation`；
  `n_bins=5`。其余 6 模式候选中 0。`rest_reference` 为
  `emg_rms_median_uv=60.73738166506154`, `flex_median_adc=1001.8235614293449`,
  IMU median `[-0.05738066307003449,-0.01309369463160657,0.0003963851712580238]`。
- **A07 整次→A10**：14 维 values（顺序）：
  `[14.142135623730946,79.98651575314055,-2.281143732427559,-1.5883081483896966,
  0.08955507300210369,0.4650335994690531,0.9972334612295979,1.0002579557887281,
  0.9997205464219608,1.002997082194347,-0.009782871878623962,-0.8190188165833894,
  -1.4391356949640222,-1.6301409198546468]`；n_windows=2；
  `window_start_ms=[1000.0,1256.0]`；probabilities
  `{bench:0.3241854068670433, curl:0.0, fly:0.021886442466798987,
  lateral_raise:0.5746001341702143, shoulder_press:0.07932801649594337}`（**±1 ULP
  容忍**）；predicted `lateral_raise`；path `emg_flex_whole_session`；
  `a07_provider=smartmuscle.emg_features.whole_session_features`（默认 provider 生效）。
- **下游锚**：`a13_a09_a10_a11_chain`（37 帧、candidate `[0,1200)`、turn 600 ms、
  A09 event_units=1、phase `[concentric 0–600, eccentric 600–1200)` pending、
  four_stage=false）和 `a16_prompt_reference_write_order`（normal order
  get_reference→decide_feedback→update_reference；suspected_merge 不更新参考、0 反馈）
  来自 `experiments/A00/batch5_integration/real_upstream_chain_audit.json`、
  `experiments/A00/batch6_integration/scenario_order_audit.json` 与
  `experiments/A16/round2/round2_integration_evidence.json` 的 SHA 锚定摘要。

## 5. 本轮实测、验证与文件摘要

- 新 A00 准备测试：**4 passed**（1.35 s；`tests/pipeline/test_batch7_prepare.py`；
  JUnit `test_results_batch7_prepare.xml`）。其中一项调用
  `verify_batch7_prepare.verify_all()` 重算所有节点/清单/契约状态。
- `verify_batch7_prepare.py --write`：**13/13 checks true**（`verification_result.v1.json`）。
- 全库原样：**1249 tests: 1 failed, 1248 passed in 34.21 s**；唯一失败
  `tests/unit/A11/test_a11_batch5_integration.py::test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route`
  （旧 pin `A09-B5-R1` vs 实际 `A09-B6-R1`）→ owner A11，A18-B6-D01。
  `--deselect` 该条：**1248 passed, 1 deselected,34.26 s, exit0**。
  日志：`pytest_all.log`、`pytest_all_excluding_a11_stale.log` 与相应 JUnit。
- 源模型校验：546 weight+546 card SHA 全匹配、0 缺文件；A10 critical 54/54、
  A08 declared `sha256_validation` 两个 profile 各 `checked=147,failed=0`；
  A10 freeze record SHA 与 manifest 固定。未修改任何模型/清单/契约。
- 本轮只写 A00 授权路径：`experiments/A00/batch7_prepare/`、
  `tests/pipeline/test_batch7_prepare.py`、`docs/integration/batch7_preparation.md`、
  `docs/integration/integration_log.md`（追加）、`README.md`（更新状态/导航）、
  `reports/handoff/A00_交接报告.md`（追加第 7 批准备节）。无 A19、无其他角色文件修改。
  未运行 `ruff` 的默认缓存等共享路径写操作；pytest 用 `-p no:cacheprovider`，python `-B`。

## 6. 未完成 / 不是实测 / 后续入口

- **A17 尚未在盘上交付**（没有 `deployment/`、`models/bundles/`、`tests/unit/A17/`、
  `experiments/A17/`、`docs/modules/A17.md`、A17 handoff）。本材料只是 A00 准备的
  输入/期望/源清单，**不是** 7A 导出完成，也**不是** 7B/7C 流/事件/提示接管。
- **没有 Python↔JS 实际对照结果**：本批只给出 Python 期望与 Node 版本；A17 需按
  本固定输入做 7A 的特征/概率/类别/阈值 parity，以及 7B/7C 的流/事件/修订/提示。
- **无 A18 第7批验收**、无 12 次右弯举/10 次双臂推肩端到端场景、无真实视频/设备/
  同步/校准/负重/参考；A00 runtime 仍未注册任何 `ModuleBinding`（A14-A16/A09 等
  无生产 runtime 接线）。
- **A18-B6-D01 仍开**：A11 版本 pin 使全库 1 failed（1249 tests / 1248 passed）；
  当前不能报全绿。A15-B6-GAP-01/02、A06 vqf、A11 四阶段标签、A10 端侧等旧缺口
  仍存在，均未由本准备关闭。
- **概率 1 ULP**：见 §2，比较规则已放宽为相对/绝对容差；不得要求 bitwise 概率。
- **A19 未接**：`contract_dependency_status.a19_included=false`；没有秤/支撑
  数据或模块注册/消费。

**给 A17 的最小使用顺序**：读 `fixed_replay_input.v1.json` → 读
`python_expected_outputs.v1.json` → 对照 `frozen_source_models.v1.json` 的
`deployment_candidate_shortlist`（A10 full 1 + A08 causal deployment_full 7）→
7A 建立 Python/JS 特征/概率/类别 parity → 未通过时报告 first divergence（字段/值）
而不是修改 gold 输入 → 通过后再请求 A18 独立验收；7B/7C 另按 A17 任务书推进。
