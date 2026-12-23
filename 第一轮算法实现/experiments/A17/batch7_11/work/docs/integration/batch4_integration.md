# A00 · 第 4 批集成记录（A09 / A10 / A11 / A05-B4）

| 项 | 值 |
|---|---|
| 集成标识 | `A00-B4-I1` |
| 日期 | 2026-12-21（Asia/Shanghai） |
| 状态 | **可运行范围集成通过（7/7 H01–H07、单场 raw-data 全链通过、625 tests passed）；无阻塞测试失败；有 A09 文档/通知接口与 A01/A17 契约待办** |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2`；未改 A01 冻结文件 |
| A09 | `A09-B4-R1`，配置 `A09-CFG-B4-R1` |
| A10 | `A10-B4-R1`，配置 `A10-CFG-B4-R1`，模型 `1.0.0` |
| A11 | `A11-B4-R1`，配置 `A11-CFG-B4-R1` |
| A05-B4 | `A05-B4-R1`（delivery），运行实现仍 `A05-B3-R1`，given/auto feature `a05_given_segment.v1.0.0`，自动模型 `1.0.0` |
| A00 | 包 `0.2.0.dev0`；新增 A09 通知适配，未改 1.0.0 冻结面 |
| 证据等级 | 合成接口/保存预测复核/原始波形重训（A05 so-far 已有产物）/离线单场贯通探针；**非在线因果、非端侧、非独立实测** |

本报告核对的是实际文件与复算证据，不把各负责人自报数字直接抄作通过。
A00 全部新证据在 `experiments/A00/batch4_integration/`；上一轮报告
`docs/integration/batch3_integration.md` 保持不变。

## 1. 结论摘要

- 进批原状先跑全库 **622 passed**；A00 为 A09 通知适配新增 3 个回归后，
  当前全库 **625 passed / 0 failed / 0 errors / 0 skipped，exit 0**（24.43 s）。
- 本批四个角色：A09 **80**、A10 **61**、A11 **57**、A05 **29** passed；
  前序回归 **398** passed。四者合计 227 + 398 = 625。
- A00 独立 H01–H07 审计 **7/7 全通过**；单场原始数据
  A02→A08 保存候选→A09 拆分/计次→A00 RevisionLedger→A10 分类→A11 分相→
  A05 自动段质量 **七个阶段全 ok**（`end_to_end_session_audit.json`）。
- 单场选用 `SIM02:curl`（`sess-0bde220270e5f598`）：29 个主候选 + 30 个 FLEX
  候选经 A09 historical 规则得到 30 个有效叶（1 个父段被拆成 2 个孩子）；
  30 个 A10 分类全 `curl/imu9_bp`，A11 30/30 与保存 H05 转向点一致，
  A05 9 维自动模型 30/30 概率与保存 OOF 逐值一致，其中 1 段被识别为
  contaminated（p=0.7844783421932657），正好是参考 flag 段。
- A05-B4 自动段回测与 H06/H07 给定段历史结果**分表**：自动段 primary
  3,106 段上 6D AP **0.868877354**、9D AP **0.878396629**；未复用给定段 AP。
- A00 新增/修正：`RevisionLedger` 接受 A09 的 `set_revision`/`affected_ids`
  全量通知、空 `creates` 的撤回、同 id 内容修订、迟到证据重拆的已撤回父段，
  以及 same-ingest 临时父 id 的失效；新增
  `tests/pipeline/test_a09_notice_adapter.py` 3 条真实 A09 序列测试。
  未替 A09/A10/A11/A05 改业务代码。

## 2. 版本、输入、配置、模型引用

### 2.1 实际输入与摘要

| 输入 | 版本/摘要 |
|---|---|
| D 数据清单 | A03 manifest digest `9c440148919b1c6be2828168ab994ecccc079820ea64e13e83017a0e2cf98e61`；100 场 / 20 人 / 300 组 / 3,173 rep / 57 flag |
| D 原始数据 | 450,000 blocks；EMG 18,000,000、IMU 3,600,000、FLEX 1,800,000 样本（A02 full audit，100 场，all_ok=true） |
| A09 历史复算 | `experiments/A09/historical_split_check.json`；source 事件明细 sha `a5b1fd87…4b75`；对照 CSV sha `597b4bef…5ac`（复算时与原记录一致） |
| A10 物化 A09 段 | `experiments/A10/a09_actual_prediction_segments.json`，sha `a09d8df3117db859f8fad9702be5f962a8afd4a1328c6032a94b3c68d828bcc0`；3,139 段 |
| A08 保存候选 | `experiments/A08/historical_predictions.csv`，sha `97e17beac6184ef8f4ead52f07f9f3555b68e2954e4141b938af90fcd6f113a6`；用于单场 chain 的 offline_baseline 候选 |
| 旧自动分类预测 | `experiments/A10/historical_auto_predictions.csv`（9,310 行）、`experiments/A10/historical_auto_metrics.json` |
| A11 历史单换向 | `experiments/A11/historical_single_turn_metrics.json`；`historical_single_turn_predictions.csv` sha `e2373aff…9e1d2`；3,106 行 |
| A05 给定段基线 | `experiments/A05/batch3/loso_metrics.json`；`loso_predictions.csv`；3,173 行 / 57 flag |
| A05-B4 自动段回测 | `experiments/A05/batch4/{auto_backtest_result,auto_loso_metrics,auto_matching_summary,auto_unjudgeable_summary,auto_fold_audit}.json`；`auto_loso_predictions.csv`；3,139 段 |
| A00 上游快照 | `experiments/A00/batch4_integration/upstream_snapshot_b4.sha256` **681 文件全 OK** |

### 2.2 版本/配置摘要

- A09 `repetition_config.v1.json` sha256
  `ee314a6b306946528574b0a9ebd186407331ecadfdae1cd99c6b7a71397106eb`，
  config `A09-CFG-B4-R1`。
- A10 `classification.v1.json` sha256
  `007d3474472dd7c246eae23747a54f745cd9c28e6e20ae57235ed204daa519d8`，
  `A10-CFG-B4-R1`，与 root manifest 的 config SHA 对照一致。
- A11 `phase.v1.json` sha256
  `dcdbadca998a3b8d0d4492b8a359f1a9123725770d7355e7822588a6a0f11d9f`，
  `A11-CFG-B4-R1`。
- A05 auto `auto_backtest.v1.json` sha256
  `50d466d1eeddcf9d86437494ecf2edc879cc3c22f1743bd0e0f6ae06458e1e9f`，
  delivery `A05-B4-R1`；A05 given 基线配置未改（baseline
  `78135e6b…f33e`、causal `de005dc1…7481`）。
- 模型清单核对：
  - `models/A05/given_segment/1.0.0/manifest.json`：60 LOSO + 3 research_full，
    63 个 model SHA 与 63 个 card SHA 全匹配；`streaming_eligible=false`；
  - `models/A05/auto_segment/1.0.0/manifest.json`：60 LOSO + 3 research_full，
    63 个 model SHA 与 63 个 card SHA 全匹配；`boundary_source=a09_auto`，
    `streaming_eligible=false`、`production_deployed=false`；
  - `models/A10/auto_segment/1.0.0/manifest.json`：63（60 LOSO + 3 full），
    `models/A10/given_segment/1.0.0/manifest.json`：42（40 LOSO + 2 full）；
    105 条的 weights SHA、card link/model_id/mode/feature_version 全匹配；
    root 两个 family manifest SHA 与文件一致，`model_count=105`；
  - A05/A10 未冒充 contract `model_manifest`：A10 IMU-only 的 mdf_profile 为
    null，A05 为 `a05.model_manifest.v1`；A01 `mdf_profile` 三枚举不适用（待办
    见 §8）。A10 `deployment_backup.available=false`，无 IMU 备用不造权重。
- 依赖：A00 `pyproject.toml` 已含 `jsonschema>=4.18`、`numpy>=2.0,<3`、
  `scikit-learn>=1.7,<1.8`、`joblib>=1.5,<1.6`，本批运行模块未新增直接依赖；
  A10 复现脚本额外使用本机 pandas 2.3.3（不在生产 import 中），本机已有。
  `smartmuscle.__version__=0.2.0.dev0`、contract `1.0.0` 未变。

## 3. 接口、依赖与适配

- **A09**：`RepetitionLedger(session_id,set_id,branch=...)` 的
  `ingest_candidates/resolve_pending/active_reps`，通知 `RecomputeNotice`；
  `historical` 分支只作保存预测复算，`deployment` 才读 FLEX/方向证据并
  pending/T4 重算。已实际调用真实 A09 候选/证据序列（80 tests）。
- **A10**：`extract_features(rep,signals,profile)`、`classify_for_a11`、
  `load_classifier_model` 等可调用。用 9 轴 IMU + `mag_valid=True` 走 `imu9_bp`；
  无 IMU 时 `classify_rep` 返回 `unavailable`，不会回退历史 LR。A10 的
  `full/` 是全量 in-sample 研究候选，不拿它报 LOSO；历史给定 L/LR 只走
  `classify_historical_given` 离线对照。
- **A11**：`turn_candidates(rep,signals)` 返回 5 个历史候选和
  `preferred=axis_plus_flex`；`resolve_phases(..., predicted_class, vision=None)`
  产出两段待定阶段。没有真实视觉时不伪造 confirmation；没有真实独立标签的
  四阶段(extended)路径未作为 H05。
- **A05-B4**：`assess_auto_rep(raw, AutoSegment(...), auto_model)` 接受
  `boundary_source=a09_auto` 模型，given 模型仍拒绝；自动模型使用 `.bin`/
  `auto_model_card.json` 与给定段 63 个 joblib 分开。
- **A00 适配（本轮改动）**：`smartmuscle/pipeline/revisions.py` 的
  `RevisionLedger.apply` 现接受 A09 `RecomputeNotice.to_dict()`：
  `set_revision`（与旧 `revision` 二选一且冲突拒绝）、`affected_ids`、空
  `creates`、撤回后迟到重拆、同 id 内容修订与 same-ingest 临时父 id。
  `Pipeline.apply_revision` 文档要求 A09 侧用 `.to_dict()`；
  `tests/pipeline/test_a09_notice_adapter.py` 3 条 + 原 pipeline 45 条 = 48 passed。
  没有把任何 A09/A10/A11/A05 模块注册为 runtime `ModuleBinding`。

## 4. 单场原始数据贯通（A00 B4 集成探针）

`experiments/A00/batch4_integration/end_to_end_session_audit.py`，
选择 `SIM02:curl`（`sess-0bde220270e5f598`），一次运行同时通过七个阶段。

1. **原始数据 A02**：`load_session` 从 CSV 只读载入，EMG 180,000（500 Hz）、
   IMU 36,000×9（100 Hz）、FLEX 18,000（50 Hz），三路
   `filtered=false`，起点均为 0 ms；本场参考 30 reps、1 个 flag。
2. **候选 A08**：从 `offline_baseline` 的已保存预测筛出本场
   `emg_imu_flex` 29 个主候选、`flex` 30 个 FLEX 候选；这是**旧预测保存候选**，
   不是重跑新模型或在线因果候选。
3. **拆分/计次 A09**：`RepetitionLedger(branch="historical")` 处理后 30 个
   confirmed countable 叶，`completed_roundtrip=30`、`event_units=30`、
   pending=0；结果边界集合与 A10 物化的 30 段**完全相同**。其中唯一拆分为
   `a08-b4-activity-27`（父 [252900,258700)）→
   `rep-a08-b4-activity-27-s1` [252900,255400) /
   `s2` [255700,258700)，gap [255400,255700)；父 `superseded/countable=false`。
4. **A00 RevisionLedger**：把真实 A09 `notice.to_dict()` 传给
   `pipeline.apply_revision`（1 条通知，`applied`），当前视图 30 leaf 与 A09
   一致；证明新适配器已实际接上。
5. **分类 A10**：用 LOSO-SIM02 的 BP 模型对 30 段分类，30/30 `available`、
   path=`imu9_bp`，全部预测 `curl`；与 A10 保存的 9,310 行 BP 预测/
   confidence 出入 0。注意这是原始波形重训模型搭配已保存 A09 边界，
   **不是**在线因果结果。
6. **分相 A11**：30/30 `turn_candidates.status=available`、
   `preferred=axis_plus_flex`，30/30 predicted turn 与 A11 保存的 H05 文件
   一致。选中 split 孩子 `[252900,255400)`：turn=253980 ms，保存参照
   `reference_ecc_start_ms=254028`，绝对误差 48 ms；两阶段
   concentric [252900,253980) / eccentric [253980,255400) 半开无重叠，
   A01 phase record 两段 `validate_record.valid=true`。无视觉，因此 30/30
   `status=pending, reason=vision_unavailable`、`four_stage_complete=false`
   （未伪造完成）。
7. **质量 A05-B4**：使用 `auto_segment/loso/fold-01/dim-09` 的真实 auto 模型
   和同一场原始 EMG/加速度/FLEX，30/30 概率与 A05 batch4 保存 OOF 逐值
   一致（最大差 0）；29 clean + 1 contaminated：`[42000,44700)` 的
   p=`0.7844783421932657`，映射参考 `set1:rep3` 且 flag=1；`given_segment_ap_reused=false`。

**边界**：候选是 A08 **历史已保存预测**；A10/A05 为原 LOSO 模型重训产物；
该探针是离线历史复放，不是从零跑因果检测，也不是在线/端侧/独立实测。
A11 四阶段没有独立标签，未做精度/覆盖率验收。

## 5. H01–H07 历史对照（实际值全对；按证据等级分开）

由 `historical_h01_h07_audit.py` 读入并逐项断言，输出
`historical_h01_h07_audit.json`（`rows` 七项 `ok=true`）。
表中“实际值”为只读核对；不把历史数字当新方法/实时性能。

| 编号 | 实际核得 | 证据等级（不可混写） |
|---|---|---|
| H01 | 20 编号、100 场、300 组、3173 rep、57 flag；450000 blocks；EMG 18,000,000 / IMU 3,600,000 / FLEX 1,800,000 | 数据清单+已有 A02 full audit（`all_ok=true`；本轮未重跑 105 s 全量） |
| H02 | n_pred **3079**、start TP **3079**、双边界 TP **2995** | saved_prediction_replay_no_retraining |
| H03 | n_pred **3139**；起点 FN **34**、FP **0**、F1 **0.9946134347**；双边界 TP **3106**、FN **67**、FP **33**、F1 **0.9841571610** | saved_prediction_replay_no_retraining（A09 historical 规则，只读旧预测） |
| H04 | 同拆分 3139 行：B joint correct **3041**、BP **3052**；BP 联合 F1 **0.9670468948** = 2×3052/(3173+3139=**6312**)；`class_sequence_reproduction` B/BP/SP 9310/9310 逐格一致 | **raw waveform 重训**的 LOSO 分类器 + 保存预测边界 |
| H05 | 双边界 3106 段；非弯举 2478 段 MAE **7.3841807910 ms**、弯举 628 段 **37.4235668790 ms**、整体 **13.4578235673 ms**；24 段>100 ms 全在弯举；四阶段=未验证 | 保存预测选择+原始波形离线复算（无重训、非在线） |
| H06 | 给定段 6D AP **0.9233640297**（det 52/FP4/miss5）、9D AP **0.9387397842**（det 52/FP3/miss5）；n=3173、正57、覆盖1、拒判0 | **raw waveform 重训**的给定参考边界 LOSO（第3批产物） |
| H07 | 6维 L 准确率 **66.7192%→66.72%**（错1056），14维 LR **73.3375%→73.34%**（错846）；`history_bin256`，**不可部署** | 历史给定段消融**重训**（A10，给定/历史表） |

### 5.1 必须分开的第四类证据：A05-B4 自动段回测

`experiments/A05/batch4/auto_backtest_result.json` 是**原始波形重训 +
A09 历史自动边界**的新结果，不是 H06/H07 的给定段数字，也不是在线 A09：

- 3,139 个自动段；双边界匹配 `auto_rows.tp=3106`、`tail=33`、起点匹配 3139；
  1 个正例无任何自动段、33 个无 strict 边界（已单列 unjudgeable，不并入主分母）。
- primary 双边界 3,106（56 正 / 3,050 负）：**6D AP 0.8688773540**、
  **9D AP 0.8783966287**，det 44 / 42；FP 10 / 9；miss 12 / 14；coverage1、
  rejection 0、given_segment_ap_reused=false。
- sensitivity 全部起点匹配 3,139：6D AP **0.8577775658**、9D AP
  **0.8656143595**（不是主结果）；2D 主 AP 0.5076208691。
- A05 的 33 个 boundary-tail/34 个无自动段参照是已声明覆盖缺口；
  “给定 H06/H07” 与“自动 A05-B4” 必须分别呈现。

### 5.2 “旧预测复核 / 重训 / 因果回放”边界

- **旧预测复核（无重训）**：H02/H03 的 A09 split；H05 的预测筛选/波形复算；
  H01 数据清点。没有在本轮改任何模型权重或重新训练。
- **重训（已有产物，本轮只核对）**：H04（A10 自动段）、H06（A05 给定段）、
  H07（A10 历史给定消融）；A05-B4 自动段是重训的另一份独立证据。
- **因果回放单列**：本轮没有把 A08 的 `causal_streaming` 或第3批的 480-bin
  前缀回放计入 H01–H07；第3批的证明仍在
  `experiments/A00/batch3_integration/`。A09 的 `historical` 分支也不得
  当在线部署分支。以上 H 数字均**不是**实时因果/端侧成绩。

## 6. 回归、执行命令与文件完整性

从 E 执行，全部设置 `PYTHONDONTWRITEBYTECODE=1 python3 -B` 与
`-p no:cacheprovider`（JUnit 文件在 `experiments/A00/batch4_integration/`）：

```bash
python3 -B -m pytest -p no:cacheprovider -q \
  --junitxml=experiments/A00/batch4_integration/test_results_all.xml
