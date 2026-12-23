# SmartMuscle 第一轮算法实现

状态：**第 7 批返修第一轮有限冻结 `A00-B7-RETRY1-FREEZE-1`**（依据最新
A18-B7-RETRY1-R1：14 编号 = 11 pass / 0 fail / 3 blocked；
`overall_pass=false`）。只冻结 11 个有独立证据的限定项（S1–S4、P2/P3、
A17-02/A17-04、A16-02、A11-P6、A09-P4）；**整体验收未通过，不把当前结果
作为已通过的 A19 联合基线，生产 takeover 仍关闭**。A17-01/A17-03/A00-04
blocked；旧 candidate 仍 `ready=false`/`dispatch=false`，旧快照保留未改。
contract `1.0.0`；A00 包 `0.2.0.dev0`。
**第 7 批第二阶段隔离装配 `A00-B7-06-OFFLINE-1`**：另增显式离线真实部分链
`build_offline_assembly`（A02→A08→A09→A10→A11 五个 real ModuleBinding）；单场
29 events、按块29、百场3165 events，0 prompt；A14/A16 等 blocked。**仍非完整
A00-04/整体通过，未最终冻结、未生产 dispatch/takeover、A19 未接。**
**第 7 批定向返修 `A00-B7-07-REPAIR-1`**：按并行验收修四类边界——跳时入口
拒绝/逐 step 校验、A03 来源与配置 guard、磁证据路由、A10/A11 可见时间 unknown/
来源；新测10、tests/pipeline 73 passed/1 历史 anchor、修后 verify 13/13 true。
**仍是离线部分链，无完整反馈/生产/A18/A19/冻结；旧 38 场浮点完全同一未承诺。**
见 [batch7_07_a00_boundary_repair.md](docs/integration/batch7_07_a00_boundary_repair.md)。
**batch7_08 并行补修 `A00-B7-08-REPAIR-1`**：来源按实测解析路径绑定 canonical 并
只用可信源加载；磁场按 A10 动作实际时间窗逐动作判定（局部零走六轴/其余 BP）；
跨通道共同起点+覆盖对齐否则拒绝。新测14、修后 copied verify 16/16 true；仍仅
离线部分链，旧 A16 anchor 保留，无完整反馈/生产/A18/A19/冻结。见
[batch7_08_a00_boundary_repair2.md](docs/integration/batch7_08_a00_boundary_repair2.md)。
**22:24 复核**：A18/Codex 文件未变；A17 自报的 `A17-B7-ROUND3-R1`
（单 fixed 7B 流 JS 单链，自报 18/18）尚无 A18 独立复验，**不纳入冻结集**。

工程根 E：`/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`

## 快速验证（从 E 执行）

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"

# 全库回归（A01–A18，无 A19）；禁用 Python 字节码和 pytest cache provider
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q

# 第 2 批集成审计（三种来源/LOSO/双边界/保存预测）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch3/integration_audit.py

# 第 3 批集成审计（未标定降级/原始EMG/80→100ms/因果前缀/模型清单）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch3_integration/integration_audit.py

# 第 4 批集成审计（H01–H07、一场 raw data 全链、模型清单；先跑三支子审计）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch4_integration/integration_audit.py

# 第 5 批集成审计（三 MDF/时间轴/行程统计/真实上游回接/A10 B5 清单）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch5_integration/integration_audit.py

# 第 6 批集成审计（A14/A15/A16+A09 回接、场景 A/B、写入顺序、01–18 清单）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch6_integration/integration_audit.py

# 第 7 批准备复核（固定回放输入→Python 期望节点；546 模型权重+卡 SHA 重算）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_prepare/verify_batch7_prepare.py

# 第 7 批最终集成审计（7A/7B/7C、Node parity、W 未改、无秤链；scope_checks_ok 看 JSON）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_integration/integration_audit.py

# 第 7 批 A18 复验后收尾审计（overall_pass=false；blocked_not_all_passed）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_closeout/closeout_audit.py

# 第 7 批返修第一轮 A00 候选装配准备（仅候选诊断，不是真实链）
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider \
  tests/pipeline/test_candidate_assembly.py tests/pipeline/test_bootstrap.py -q

# 第 7 批返修第一轮有限冻结清单（读 A18-B7-RETRY1-R1；不是整体通过）
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch7_retry1_freeze/build_freeze_manifest.py

