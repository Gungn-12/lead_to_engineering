# A00 · 第 5 批集成记录（A06 / A07 / A12 / A13 + A09/A10/A11 回接）

| 项 | 值 |
|---|---|
| 集成标识 | `A00-B5-I1` |
| 日期 | 2026-12-21（Asia/Shanghai） |
| 状态 | **本轮新增范围集成检查全部通过；当前全库 959 passed / 1 failed，唯一失败是 A18 旧验收断言过期（不是业务回归）** |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2`；未改 A01 冻结文件 |
| A06 | `A06-B5-R1`；配置 `A06-CFG-B5-R1`；feature `A06-FEAT-B5-R1`；review `A06-REVIEW-B5-R1` |
| A07 | `A07-B5-R1`；配置 `A07-CFG-B5-R1` |
| A09 | **`A09-B5-R1`**（配置仍 `A09-CFG-B4-R1`） |
| A10 | **`A10-B5-R1`**；配置 `A10-CFG-B5-R1`；模型 **2.0.0**；freeze `A10-FREEZE-B5-R1` |
| A11 | **`A11-B5-R1`**；配置 `A11-CFG-B5-R1` |
| A12 | `A12-B5-R1`；配置 `A12-CFG-B5-R1` |
| A13 | `A13-B5-R1`；配置 `A13-CFG-B5-R1` |
| A00 | 包 `0.2.0.dev0`；本轮只改 A00 授权的新证据/文档，未改 A06/A07/A09/A10/A11/A12/A13 业务代码 |
| 证据等级 | 合成固定向量/接口样例 + 真实 A06/A07/A09/A10/A11/A12/A13 模块调用 + 保存预测/历史复核；**无真实视频关键点、无真实设备、无在线因果、非独立实测** |

A00 新证据在 `experiments/A00/batch5_integration/`。上轮 `batch4_integration.md`
是历史记录，未被改写。

## 1. 结论摘要

- A00 的 12 项第五批集成 checks 全部 true：依赖声明、三种 MDF、时间轴隔离、
  行程统计、真实上游链路、B5 模型清单、前序 H01–H07、7 个角色单测、
  定向上游回接测试、测试分区、排除已知陈旧项的全库、当前文件 manifest。
- 角色测试：A06 **73**、A07 **73**、A09 **90**、A10 **71**、A11 **68**、
  A12 **86**、A13 **63**，合计 **524 passed**；其它前序（排除唯一陈旧项）
  **435 passed**；合计 **959 passed**。
- **全库按原样运行是 `960 tests, 959 passed, 1 failed`（30.75 s）**。唯一失败
  `tests/unit/A18/test_batch4_acceptance.py::test_batch4_known_a09_notice_defect_minimal`
  仍断言 A09 的旧接口缺陷存在（`to_a00_notice_has_affected_ids is False`），
  而 A09-B5-R1 已修该缺陷为 True。`--deselect` 该旧断言后为
  **959 passed, 1 deselected（29.77 s，exit 0）**。责任 **A18（更新 batch4
  验收数据/测试）**，见 §6。
- **三种 MDF**：`history_bin256` / `app_legacy` / `welch_v04` 的 8 个固定输入
  × 3 个 profile 逐字段完全一致（24 组，0 差异）。它们是不同定义，不可互换：
  80 Hz 768 点下 welch_v04 MDF `79.9865157581 Hz`，history/app 为
  `80.078125 Hz`；255 点下 welch/history `window_too_short`，app_legacy 仍
  可算 `78.125 Hz`；tiny_80hz_256 下 welch `low_power`，history/app available。
  `history_bin256` 对历史 3173 行 3173/3173 匹配，最大差 `5.0e-6 Hz`；
  welch 与历史最大差约 `1.4123 Hz`（定义不同，不作一致性断言）。
- **时间轴隔离**：A07 `phase_features` / `whole_session_features` 签名无
  progress/template 参数；A07 官方 A12 样例从 `process_emg` 重放逐字段相等。
  A12 投影只增加 progress，86 个 envelope 的 `time_ms`（10325…11175，
  10 ms 网格）与 `value_uv` 逐点保持；MDF `79.9863879724 Hz` 不变，
  仅增加 `progress_start/end=[0,50]` 与 Welch 窗 progress。A13 的 37 个
  原生帧 `t_ms`（0…1200 ms，33.333 ms 间隔）在 `extract_trajectory` 后逐值相同。
- **行程统计**：A13 12 次合成弯举 `total=12, achieved=9, below_target=2,
  unknown=1`，`judgeable=11`，`achieved_rate=9/11=0.8181818`，
  `coverage=11/12=0.9166667`，`conservation_ok=True`。加 2 个 failed_attempt
  不改变总分母（仍 12/11、rate/coverage 不变）；同一结果重复两份只归并一次
  （`duplicates_merged=1`，total 仍 12）；全遮挡 coverage=0/rate=null，
  空集合两者 null。`synthetic_checks.json` 28/28。
- **真实上游替换替身**：实际调用 A13 `extract_trajectory → visual_candidates`
  → A09 `RepetitionLedger.ingest_visual_candidates` → A10-B5 实际保存
  `predicted_class=curl` → A11 `turn_candidates/resolve_phases`：合成关键点
  37 帧得到 1 个候选/1 个 A09 事件，A11 零轴退化为 `axis_degenerate`，
  用 A13 vision 得 turn **600 ms**、二阶段 `[0,600)`/`[600,1200)` pending，
  来源 `('arm-ring','video-cam-1')`，两 phase A01 记录 valid。
  另直接以 A07 官方 14 维样例调用 `classify_rep` **不显式传 provider**，
  A10 自动使用 `smartmuscle.emg_features.whole_session_features`，得
  `lateral_raise / emg_flex_whole_session / confidence 0.5746001342`。
  A06 真实 review 回接：1239 可复判、BP 1184 对/55 错、0/20 折正增益，
  428 个冲突只标 flag、`review_applied=false`、0 覆盖。
- **A09→A00 通知缺口已由 A09-B5 修复**：`to_a00_notice()` 现在含
  `affected_ids/set_revision/reason/revision_time_ms`；同 id 内容修订的真实
  通知经 A00 `build_pipeline().apply_revision(to_a00_notice())` 依次
  `applied/applied`，仍可单 active 叶。上轮 A00 的 `to_dict()` 兼容也仍在。

## 2. 版本、配置、输入与依赖

### 2.1 配置与版本实得

| 角色 | 版本 | 配置文件（sha256） |
|---|---|---|
| A06 | `A06-B5-R1` / `A06-CFG-B5-R1` | `configs/A06/orientation.v1.json` `ff1dc7870f2661ce22e9295bc8313f80be620b78b2cfe5dbf9254c2c4b653577` |
| A07 | `A07-B5-R1` / `A07-CFG-B5-R1` | `configs/A07/emg_features.v1.json` `da828784cd84dd38f6526525a58535f66a24f7de4ff78953e72a4db117639dec` |
| A12 | `A12-B5-R1` / `A12-CFG-B5-R1` | `configs/A12/alignment.v1.json` `d115003d08a440689826a122cab042c496520aeaf4a9d4f2601b6c325bf92f42` |
| A13 | `A13-B5-R1` / `A13-CFG-B5-R1` | `configs/A13/vision.v1.json` `f6d072ec34896181a677290ae1a211a6805c41b237f69a2f6f420cab77ebe7ca` |
| A09 | `A09-B5-R1` / `A09-CFG-B4-R1` | `configs/A09/repetition_config.v1.json` `ee314a6b306946528574b0a9ebd186407331ecadfdae1cd99c6b7a71397106eb`（参数未改） |
| A10 | `A10-B5-R1` / `A10-CFG-B5-R1` / 模型 `2.0.0` | `configs/A10/classification.v2.json` `967ee3595835b39031297d402028c0524299933ea5364f91566200a197e9dc3b` |
| A11 | `A11-B5-R1` / `A11-CFG-B5-R1` | `configs/A11/phase.v2.json` `543ab4fa5128c40ef6edda22220c2d48dcf50046e6dd7e65477713d80c567fe1` |

- D 数据清单 digest 仍 `9c440148919b1c6be2828168ab994ecccc079820ea64e13e83017a0e2cf98e61`：
  20 名 / 100 场 / 300 组 / 3173 rep / 57 flag。
- MDF 契约 `contracts/v1/mdf_profiles.json` sha256
  `9299ade24c20f0b9581e20611191fe190412fd565b679a02de8c1c27342f7d71`，与
  A07 文档和 A10 `mdf_definition_sha256` 一致。
- A07 历史 `history_bin256` 3173 行对照的 table SHA 为
  `475199f88b20ed55954a2734634b15d571e8b67d90083b1b25ffd04ca4dd5958`；
  A07 固定向量文件 sha `d3d6c7f2…d327e`；A13 合成复核 sha `9a8e7c3d…ff8b`。
- A10 B5 当前根清单是 **`models/A10/manifest.v2.json`**（不是旧 `manifest.json`），
  sha `6b736bdd4672867507a80a45c8b3a615447577fed8f1e96c92aadb7f1aa93bd7`，
  `model_count=126`（旧 105 + 新 21）；`models/A10/FREEZE-B5-R1.json`
  sha `b7f3396f…d998`；`deployment_backup/2.0.0/manifest.json` sha
  `4f72d7b3…2323`，20 LOSO + 1 full，feature `2.0.0+welch-v04`；端侧输入约定
  `models/A10/end_side_input_contract.v1.json` sha `679a4be1…97b5`。

### 2.2 依赖与模型

- `pyproject.toml` 没有新增直接依赖：仍是 `jsonschema>=4.18`、`numpy>=2.0,<3`、
  `scikit-learn>=1.7,<1.8`、`joblib>=1.5,<1.6`；本机 numpy 2.3.5、scikit-learn
  1.7.2、joblib 1.5.2、jsonschema 4.25.0。A06/A07/A12/A13 新运行代码只用 numpy。
- **官方 `vqf` 包未安装**：`importlib.util.find_spec("vqf") is None`，
  `vqf_availability()` 为 `available=false, reason=vqf_backend_unavailable`。
  A06 的 `gravity_reference` 可用；四元数 VQF 姿态未验证，测试里的
  `IntegratingTestBackend` 是明确的测试替身，不是 VQF 实测结果。
- A10 B5 模型审计（`model_manifest_audit.json`，all_ok）：
  - 21 个新权重全部与卡片 weight SHA 一致；20 LOSO + 1 full；
    `A01 model_manifest` 21/21 validate；feature scope `whole_session`、
    mdf `welch_v04`、version `2.0.0+welch-v04`。
  - 旧 105 权重仍逐项匹配，旧/新权重 SHA 集合交集为 0（新 21 唯一）。
  - `FREEZE-B5-R1.json` 54 个 critical artifact SHA/大小全匹配；root 三个
    family manifest SHA 全匹配；配置 SHA 匹配。
- 当前交付 file manifest：A06 **43**、A07 **47**、A09 **61**、
  A10 batch5 **343**、A11 batch5 **64**、A12 **41**、A13 **37** 全部 OK；
  A00 上游 snapshot **714** 文件 OK。A10/A11 顶层的 `experiments/A10/file_manifest.sha256`
  与 `experiments/A11/file_manifest.sha256` 是 B4 历史清单，已被 B5 新文件更新，
  不能当当前清单；本轮以 `batch5/file_manifest.sha256` 为准。

## 3. 接口与“真实上游替换替身”实测

`real_upstream_chain_audit.json` 直接 import 并调用真实生产模块（无 fake handler）：

- **A13 → A09 → A10 → A11**：37 帧合成关键点 `curl_series([(45,165)])` →
  `extract_trajectory` 的 `t_ms` 与输入帧逐值相等 → `visual_candidates`
  产生 1 个 `tentative/countable=False` 候选，turn=600 ms，confidence=.95；
  A09 `RepetitionLedger(session="sess-a13-synth", set="a00-b5-chain")` 同时
  ingest main+visual 后 **1 个事件、1 event_unit**，`source_ids` 含
  `arm-ring/video-cam-1`，A01 record valid，重复输入 `changed=false`；
  A10 实际保存预测有 `curl`（SIM01 行 `SIM01|curl|35000|37500|0`）；
  A11 `turn_candidates(..., strategy="extended")` 得到 `axis_degenerate`、
  `preferred=None`，`resolve_phases(predicted_class="curl", vision=trajectory)`
  得 `turn_time_ms=600`、`method=a13_elbow_angle_minimum`、
  stages `[0,600)/[600,1200)`、`status=pending`、`four_stage_complete=false`、
  `vision_used=true`、两 phase A01 记录 valid。没有把合成帧说成真实视频。
- **A07 → A10 默认 provider**：`whole_session_features` 返回官方样例
  14 values 逐值相同（`scope=whole_session`, `mdf=welch_v04`）；调用
  `classify_rep` 时**不传** `a07_feature_provider`，实际诊断
  `a07_provider="smartmuscle.emg_features.whole_session_features"`，得
  `lateral_raise / imu_available=False / path=emg_flex_whole_session`、
  confidence=.5746001342、feature 2.0.0+welch-v04、model 2.0.0。
  不是旧 B4 的 provider 替身或历史 L/LR 回退。
- **A06 review → A10**：真实 A06 `review_class` 负增益示例的 `PoseReview` 经
  A10 消费后只生成 `a06_review_conflict`，主判/概率/confidence 不变，
  `review_applied=false`；A10 `minimal_example_output` 记录 `bench → bench`，
  pose_class=`shoulder_press`、override_enabled=false、applied=false。
  汇总 1239 可复判、BP 1184 对/55 错、20 折正增益 0、428 个冲突、0 覆盖、
  net_gain=0。没有把 A06 当作覆盖主判的已冻规则。
- **A09→A00 修复验证**：A09-B5 `to_a00_notice()` 现在携带 `affected_ids`、
  `set_revision`、`reason`、`revision_time_ms`。同 id 修订通知经 A00
  `build_pipeline().apply_revision()` 的 `to_a00_notice()` 依次 applied，
  仍只有单 active 叶。上批 `A18-B4-D01` 的旧缺陷已被 A09 修复；A18 旧断言未刷新。
- **A13 `a11_elbow` 提醒**：该便利 mapping 不含 `break_before`；A11 对合并后的
  Trajectory 才做 `break_metadata_present=true` 的切段门控，对便利 mapping 会
  标 `vision_break_metadata_absent`。实际链路必须传完整 `Trajectory`/带
  break 的 mapping，不能仅凭 `a11_elbow` 声称跨段门控通过。
- A06/A07/A12/A13 仍没有真实视频/关键点或独立硬件输入；A13 的 37 帧是
  `a13_helpers.curl_series` 的确定性合成数据。上述 API 已用真实模块回接，
  但真实数据性能/准确率结论不成立。
- A15 回执、A14/A16 等仍未接；A06/A07/A12/A13/A09/A10/A11 仍没有 A00
  runtime `ModuleBinding`，只到离线调用/证据层。A10 B5 `end_side` 未运行。

## 4. 三种 MDF 版本、时间轴隔离、行程统计（独立实算）

证据：`three_mdf_timeaxis_range_audit.json`（all_ok=true）；
调用 A07/A12/A13 生产代码，未改其文件。

### 4.1 三种 MDF

- contract profile catalog 实得 `('history_bin256','app_legacy','welch_v04')`；
  `interchangeable=false`。A00 对 `welch_v04_vectors.v1.json` 8 个固定输入
  逐 profile 调用 `welch_v04` / `history_bin256` / `app_legacy`，
  **24 组预期字段全部相等，0 个 mismatched key**。
- 80 Hz/768 点：welch_v04 `79.9865157581 Hz`；history_bin256 与 app_legacy
  同为 `80.078125 Hz`——同名“MDF”值不可互换。
- 255 点：welch/history 返回 `unavailable/window_too_short`，app_legacy 仍
  返回 `available / 78.125 Hz`；tiny_80hz_256 下 welch 拒判 `low_power`，
  另两者 available。这也证明独立定义/拒判规则不同。
- `history_bin256` 对原逐次表 3173 行：3173 匹配（5 位舍入容差
  `5.1e-6 Hz`），max MDF 差 `5.0e-6 Hz`、max RMS 差 `5.0e-6 µV`，
  mismatches=0，源表 sha 与记录一致；这是只读历史对照，不用于新模型。
  welch_v04 对历史表最大差 `1.4123354666 Hz`，仅作“定义不同”的说明。
- welch 三带比在全部 available 固定向量和约 1（最大误差 <1e-12）。
- 模型衔接：A10 B5 的新 `EMG_FLEX_WS` 2.0.0 为 `welch_v04` /
  `whole_session` / `2.0.0+welch-v04`；B4 的 `given_segment` 历史 LR
  是 `history_bin256`/`rep`、不可部署，旧/新不可混用（A10 B5 测试与
  `classify` 对接已实测）。本轮没有把三版 MDF 数值相互拟合/替换。

### 4.2 时间轴隔离

- `phase_features` 与 `whole_session_features` 的签名没有
  `progress`/`template` 参数（A00 inspect 校验）；A07 的 MDF/时标是
  原生 500 Hz 物理时间。用官方 A12 样例对 `process_emg → phase_features`
  重放，结果与官方 `result` 逐字段相等（86 envelope 点、2 Welch window）。
- A12 `project_features` 只在同一结果上加 `progress_pct`：
  投影后 `envelope.time_ms` 仍为 `10325…11175`（10 ms 间隔）、
  `value_uv` 逐点相等、`mdf_hz=79.9863879724` 不变；`progress_start/end`
  为 `0/50`，两个 Welch window 仅新增进度（0→28.444%、14.222→42.667%），
  `window_start_ms` 仍 `10300/10556`；没有重新傅里叶/重采样/拉伸。
- A13 输入帧 `t_ms` 的 37 个值（0…1200，33.333 ms）在 `extract_trajectory`
  后与输入逐值相等；没有用 08 进度轴替换采集时间。`fit_progress` 的运动学
  模板 digest、投影和 A07 特征物理窗口保持独立。
- 因而 07/13 按原生时间轴、12 的 progress 仅附加标量，符合任务书
  “07/13 仅读原生时间轴；08 在独立副本做可逆映射”的隔离要求。
  （A12 的 `OnsetLedger` 只管理消息顺序，不是 T1 在线运行。）

### 4.3 行程统计（A13）

直接从 `experiments/A13/reproduce_synthetic.py::_twelve_rep_results()` 重算
`summarize_rom` 并核对（合成 12 次）：`total=12, achieved=9, below_target=2,
unknown=1, judgeable=11, coverage=11/12, achieved_rate=9/11,
conservation_ok=true`。`+2 failed_attempt` 后 total/judgeable/rate/coverage
仍为 12/11/equal；复制同一结果后 `duplicates_merged=1`、total 仍 12；
全遮挡 12 条 `coverage=0, achieved_rate=null, reason=no_judgable_reps`；
空结果 `total=0, rate=null, coverage=null, reason=no_reps`。
A13 `synthetic_checks.json` 为 28/28 passed。未把合成结果当真实 ROM 精度。

## 5. 回归与命令

从 E 执行；`PYTHONDONTWRITEBYTECODE=1 python3 -B`，
pytest 均 `-p no:cacheprovider`。证据在
`experiments/A00/batch5_integration/`：

```bash
python3 -B -m pytest -p no:cacheprovider -q \
  --junitxml=experiments/A00/batch5_integration/test_results_all.xml