# 625 passed in 24.43s，0 failed/errors/skipped

python3 -B -m pytest -p no:cacheprovider tests/unit/A09/ -q   # 80 passed
python3 -B -m pytest -p no:cacheprovider tests/unit/A10/ -q   # 61 passed
python3 -B -m pytest -p no:cacheprovider tests/unit/A11/ -q   # 57 passed
python3 -B -m pytest -p no:cacheprovider tests/unit/A05/ -q   # 29 passed
# 前序 A01/A00/A02/A03/A04/A08/A18+integration/regression/performance: 398 passed
# 227 + 398 = 625，未重复/遗漏

python3 -B experiments/A00/batch4_integration/historical_h01_h07_audit.py  # exit 0
python3 -B experiments/A00/batch4_integration/end_to_end_session_audit.py  # exit 0
python3 -B experiments/A00/batch4_integration/model_manifest_audit.py      # exit 0
python3 -B experiments/A00/batch4_integration/a09_to_a00_notice_probe.py   # A09 待办证据
python3 -B experiments/A00/batch4_integration/integration_audit.py        # all_ok=true
```

- 全库 JUnit：`tests=625, failures=0, errors=0, skipped=0`；进批初始
  622 passed（当时尚无 A00 新 3 条适配测试），加入后最终 625。
- 文件 manifest：`experiments/A10/file_manifest.sha256` 262 OK；
  `experiments/A11/file_manifest.sha256` 40 OK；
  `experiments/A05/batch4/file_manifest.sha256` 152 OK。
  A09 没有交付自己的 `file_manifest.sha256`（模型旁清单也没有），A00 用
  681 文件 `upstream_snapshot_b4.sha256` 固定实际交付；该 snapshot 全 OK。
- A05 batch3 manifest 属批前历史快照：追加 A05-B4 后 5 个源文件改变，
  旧 snapshot 已不应用于当前；当前依据是 A05 batch4 manifest 与 A00 snapshot。
  前序 A00 batch3 manifest 同样为历史，不再当当前清单。
- 模型/文件审计：`model_manifest_audit.json`：A05 given 63/auto 63、
  A10 105（auto 63 / given 42）全部权重 SHA/card link/feature version 匹配；
  `a10 root_config_sha_matches=true`。未运行新的训练/安装/网络/服务。
- 没有新增 `__pycache__`/`.pyc`/`.pytest_cache`；A00 只写其授权路径并新增
  `tests/pipeline/test_a09_notice_adapter.py`、更新 A00 docs/README/交接。
  `smartmuscle/core`、contracts 未改。

## 7. A05-B4 回测的 `file_manifest` 与目录边界

A05-B4 新增 `configs/A05/auto_backtest.v1.json`、`experiments/A05/batch4/`、
`models/A05/auto_segment/1.0.0/`、对应 tests/docs/handoff；给定段模型与
`experiments/A05/batch3` 原模型保持不动。A00 只读，未改其任何文件。
A09/A10/A11 的 `file_manifest` 范围各自覆盖 batch4 实际交付；A09 缺整体
manifest 的补强记录见 §8。

## 8. 首个分歧、待返修人和待办

- **实跑测试/数值失败：0**；H01–H07、7 阶段 chain、模型/文件 manifest 均
  通过。第一个真正接口分歧不是算法数值，而是 A09 通知转换：

  1. **A09 `RecomputeNotice.to_a00_notice()` 丢 `affected_ids`（待返修人 A09）**：
     `docs/modules/A09.md:326` 及交接声称它是 A00 形状并含
     `affected_ids/earliest_affected_ms`，实际返回 7 个 key（无
     `affected_ids`、`reason`、`revision_time_ms`）。对同 id 内容修订，
     `replaces=[]`、`creates=[]`，直接调用旧 A00 会抛
     `RevisionError: revision notice has no creates, replaces or affected_ids`
     （`a09_to_a00_notice_probe.json`）。A00 的适配已接受**完整**
     `notice.to_dict()` 并成功 `applied`（affected `rep-m`）；A09 应修文档/
     方法把 `affected_ids` 带上，或明确只支持 `to_dict()`。A00 不修改 A09。
  2. **A09 没有整体交付 `file_manifest.sha256`（待补，A09，低风险）**：
     A00 `upstream_snapshot_b4.sha256` 681 条已覆盖；不是功能失败。
  3. **A01/A17 契约待决（非失败，承接第 3 批）**：A05 `a05.model_manifest.v1`
     与 A10 的 `a10.model_manifest/artifact_manifest` 不能填入 A01
     `model_manifest.mdf_profile` 三枚举（A10 IMU-only 为 null，A05 是局部
     特征族）；A10 105 模型里有 42 个给定段卡有 A01-valid、63 auto 不能装成 contract
     记录。需 A01 下一版决定扩展/映射，A17 决定导出引用。A09/A10/A11/A05
     具体签名、返回 schema 亦尚未由 A01 冻结；A00 不冒充已冻结。
  4. **A01 上批 `rate` 文字仍未关闭**（延续 batch2）：`OBJECT_DICTIONARY.md:199`
     的英文方向仍与 `INTERFACES.md §4.2`/core timing/A02 相反；A00 按公式
     执行；需 A01 下一版勘误。本批未改该冻结文件。
  5. **A09 pending_window/evidence tolerance 仍未冻结**（上批遗留，示例值）；
     A05/A11 的若干阈值/预算亦为未校准提案，不能宣传成实测阈值。
- **未运行/不可外推**：A09 真实 A13 视觉候选/A15 配对回执、在线 A09 流；
  A10 无 IMU 的 EMG+FLEX 部署备用/覆盖率（A07 未交付，`EMG_FLEX_WS` 无权重）、
  A06 真实复判；A11 真实 A13 `ElbowTrajectory`/A04 对象联调与完整四阶段精度
  （没有独立标签）；A05 T1 群体 AP/阈值/校准、真实因果流/端侧/独立实测。
  A00 未把任何新模块注册为 `ModuleBinding` 或声称 runtime 端到端。
- 需要 P0/P1 修复的业务算法缺陷：无新发现；上列接口/文档待办与覆盖缺口
  不掩盖成通过。A18 独立验收仍待主控安排。

## 9. 下一步

1. A09 修 `to_a00_notice` 的 `affected_ids` 缺口并补一份整体
   `file_manifest`；A00 当前集成代码/报告使用 `to_dict()`，不依赖该待修方法。
2. A01 处理 rate 文字并决定 A05/A10/A11/A09 的模型清单/接口扩展；
   A17 按 eligibility（auto/given、streaming 不可混）做源模型导出。
3. A00 后续按已冻结接口做 runtime 适配；T1 只能走因果质量/检测，
   不能拿 A05 given/auto 整段模型或 A10 given 历史模型；A09 待 A13/A15
   真实输入后重测多源去重。
4. 补跑 A18 第 4 批独立验收和真实设备/在线到达；本报告不把
   A04–A11 的离线/合成数字当端侧或临床性能。
