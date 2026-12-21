# A00 第一批 · 第 3 批集成记录（A04 / A05 / A08）

| 项 | 值 |
|---|---|
| 集成标识 | `A00-B3-I1` |
| 日期 | 2026-12-20（Asia/Shanghai） |
| 状态 | **可运行范围已集成并实测：全部通过；无阻塞数值缺陷；存在非阻塞契约/验证待办** |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2`（本批未改冻结文件） |
| A04 | `A04-B3-R1`；配置 `A04-CFG-B3-R1`（示例默认未冻结） |
| A05 | `A05-B3-R1`；feature `a05_given_segment.v1.0.0` / `a05_causal_screen.v1.0.0`；模型 `1.0.0` |
| A08 | `A08-B3-R1`；离线/因果两 profile；模型/feature `1.0.0` |
| A00 | 包 `0.2.0.dev0`；本集成 ID `A00-B3-I1` |
| 证据等级 | 合成单测 + 保存数据重训/离线复核/因果前缀回放；**无真实设备、端侧、重训后泛化结论或独立实测** |

本报告是 A00 对第 3 批实际交付的集成复核（不改 A04/A05/A08 代码与产物）。
`docs/integration/integration_log.md` 与 `reports/handoff/A00_交接报告.md`
已追加本批；A00 证据在 `experiments/A00/batch3_integration/`。

## 1. 结论摘要

- 全部可执行回归 **414 passed / 0 failed / 0 errors / 0 skipped，exit 0**
  （A04 74、A05 25、A08 51，前序 264）。
- A00 自写 `integration_audit.py` **all_ok=true**，六个必查项全通过：
  `dependencies`、`uncalibrated_degradation`、`raw_emg_branch`、
  `packet_80ms_to_bins_100ms`、`causal_prefix_invariance`、`model_manifests`。
- **未标定降级**：A04 `flex_gate=False` → A08 仅保留无 FLEX 路径
  `('imu','emg_imu')`，primary=`emg_imu`；未把 FLEX 填 0。A04 `analyze_flex`
  返回 `unavailable/flex_polarity_conflict` 且 features 全 null；
  `bottom_release` 才允许拆，`top_hold` 交 A11，`pending_release` 不拆。
- **09 原始肌电分支**：A02 载入的真实 EMG `filtered=False`/500 Hz/µV；
  直接切 1222 点进 A05 given-segment 模型得 p=0.012124305782424044，与 A05
  保存的 LOSO OOF 概率逐值一致；合成 T1 命中仅限制 `emg.local.*` /
  `emg.cross_modal.*`，不改 `rep.count/status`、节奏、视频、编码器指标。
- **80 ms 到包 / 100 ms 分箱**：真实前 5 个 SMB1 包各 40/8/4 样本=80 ms；
  A08 状态机在首个包不出箱，第 2 包才闭合箱 0，第 5 包后得箱 0..3
  `[0,100), [100,200), [200,300), [300,400)`，首箱 `available_at_ms=160.0`，
  第 5 包后 `watermark_ms=400.0`。不把 80 ms 到包当 100 ms 覆盖。
- **因果前缀不变性**：A05 的 14 个 T1 快照在两条不同未来分支后逐字段不变；
  A08 在真实 LOSO-SIM01 留出场重放 480 箱，截止点前 480 条已发 T1 消息
  逐字段/哈希不变，篡改后缀概率差 0，`state` 与 `predict_offline` 概率差 0，
  离线（未来特征）模型被 `offline_model_not_streamable` 拒绝。
- **模型清单**：A05 manifest 60 LOSO 折模型 + 3 research_full，共 63 个
  model/card SHA 全通过；A08 两 profile 各 147（140 LOSO+7 full）=294 条，
  294 个 model SHA、卡片链接、294 个 future-offset/streaming 标志全通过；
  实际文件数与 `sha_validation` 一致；没有模型文件被 A00 修改或加载为预测。
- **新增运行依赖已补齐**：A00 `pyproject.toml` 增加
  `numpy>=2.0,<3`、`scikit-learn>=1.7,<1.8`、`joblib>=1.5,<1.6`，
  保留既有 `jsonschema>=4.18`；本机版本与模型清单一致。A04 无新增依赖。
  同时把 setuptools 包发现 `include` 从只含 `smartmuscle*` 扩为
  `smartmuscle*`、`datasets*`、`evaluation*`，使 A03 两个顶层包可被正常打包。

## 2. 上游版本、配置、输入与模型引用

| 角色 | 交付/配置 | 版本与摘要 |
|---|---|---|
| A04 | `smartmuscle/calibration/`；`configs/A04/calibration.json` | `A04-B3-R1`；配置 `A04-CFG-B3-R1`，文件 sha256 `ccd66de8ba07109d8e652aa2f7da677c7281f80bf2722ce725ce74a1c6eb7b17`；manifest 45 条全 OK |
| A05 | `smartmuscle/emg_quality/`；`configs/A05/{baseline,causal}.v1.json`；`models/A05/...` | `A05-B3-R1`；baseline sha `78135e6be2d158cef16c81adef57ea57ebf8efb011a305deaaa9ff8dad74f33e`，causal sha `de005dc1882b6ded3b1341abe3033959b9b237b08d623a50b94788d2de707481`（与 manifest 一致）；manifest 173 条全 OK |
| A08 | `smartmuscle/detection/`；`configs/A08/detector.v1.json`；`models/A08/` | `A08-B3-R1`；配置 canonical SHA `aad7883e9093d6ac01f01531a706f320f7006eb216c3bc38041deb2c2d843e71`（由 `config_summary()` 复算一致）；根/子模型 manifest 见下 |
| A01 | contract `1.0.0` / `A00-FREEZE-B1-R2` | `docs/integration/freeze.md` 与本轮 A01 文件未改 |
| A00 runtime config | `configs/runtime/bootstrap.json` | 未改，`runtime.v1`、`tasks=[]`；本批没有伪造未冻结 adapter 路线 |
| 模型/训练引用 | A05 given_segment；A08 offline_baseline / causal_streaming | 无 A00 自有模型。A04 无模型；本轮无重训（只查重训产物/证据及 fixed OOF） |

- **输入数据**（只读 D=`05_训练数据与评估/五动作成品数据与评估`，100 场/20 匿名
  受试者/300 组/3173 次/57 flag）与 A03 manifest digest
  `9c440148919b1c6be2828168ab994ecccc079820ea64e13e83017a0e2cf98e61`；
  A05/A08 的给定段/自动段标签来自 A03 `reference_events`，终点为
  `pause_start_ms`（不是 raw end_ms）。A05 本轮重训的 6 个历史输入与
  A03 保存审计的 sha 相同（其 `baseline_result.json`/manifest 记录）。
- A05 本地模型清单 schema 为 `a05.model_manifest.v1`；A08 为
  `a08.model_manifest.v1`/`a08.root_manifest.v1`，**不是** A01 contract 的
  `model_manifest` record；原因和待办见 §5.2。没有把 `welch_v04` 等 MDF
  profile 错填成非频谱模型，也没有把它们当作 A17 已导出 bundle。

## 3. 接口/依赖复核

### 3.1 A04（`smartmuscle.calibration`，28 个导出）

- 实际 import/调用：`calibrate(rest, trials, binding, ...)` 返回 contract
  `calibration` 包装，`cal.validate().valid=True`；
  `analyze_flex(samples, calibration, interval)` 返回 `FlexEvidence`；
  `update_calibration(state, chunk)` 与 `CalibrationState/FlexTracker` 状态
  API 可导入。A00 读取样例 02/05/07/08/09/10 用真实实现重放。
- 状态 owner：调用方持有的 `CalibrationState`/`FlexTracker`；重复 message
  幂等、场次/换位/重戴/断流/乱序/漂移 reset 由 A04 状态机承担；A00 runtime
  未注入。A08 只通过 `cal.flex_gate()` 读取 FLEX 门控。
- 样例/验收：A04 74 tests、10/10 接口样例（A00 重跑 `verify_interface_samples.py`
  exit 0）、最小例 exit 0、全库 414 passed。**未验证**：真实重戴、阈值泛化、
  EMG 归一化功率谱形状、真实 A09 联调；未把合成阈值当真实性能。
- A04 的 `CalibrationState` 事件/`update_calibration` 签名尚无 A01 冻结；
  A00 只读取并记录，不替其改契约。

### 3.2 A05（`smartmuscle.emg_quality`，41 个导出）

- 实际 import/调用：`screen_stream(chunk, state)`（T1 纯因果）、
  `assess_rep(raw, rep, model)`（given 段离线）、`fit_quality`、
  `load_quality_model`、`to_quality_flag_record` 等；`screen_stream` 的
  `StreamState` 由调用方持有，T1 无整段去均值/全局峰窗。
- 依赖：numpy/sklearn/joblib 现已在 `pyproject.toml` 显式声明；
  `models/A05/given_segment/1.0.0/manifest.json` 中 `dependencies` 为
  本机实际版本（Python 3.13.9、numpy 2.3.5、scikit-learn 1.7.2、joblib 1.5.2、
  scipy 1.16.3、jsonschema 4.25.0、pytest 8.4.2）。模型清单的
  `baseline_config`/`causal_config` SHA 与实际文件一致。
- 给定段/自动段隔离、A01 `quality_flag`/`evidence` 适配、T1 状态机/重复/
  混入/恢复等在 25 个 A05 测试中通过；A05 给定段实际训练结果是 A05 的
  证据（20 折 LOSO、57 正/3116 负全保留），A00 未重训也没有把给定段
  AP 当自动段/T1 性能。缺少 A09 自动段 ⇒ 相关分支未运行。
- **原始肌电分支**：`smartmuscle.acquisition` CSV 的 EMG `filtered=False`，
  直接被 `RawRecording(emg_uv=...)` 使用；A05 的 `emg_local` 特征不要求
  A07 高通后的副本。见 §4.2 的实际值与概率对拍。
- A01 `model_manifest` 不接纳该 100 点/step-10 特征 profile：A05 用本地
  `a05.model_manifest.v1` 并明确 `streaming_eligible=false`；需要 A01/A17
  决定正式映射/扩展，**没有伪造 `mdf_profile`**。自动段模型留给第四批。

### 3.3 A08（`smartmuscle.detection`，78 个导出）

- 实际 import/调用：`route_paths`、`DetectorState`、`push_samples`、
  `flush`、`load_detector_model`、`predict_offline`、`fit_detector` 等；
  A00 读取真实 A02 `DecodedBlock` 5 个和前 5 个 100 ms 箱输出；状态归
  `DetectorState` 调用方，支持 session/路径/断流/warmup 由接口文档明确。
- A08 从 A04 读 `Calibration.flex_gate`，从 A02 读 80 ms block/coverage，
  从 A03 读 fold/reference；A00 复核这些跨角色调用可用。
- 模型 `offline_baseline`（+2/+4 未来特征，**不是** T1）与
  `causal_streaming`（-8..0 未来无，50 箱 warmup）严格分离；A00 manifest
  审核确认 `streaming_eligible`/`future_feature_offsets_present` 与 profile
  对应（causal 147 全 true/false；offline 147 全 false/true）。
- 真实到达时间未交付：`available_at_ms` 来自 coverage-right 假设
  （`coverage_right_assumed...`），不能当实测延迟。`arrival_ms` 在合成/真实 block
  使用；A08 当前未接入真实在线链路。模型签名/返回对象待 A01 后续冻结。

## 4. 必查不变量（A00 实际调用结果）

所有数值、返回对象和断言来自
`experiments/A00/batch3_integration/integration_audit.json`；执行脚本
`experiments/A00/batch3_integration/integration_audit.py` 退出 0。

### 4.1 未标定降级（A04 → A08）

- 样例 `02_three_trials`：`cal.validate().valid=True`，
  `flex_gate={'use_flex': True,'reason': None}`，`route_paths.primary=
  'emg_imu_flex'`，可用含三路。
- 样例 `05_flex_uncalibrated`：`flex_gate={'use_flex': False,
  'reason':'flex_polarity_conflict'}`；A08 `route_paths.primary=
  'emg_imu'`，`allowed_modes=('imu','emg_imu')`，`emg_imu_flex` 被
  `flex_gate_closed:flex_polarity_conflict` 禁用；`route_paths(None)` 同样
  主路 `emg_imu`。没有用零填充 FLEX 通道。A04 `analyze_flex` 对同一未标定
  样例返回 `decision='unavailable'`, `reason='flex_polarity_conflict'`,
  `split_allowed=False`, features 全 null。
- `07`→`bottom_release`/`split_allowed=True`/A09；`08`→`top_hold`/False/A11；
  `09`→`pending_release`/False；`10`→`unavailable`/False（low SNR）。
  该分组防止未标定/低信噪比被当成可拆或可计数。

### 4.2 09 原始肌电分支（A02 → A05）

- 用 A02 真实 `load_session(SIM01:curl, mode='csv')`：EMG stream
  `filtered=False`、500 Hz、单位 `uV`；取 A05 的给定段
  `[35000,37444)` ms，1222 个 EMG 点；直接作为 `RawRecording.emg_uv`，
  未先做 09/07 的高通副本。
- 用 A05 `fold-00/dim-09` 模型 `assess_rep`：概率
  `0.012124305782424044`，与 A05 `loso_predictions.csv` 的 OOF 概率
  **逐值相等**（`probability_matches_saved_oof=true`），status=`clean`。
- A05 合成 T1 命中：`screen_stream` 返回 `suspected`（14 个静息窗后两块 10 Hz
  冲击），`restricted_metric_keys` 仅 `{'emg.local.*','emg.cross_modal.*'}`；
  `affects('rep.count'/'rep.status'/'pace.rhythm'/'video.rom'/'encoder.speed')`
  全部 False。只暂停关联肌电解释，不删次/不改 A09 计数。

### 4.3 80 ms 到包与 100 ms 分箱（A02 → A08）

- 取 D 中 `SIM01:curl` 的真实 SMB1 log 前 5 行，`decode_block` 每包
  40/8/4 样本（500/100/50 Hz ⇒ 均 80 ms）。把真实 `DecodedBlock` 依次以
  `arrival_ms=80,160,240,320,400` 送入
  `DetectorState(mode='emg_imu_flex', warmup_bins=0)`。
- 每包新增箱数 `[0,1,1,1,1]`；5 包后箱索引 0..3，边界
  `[0,100), [100,200), [200,300), [300,400)` ms；**首箱真正可用
  `available_at_ms=160.0`**（第二包到达时才闭合），第 5 包后
  `watermark_ms=400.0`。这说明没有把 80 ms 到包或末样本时刻当 100 ms
  覆盖右界；箱闭合/可用时间分开。A08 的 `box_ms=100.0` 与 A02 水印语义一致。

### 4.4 因果前缀不变性（A05/A08）

- A05：14 个 T1 风险快照 JSON 在分叉后的两种未来输入（artifact 与 clean/
  different future）之后逐字段完全相同（`unchanged_after_future_branches=true`）。
- A08：只读重跑 `experiments/A08/leakage_checks.py`，将它的输出目录重定向
  到 `experiments/A00/batch3_integration/a08_leakage_rerun/`。真实
  LOSO-SIM01 留出场 cutoff=480 箱（48 s）：`prefix_message_count=480`，
  前缀 SHA `98725a8d493c65cb3290b69fc0564f2022ca5ec739e5900310c1aaf6c6b78fb7`
  在完整/截断/篡改后缀三路一致，`prefix_messages_unchanged_after_suffix=true`，
  后缀确实不同（`suffix_is_not_the_same_after_cutoff=true`），
  前缀概率最大差 0，`state` vs `predict_offline` 公共箱最大差 0；
  离线 baseline 模型传入 `DetectorState` 被拒
  `offline_model_not_streamable`。这验证已发 T1 不因未来输入回填而改变。
- A05 T1 仍是未验证启发式（无窗级真值/无群体 AP/校准）；A08 的可用时间是
  CSV coverage-right 假设，不是实测到达；前缀不变性成立≠在线延迟达标。

### 4.5 A05/A08 模型清单（A00 独立哈希/结构核查）

| 清单 | 实测 |
|---|---|
| A05 `models/A05/given_segment/1.0.0/manifest.json` | model=1.0.0；feature=`a05_given_segment.v1.0.0`；`loso_fold` 60（20 折×2/6/9）、`research_full` 3；63 个 model+63 个 card SHA 全匹配；`status=ready`；`streaming_eligible=false`、`auto_segment_eligible_without_refit=false`；配置两 SHA 匹配；无失配 |
| A08 root + 两个子 manifest | `causal_streaming` 147（140 LOSO+7 deployment_full），`offline_baseline` 147（同）；7 modes 各 21 条；294 model SHA、card link/文件存在、model_id 连接全匹配；`sha_validation={total_cards:294,failed:0}`；causal `streaming_eligible=true` 且 future offsets=false；offline 相反；配置 canonical hash `aad788…` 匹配；无失配 |

访问 A08 时按 `models/A08/manifest.json` 只读；A05/A08 均没有把 offline
模型用于流式：A08 的 offline profile 带 future offsets；A05 given 段
`streaming_eligible=false` 并在 `assess_auto_rep` 拒给 `given` 模型。
没有加载任何模型到 A00 runtime，也没有模型训练/重训/导出。

## 5. 回归、首个分歧与待返修人

### 5.1 实际运行（从 E；`PYTHONDONTWRITEBYTECODE=1 python3 -B`、pytest `-p no:cacheprovider`）

| 命令 | 实际结果 | 证据（`experiments/A00/batch3_integration/`） |
|---|---|---|
| `python3 -B -m pytest -p no:cacheprovider -q --junitxml=.../test_results_all.xml` | **414 passed** in 17.03 s，0 failed/error/skipped，exit 0 | `pytest_all.log`, `test_results_all.xml` |
| `tests/unit/A04/` | **74 passed** in 0.51 s | `pytest_a04.log`, `test_results_a04.xml` |
| `tests/unit/A05/` | **25 passed** in 1.13 s | `pytest_a05.log`, `test_results_a05.xml` |
| `tests/unit/A08/` | **51 passed** in 1.16 s | `pytest_a08.log`, `test_results_a08.xml` |
| 前序 A01+A00+A02+A03+A18 等 | **264 passed** in 14.84 s | `pytest_prior.log`, `test_results_prior.xml` |
| A00 `integration_audit.py` | **all_ok=true**，六项全 true，exit 0 | `integration_audit.py`, `integration_audit.json` |
| A08 leakage 重跑 | exit 0；前缀 480 条与数值全部不变 | `a08_leakage_rerun.py`, `a08_leakage_rerun.log`, `a08_leakage_rerun/leakage_checks.json` |
| A04 `verify_interface_samples.py`、`minimal_example.py` | 10/10 样例通过/最小例 exit 0 | `a04_verify_samples.log`, `a04_minimal_example.log` |
| A04/A05 manifest 校验 | 45/173 条全 OK | `A04_manifest_check.log`, `A05_manifest_check.log` |
| A00 上游文件快照 | 871 条全 OK | `upstream_snapshot_b3.sha256`, `upstream_snapshot_b3_check.log` |

当前 A00 文件清单为 `experiments/A00/batch3_integration/file_manifest.sha256`
（90 行；不含清单自身及其校验日志 `manifest_check.log`）。更早的
`batch1`/`batch2`/`batch3` A00 manifest 是各自时点的历史快照，不再校验
本轮已更新的 docs/pyproject/交接文件；以最新清单为当前依据。

JUnit：全库 `tests=414, failures=0, errors=0, skipped=0`，timestamp
`2026-12-20T15:27:49+08:00`；A00 前序 `tests=264` 同为全通过。
本轮未安装/联网/启动服务；测试后无新增 `__pycache__`/`.pytest_cache`。
A08 没有交付覆盖全角色文件的 `file_manifest.sha256`；A00 已为 A04/A05/A08
实际交付树生成只读快照 `upstream_snapshot_b3.sha256`（871 文件），并与
A04/A05 自带 manifest、A05/A08 模型清单交叉核对；不是修改上游文件。

### 5.2 首个分歧 / 待办

- **实跑数值/测试分歧：无**（0 failed；A04/A05/A08 各自无失败记录）。
- **A01 文档待办（延续 batch2，未关闭）**：`OBJECT_DICTIONARY.md:199` 的
  `rate` 英文方向仍与 `INTERFACES.md §4.2` / core timing / A02 实现相反。
  A00 按公式继续；需 A01 下一版文字勘误。上批已有最小复现
  (`experiments/A00/batch3/integration_audit.json.rate_doc_conflict` 保留)。
- **A01/A17 接口待决（非失败）**：A05 的 `a05.model_manifest.v1` 与 A08
  的 `a08.model_manifest.v1` 并非 A01 contract `model_manifest`（其
  `mdf_profile` 只枚举三种频谱 profile，不适用活动检测特征）。A05/A08
  已用自描述本地清单并明确 streaming eligibility；需 A01 决定是否扩展/
  映射，A17 决定导出时如何引用；当前不能把本地清单当已认领的 contract
  `model_manifest`。同类未冻结的还有 A04/A05/A08 的具体函数参数/返回 schema。
- **真实/未运行项（不关本批可运行结论）**：
  A05 自动段覆盖率/误报（缺 A09），T1 群体 AP/校准/真实阈值未验证；
  A04 阈值、真实重戴/顶端停顿/快速半程、安装旋转/漂移实测未验证，
  EMG 归一化谱形未实现；A08 真实 `arrival_ms`/在线延迟、A09 真实计次、
  A10 非目标门控、端侧 JS 均未运行；A08 的 causality replay 用
  coverage-right 假设不是实测到达；无真人/设备。A08 `non_target` 仅预留。

## 6. 下一步

1. 主控可把本记录交 A18 做第 3 批独立复验；A00 不启动任何 Agent。
2. A01 修 `rate` 文字并决定本地模型清单/活动检测接口的下一版契约登记
   （不改变当前 contract1.0.0 已冻结字段）；A17 导出前按
   `models/A08/A17_model_spec.json` 与 A05 manifest 的 eligibility 检查。
3. A00 尚未把 A04/A05/A08 注册为 runtime `ModuleBinding`：需要 A01 冻结
   签名/返回、A00 提供 T1/T4 事件适配与 `state_owner` 绑定；不得把
   `assess_rep` 的整段模型放 T1。收到真实交付/冻结接口后另轮接入。
4. 仍需真实设备/到达时间、A09 自动段/计次、A06/A07/A10/A11/A13 等后续
   批次；所有当前结果（含 AP 0.923/0.939 等 A05 给定段数字、A08 因果
   指标）只属各自的保存数据/合成证据，不得外推真实临床/端侧性能。