# 第 7 批第二阶段隔离装配：显式离线真实部分链（单场/按块/百场；非生产）
PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B experiments/A00/batch7_06/run_offline_assembly.py

# 正式 runtime envelope + 空配置：读诊断，投递 T1，输出 no_handlers
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch2/minimal_example.py
```

当前本地环境：Python 3.13.9、pytest 8.4.2、jsonschema 4.25.0、numpy 2.3.5、
scikit-learn 1.7.2、joblib 1.5.2；运行依赖增加 `numpy>=2.0,<3`、
`scikit-learn>=1.7,<1.8`、`joblib>=1.5,<1.6`，要求 Python ≥ 3.11。
最近一次实际通过/失败/跳过数量、命令、日志与文件摘要见
[A00 交接报告](reports/handoff/A00_交接报告.md) 和
[第 6 批集成记录](docs/integration/batch6_integration.md)。

## 已交付内容

- `smartmuscle/acquisition/`：A02-B2-R1 的 SMB1 解码、三模式 loader、
  时钟拟合/映射、有状态接入、覆盖右界/路径水位投影与 A01 记录建造器。
- `datasets/`、`evaluation/`：A03-B2-R1 的 100 场清单、20 折 LOSO、
  标签/推理隔离、事件匹配/评分、按人 bootstrap 与 35 条历史保存预测复核。
- `tests/integration/a18_acceptance/` 等：A18-B2-R1 的独立验收 CLI/入口；
  本机重跑 66 checks = 22 pass / 44 not_run（无失败）。
- `smartmuscle/calibration/`：A04-B3-R1 静息/三次试做/极性、FLEX 门控/
  `FlexTracker`/校准状态（示例配置未冻结）。
- `smartmuscle/emg_quality/`、`models/A05/`：A05-B3-R1 原始波形重训的给定段
  质量模型 + T1 纯因果筛选；A05-B4-R1 用 A09 历史自动段独立重训
  `models/A05/auto_segment/1.0.0/`（60 折+3 全量），given AP 不复用。
- `smartmuscle/detection/`、`models/A08/`：A08-B3-R1 的离线/因果两组
  多路径检测模型（各 147 张卡）、A02 分箱/水位/因果状态机与 A04 FLEX 门控。
- `smartmuscle/repetitions/`：A09-B6-R1 候选归一/同源折叠/历史与部署拆分、
  待定/迟到重算、统一计次、替换通知；已接 A15 配对回执（同步组/交替按侧）与 A13 视觉回接。
- `smartmuscle/classification/`、`models/A10/`：A10-B5-R1 当前根
  `models/A10/manifest.v2.json` 共 126 模型（105 旧 + 21 新 `EMG_FLEX_WS`
  整次 `welch_v04` 2.0.0，20 LOSO+1 full）；A07 provider 默认启用，
  A06 review 只作证据不覆盖。旧 105 保留。
- `smartmuscle/phase/`：A11-B5-R1 历史单换向（3,106 段复核）、真实 A13
  轨迹回接与未验证的四阶段扩展候选；没有独立四阶段真值。
- `smartmuscle/orientation/`：A06-B5-R1 四元数几何、gravity_reference、
  `OrientationState`、`review_class`；官方 vqf 包未安装，VQF 姿态不可用。
- `smartmuscle/emg_features/`：A07-B5-R1 三种 MDF（`history_bin256` /
  `app_legacy` / `welch_v04`）、因果滤波/包络、阶段特征、趋势、A10 整次
  `whole_session_features`。
- `smartmuscle/alignment/`：A12-B5-R1 启动时差、同进度 `fit_progress`、
  `project_features`（只附加 progress，不改原时间/数值）与 `OnsetLedger`。
- `smartmuscle/vision/`：A13-B5-R1 关键点轨迹、独立视觉候选、`assess_rom`、
  `summarize_rom`（守恒/分母/failed_attempt 单列）与 `VisionLedger`。
- `smartmuscle/performance/`：A14-B6-R1 目标节奏、速度损失、外部重力矩
  三峰与只为观测的参考候选；无模型。
- `smartmuscle/coordination/`：A15-B6-R1 肩肘协同、双侧一对一配对、时差
  分解与 `CoordinationLedger`；回执交 A09 写。
- `smartmuscle/coaching/`：A16-B6-R2 as-of 参考快照、反馈仲裁/复核、
  `run_coaching_cycle`（先读参考→写提示→后更参考）与真实 A14/A13/A15 适配器。

- `smartmuscle/pipeline/`：显式注册、能力/任务路由诊断、依赖闭包顺序、
  T1/T4 派发隔离、去重与会话/来源定向 reset、A09 修订通知的只读账本、
  派生失效、`as_of` 快照冻结、只追加提示日志；入口统一使用 A01 的正式
  `validate_runtime_envelope`（contract 1.0.0）。
- `smartmuscle/core/`、`contracts/v1/`：A01 的 30 个 record_type、Schema、
  验证/序列化/时钟/水位谓词/模型兼容与正式 runtime envelope；A00 只读使用。
- `configs/runtime/`：A00 独占运行组合；默认 `bootstrap.json` 是空任务。
- `tests/pipeline/`：全部使用本目录替身（`evidence=substitute`）的合成测试。
- `docs/integration/freeze.md`：contract 1.0.0 冻结范围、A01 文件摘要、
  A00 适配差异与实测证据。
- `docs/integration/bootstrap.md`：第一批历史注册约定；已被 contract 1.0.0
  的正式字段取代，仅保留演变记录。
- `docs/architecture/runtime.md`、`docs/modules/A00.md`：状态归属、调用图、
  入口细节与边界。
- `experiments/A00/batch2/`：本轮契约审计、最小示例、pytest log/JUnit 与
  文件摘要；`batch1/` 是上一轮历史证据。
- `experiments/A00/batch3/`：第 2 批集成审计、A02 全量重跑、A18 重跑与
  本批各角色 pytest 证据。
- `experiments/A00/batch3_integration/`：第 3 批集成审计、A08 前缀重跑、
  A04 样例与各角色 pytest 证据。
- `experiments/A00/batch4_integration/`：第 4 批 H01–H07、单场 raw-data
  全链、模型清单审计及各角色 pytest 证据。
- `experiments/A00/batch5_integration/`：第 5 批三种 MDF、时间轴、ROM、
  真实上游回接与 A10 B5 模型/测试证据。
- `experiments/A00/batch6_integration/`：第 6 批场景/写入顺序、算法01–18
  入口/测试清单、A14/A15/A16+A09 回接与回归证据。
- `experiments/A00/batch7_prepare/`：第 7 批准备（固定回放输入、各节点 Python
  期望、546 源模型 SHA 清单、契约/依赖状态、验证脚本/日志）；**不是** A17 导出。
- `models/bundles/`、`deployment/`、`configs/A17/`：A17 三轮 **7A/7B/7C** 的实际
  端侧交付：8 个真实 bundle（A10 full + A08 causal deployment_full 7）+2 fixture；
  Node 推理/SMB1 影子流/7C PromptLedger 与 RuntimeModeController。**JS 只到
  A08 candidate / 7C 单点提示；无 JS A09/A11/A16 reference；生产 takeover 关闭。**
- `experiments/A00/batch7_integration/`：7C + 整体复核、Node parity 重跑结果、
  W 未改/noscale 审计与 `batch8_baseline_digest.v1.json`（第8批摘要基线）。
- `experiments/A00/batch7_closeout/`：A18-B7-ALL-R1 复验后的收尾审计
  （1316 tests/1 failed A11 pin），以及快照路径/SHA 引用复核。
- `experiments/A00/batch7_retry1_prepare/`：返修第一轮 A00 真实装配前期准备；
  `candidate_assembly_diagnostics.json`、`empty_bootstrap_diagnostics.json` 与
  保持未变的 baseline 检查。**候选 ready=false、未集成。**
- `experiments/A00/batch7_retry1_freeze/`：最新 A18 复验后的有限冻结清单
  `freeze_manifest.json`（11 个 pass 项冻结、3 blocked 不冻结；48 条 evidence
  SHA 重算，无缺失/失配）。旧快照未改。
- `experiments/A00/batch7_06/`：第二阶段隔离装配证据——真实离线
  A02→A08→A09→A10→A11 的 `run_summary.json`、单场/按块/百场结果、
  `chunk_comparison.json`（候选 ID 命名差异首差）、old A16 anchor 旁路对照。

## 公开入口（A01 已复核）

```python
from smartmuscle.core import validate_runtime_envelope
from smartmuscle.pipeline import build_pipeline