# 960 tests: 959 passed, 1 failed, 0 skipped, 30.75 s (exit 1)
# 唯一失败：A18 旧 to_a00_notice_has_affected_ids 断言

python3 -B -m pytest -p no:cacheprovider -q \
  --deselect tests/unit/A18/test_batch4_acceptance.py::test_batch4_known_a09_notice_defect_minimal \
  --junitxml=experiments/A00/batch5_integration/test_results_all_excluding_a18_stale.xml
# 959 passed, 1 deselected, 29.77 s, exit 0

# 角色：A06 73 / A07 73 / A09 90 / A10 71 / A11 68 / A12 86 / A13 63 = 524 passed
# 其它前序（A01/A02/A03/A04/A05/A08/A18/...，去该陈旧测试）= 435 passed
# 524 + 435 = 959 passed，另加 A18 陈旧失败 1 条 = 960 total
```

- A06 **73 passed**（1.04 s）、A07 **73**（1.08）、A09 **90**（0.41）、
  A10 **71**（0.85）、A11 **68**（1.09）、A12 **86**（0.36）、
  A13 **63**（0.47）；定向真实上游回接测试（A09/A10/A11/A12/A07/A06/A13）
  **55 passed**（0.50 s）。各角色 JUnit/log 为
  `test_results_a06/a07/a09/a10/a11/a12/a13.xml` 与 `pytest_a06|…log`。
- 前序 **435 passed, 1 deselected in 27.92 s**；全库去陈旧测试
  **959 passed, 1 deselected in 29.77 s**（exit 0）。全库含该测试是
  **959 passed, 1 failed**（exit1），不是“全绿”；不把 stale 跳过报成全库通过。
- 上轮 H01–H07 审计重跑 `historical_h01_h07_audit.py` 仍 `all_ok=true`
  （7/7）；前序 435 条测试也全过。前轮 625 的基线已扩展为当前 960 总测试。
- `three_mdf_timeaxis_range_audit.py`、`real_upstream_chain_audit.py`、
  `model_manifest_audit.py` 各 exit0；`integration_audit.py`
  `scope_checks_ok=true`、`full_suite_ok=false`、`all_ok=false` 是因为
  A18 陈旧断言，不是业务检查失败。
- file manifest 的当前计数（全 OK）：A06 43 / A07 47 / A09 61 /
  A10 batch5 343 / A11 batch5 64 / A12 41 / A13 37；
  `upstream_snapshot_b5.sha256` **714 files OK**。
  A10/A11 的旧顶层 manifest 为 B4 历史，不把它们当 B5 当前清单。
- 未安装/未联网/未启动服务；没有新增 `__pycache__`/`.pytest_cache`；
  本轮未改 A06/A07/A09/A10/A11/A12/A13 业务文件，只再加 A00 证据/文档。

## 6. 首个分歧、待返修人和未完成

- **首个实际回归失败 = 陈旧 A18 验收断言（owner A18，高优先级记录，非业务回归）**：
  `tests/unit/A18/test_batch4_acceptance.py:141` 断言
  `d["actual"]["to_a00_notice_has_affected_ids"] is False`；
  当前 A09-B5-R1 的 `to_a00_notice()` 已带 `affected_ids`（True），且 A00
  `build_pipeline.apply_revision` 按真实 A09 通知成功。A18 需刷新
  `reports/acceptance/A18_batch4_round1/{batch4_result,minimal_failure_examples}.json`
  与 `tests/integration/a18_acceptance/batch4.py` 的 defect 记录 /
  `test_batch4_known_a09_notice_defect_minimal`，关闭 `A18-B4-D01`。
  A00 没有改 A18 文件（越权禁止）。排除该 1 条后 959 全过。
- **A06 官方 VQF 依赖缺口（环境/未验证，不是 A09 类缺陷）**：`vqf` 未安装，
  `vqf_availability.available=false`；四元数姿态没有真 VQF 运行证据，
  只有 gravity_reference/几何/状态机和测试替身。需后续安装依赖后在
  独立数据上复测；A00 未联网/安装。
- **A13 `a11_elbow` 便利 mapping 不含 `break_before`（接口边界，owner A13/A11）**：
  A11 对合并 Trajectory 才看到 break；使用 a11_elbow 会明确
  `break_metadata_present=false` / `vision_break_metadata_absent`。本轮
  使用完整 Trajectory，未造成失败；消费方必须传完整轨迹或显式补 break 字段。
- **A10 B5 的结构/结果提醒（非失败）**：新 `models/A10/manifest.v2.json` 是
  126 模型（105 旧 + 21 新）当前根，旧 `manifest.json` 仍为 B4 历史；
  no-IMU 3125 段 LOSO accuracy **66.8160%**、Macro-F1 **0.662298**、
  same-fold A07 plan control **73.0539%**（旧历史 LR 73.3375%）只作
  “同折 A07-on-plan”对照；外层 A08 边界 OOF 未嵌套重训、未做端侧/A17。
  新权重全非旧权重；`end_side_input_contract` 存在但端侧未运行。
- **未运行/无真实数据**：真实视频/关键点（E/R/D 无）与真实摄像头；
  A06 VQF/真实设备；A12 真实设备阈值/独立时差标注/LCH 原论文；
  A13 真实机位/目标（A16）与视觉准确率；A11 完整四阶段独立标签精度；
  A07 T1 实时性能；A10/A17 端侧 JS/部署；A14/A15/A16 真实消费者；
  A00 runtime 注册 `ModuleBinding`。A06/A07/A12/A13 仍是合成/保存数据
  离线接口证据，不能报实机或临床性能。

## 7. 下一步

1. **A18 先更新 B4 验收数据/测试**（关闭 A18-B4-D01），再复跑 `--deselect`
   前后的完整回归；主控不要把当前“959 passed / 1 failed”报成全绿。
2. A06 后续安装官方 `vqf` 后再验四元数/偏航/动态姿态；当前只开放
   gravity_reference；A13 消费方传完整 `Trajectory`，勿丢 break_before。
3. A00 等待 A01 冻结 A06/A07/A12/A13/A09/A10/A11 真实接口/模型清单扩展，
   再做 runtime 注册；A17 依 `end_side_input_contract.v1.json` 导出但本轮
   不代表端侧验证；A14/A15/A16 接真实消费者。
4. 继续保留 A09 历史复核、A10 B5 重训、A05 auto、A13 合成及真实测试替身
   的证据等级区分；真实视频/设备未到位前不开放性能结论。