pipeline = build_pipeline()              # 空配置 + 空注册表，可诊断
report = pipeline.diagnostics()           # state="empty", ok=True

packet = {
    "envelope_version": "1.0.0",
    "message_id": "demo-0002",
    "kind": "test.detection_candidate",
    "time_scale": "T1",
    "session_id": "sess-demo",
    "set_id": "set-demo",
    "rep_id": None,
    "set_revision": 0,
    "event_time_ms": 1000.0,
    "available_at_ms": 1260.0,
    "source_ids": ["stream-emg-1", "stream-imu-1"],
    "dedupe_key": "test:stream-emg-1:clock-1:seq-100",
    "payload": {"candidate": {"start_ms": 1000.0, "end_ms": 1200.0}},
}
assert validate_runtime_envelope(packet, expected_time_scale="T1").valid
result = pipeline.process_stream(packet)
assert result.status == "no_handlers"  # 没有注册真实模块，不冒充算法结果
```

任务书入口为 `build_pipeline(config, modules)` 构造器加四个 `Pipeline` 方法：
`process_stream(packet)`、`analyze_session(session)`、`finalize_set(set_id)`、
`recompute_repetition(rep_id, revision)`。正式 envelope 用 `set_revision`（0 起）
而不是 A01 记录的 1 起 `revision`；`process_stream` 必须 T1，其余入口为 T4，
并强制 `available_at_ms >= event_time_ms`。参数、单位、状态所有者、重置、
错误行为和最小调用逐项见 [docs/modules/A00.md](docs/modules/A00.md)。

## 关键边界

- 默认不自动发现模块；注册项必须有版本、必需/可选能力、可读状态、输出、
  时间尺度、超时、reset 与 `state_owner`。
- 缺必需能力逐项列出、只阻塞相关任务；缺可选能力仅警告；空配置可诊断；
  依赖环在构造时拒绝。按测点/侧别/质量/时间有效性选主来源是后续工作。
- T1 只用 T1 模块，输出跨 T4 直接拒绝；组后/重算只调 T4 模块。
- 100 ms 分箱水位、覆盖右界、乱序补齐、T2/T3 入口尚未实现；当前只有
  时间字段区分，`latest_available_at_ms` 不是 watermark。
- 证据为**合成测试 + 真实保存数据离线复核**，不是真机独立实测、重训或
  端侧。A01 契约/A02/A03 离线复核通过不等于真实算法链验收通过。

## 文件导航

- [A00 交接报告](reports/handoff/A00_交接报告.md)
- [第 2 批集成记录（A02/A03/A18）](docs/integration/batch2_integration.md)
- [第 3 批集成记录（A04/A05/A08）](docs/integration/batch3_integration.md)
- [第 4 批集成记录（A09/A10/A11 + A05 回测）](docs/integration/batch4_integration.md)
- [第 5 批集成记录（A06/A07/A12/A13 回接）](docs/integration/batch5_integration.md)
- [第 6 批集成记录（A14/A15/A16 回接）](docs/integration/batch6_integration.md)
- [第 7 批准备（固定回放输入/期望节点/源模型清单/契约依赖）](docs/integration/batch7_preparation.md)
- [第 7 批集成记录（A17 7A/7B/7C + 整体验收复核）](docs/integration/batch7_integration.md)
- [第 7 批收尾（A18 复验：blocked_not_all_passed，不得标记通过）](docs/integration/batch7_closeout.md)
- [第 7 批返修第一轮 · A00 真实装配前期准备](docs/integration/batch7_retry1_a00_assembly_preparation.md)
- [第 7 批返修第一轮有限冻结（只冻结独立通过项，非整体通过）](docs/integration/batch7_retry1_freeze.md)
- [第 7 批第二阶段隔离装配 · A00 显式离线部分链](docs/integration/batch7_06_a00_offline_assembly.md)
- [契约冻结登记](docs/integration/freeze.md)
- [冻结契约：INTERFACES](contracts/v1/INTERFACES.md)
- [A01 对接历史：bootstrap](docs/integration/bootstrap.md)
- [架构与状态归属](docs/architecture/runtime.md)
- [A00 模块说明](docs/modules/A00.md)
- [运行配置说明](configs/runtime/README.md)
- [集成记录](docs/integration/integration_log.md)

本目录的 `00_任务管理/` 为分发/总控资料，只读；A01/A02… 的角色目录由各自
负责人写入，A00 不越界修改。
