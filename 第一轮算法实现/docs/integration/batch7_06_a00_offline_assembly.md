# A00 · 第 7 批第二阶段隔离装配 · 显式离线单会话装配（A00-B7-06-OFFLINE-1）

| 项 | 值 |
|---|---|
| 记录 | **`A00-B7-06-OFFLINE-1`**（本轮 A00 隔离装配/回归记录；不是整体验收或冻结） |
| 日期 | 2026-12-22（Asia/Shanghai） |
| 依据 | `reports/parallel06/a00.md`；`reports/codex_review/batch7_06/第一阶段追加补修验收.md`；`00_任务管理/DeepSeek任务书/A00_主控与工程集成.md`；上次 A00 交接；Codex 第七批反例 P1/P4 |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2` |
| 结论 | **已跑通显式隔离的真实离线子链 A02→A08→A09→A10→A11**，所有绑定为真实 `ModuleBinding`（无替身）；**只到分相，A14/A16 等反馈/参考节点仍 blocked，不发提示**。单会话/100 场/按块已各跑；**未做正式整体验收、未冻结、未开放生产 dispatch/接管、未接 A19**。 |
| A19/边界 | `a19_included=false`；`production_dispatch=false`、`production_takeover=false`、`external_prompt_delivery=false`、`audio_output=false`、`app_write=false`；无原 App 写入。 |

## 1. 本轮做了什么

本轮先读 A00 原任务书、上次交接和 `reports/codex_review/batch7_06/第一阶段追加补修验收.md`：该复核允许 A00 在**隔离环境**装配单会话/同模式/时钟连续或验证正跳路径，整体验收、冻结、D2 全链、生产接管和 A19 仍未启动。原任务 P1 指旧 `pipeline` 只给已绑定 handler 传原消息副本、无真实业务装配入口；P4 指 GAP-01/GAP-02。A00 不修改其他角色、不重写旧快照。

新增 A00 自有入口（与旧 `candidate_assembly`、默认 bootstrap 分开）：

| 文件 | SHA-256 | 作用 |
|---|---|---|
| `smartmuscle/pipeline/offline_assembly.py` | `29fd28d026283e6c2b946a7b77f47c66895c63d38a35a9931e6118841b878a76` | 显式离线 `build_offline_assembly()`、5 个真实 `ModuleBinding`、输入 guard、单会话 runner |
| `configs/runtime/no_scale_offline.v1.json` | `d1351220d853b297f437b9132992516b2851b1e95254e96325ed35c78d61f55a` | 隔离配置：只单会话/单边/连续或显式正跳；无生产 dispatch/A19；blocked 清单 |
| `tests/pipeline/test_offline_assembly.py` | `830fd9734bbbde06a34733ac2fe73c9988a410012a6bdecbbfd97b9b2b61dc7d` | 6 tests：真实绑定链、guardrail、空 bootstrap、时钟、候选冲突、真实单场、重复幂等 |
| `smartmuscle/pipeline/__init__.py` | 见本轮 manifest | 导出该独立入口/类型；未改 `build_pipeline`/bootstrap/候选入口 |

调用：

```python
from smartmuscle.pipeline import build_offline_assembly
assembly = build_offline_assembly()          # 读 no_scale_offline.v1.json
diag = assembly.diagnostics()                # task_state=ready（仅此离线部分链）
result = assembly.run_session(dataset_entry, via="offline")
```

**旧 `candidate_assembly` 的 `ready=false`、`dispatch_enabled=false` 未改**；默认
`build_pipeline().diagnostics().state == "empty"` 未改。此入口不读默认 production
config，不提供生产 dispatch/takeover 方法。

## 2. 实际装配的真实 ModuleBinding 链

`build_offline_bindings()` 的 5 个绑定均为 `EvidenceKind.REAL`，由 `Registry`
按 requires/provides 拓扑校验为以下单一顺序（`build_diagnostics` 显示 5/5
usable）；**没有替身、没有固定中间量替代上游**。单场 SIM02 curl 的实际调用
轨迹保存在 `experiments/A00/batch7_06/single_session_result.json.call_trace`。

| 顺序 | stage/owner | 实际上游版本 | 实际调用 | 输入 → 输出 / 时钟 |
|---|---|---|---|---|
| 1 | `a00.offline.a02_input` / A02 | `A02-B2-R1` | `load_session(entry.session_source(), mode="csv")` + `validate_offline_clock` | session source → LoadedSession/streams；记录 manifest id 与 A02 loaded alias（`sess-0bde…` vs `SIM02:curl`），样本计数，连续时钟；不修改源数据 |
| 2 | `a00.offline.a08_detection` / A08 | `A08-B3-R1` | 单场/100：`predict_offline`，模型 `causal_streaming/1.0.0/deployment_full/emg_imu`（warmup50）；按块：`push_samples` 3600×100ms→`flush` | 只用 emg+imu 数组 → candidate 行；每条记录 event_time/available_at/score/mode/source_id；单场29、100场3165候选 |
| 3 | `a00.offline.a09_events` / A09 | **`A09-B7-R5`** | 新建 `RepetitionLedger(session_id=manifest id,set_id=offline-<sid>,branch="historical").ingest_candidates(main=…)` | 候选→events/counts；A09 独占计数；候选 side/session 只由 A00 的显式绑定附加；重复ID同内容去重，异内容/跨会话/混合模式/重叠在进 A09 前拒绝 |
| 4 | `a00.offline.a10_classification` / A10 | `A10-B5-R1` | `classify_for_a11(record, {"imu":imu}, availability, models)`，按 subject 用 `auto_segment/1.0.0` 的 LOSO `BP`/`SP` 模型 | A09 record + IMU → predicted_class/probability/path；SIM02 29/29 为 curl, path imu9_bp；分类结果不是准确率/独立验收 |
| 5 | `a00.offline.a11_phase` / A11 | **`A11-B7-R1`** | `turn_candidates(record,{imu,flex},strategy='historical')`→`resolve_phases(record,candidates,predicted_class,vision=None)` | record+class→phases/turn；SIM02 29/29 status pending、reason vision_unavailable、four_stage=false；没有伪造视觉 |

**并行版本变化提示**：运行本轮的 08:00–08:06 窗口，`A09` 实际是 `A09-B7-R5`
（Codex 复核为 R4 之后又并行升 R5），`A11` 实际是 `A11-B7-R1`（此前读到的
`A11-B5-R1` 已变化），`A16` 实际为 `A16-B7FIX-R5`。这些仅登记为本次调用版本；
如上游随后再变，需重测，不拿旧证据当新版本。`A09/A11` 变化没有改其公开入口。

### 2.1 缺失/降级（明确 blocked，不做虚假输出）

配置 `blocked_nodes` 和每个 `run_summary` 都列出：

- **A04 calibration blocked**：saved session 无权威 calibration/binding context；
  FLEX gate 不由未标定数据启用；A08 因此选 emg_imu 而非 emg_imu_flex。
- **A05 quality blocked**：最小路径无权威质量模型选择；不报质量结论。
- **A06 orientation blocked**：vqf 不可用（仅 gravity_reference），九轴路径不启用。
- **A13 vision blocked**：无真实视频/关键点或标定目标；因此 A11 `vision_unavailable`，
  A16 的 ROM/代偿证据不具备。
- **A14 performance blocked**：无权威目标节奏/负重/尺度/as-of reference；
  不报速度损失/重力矩。
- **A15 coordination blocked**：只有单侧；无配对第二侧/版本化校准/clock 上下文。
- **A16 feedback blocked**：无权威 conditions/goal/as-of reference/独立证据；
  **不调用决定并发出提示，不更新参考**；`prompt_snapshot=[]` 是有意的 0 条。
- **A17 edge blocked**：JS/App 不在本 Python 离线入口；生命周期/生产接管关闭。
- **A19 not included**（没有 scale 输入或模块）。

这说明：当前真实链是 A02→A08→A09→A10→A11 的**部分可运行子链**；不能用它
宣称“完整无秤链”“完整反馈”或“A00-04 已完成”。无 A14/A16 证据就不发任何提示。

## 3. 输入/顺序/边界 guard 和幂等

`validate_offline_clock`：仅允许每个通道连续等间隔（样本率换算 dt）或**明确传入**
`verified_positive_jumps_ms` 且允许正跳；任何负 delta（回拨/重叠）、未声明正跳、
不规则网格都在第一次业务调用前抛 `OfflineInputError`，不创建下游状态。
`validate_detector_candidates`：单一 detector mode，session 必须一致，candidate id
不可同号异内容、跨会话冲突、时间重叠；相同 candidate 重复只计 duplicate，不使
A09增加计数；通过的记录按时间排序后只附上配置的 `side`/`session_id` 追溯值。
`validate_offline_clock` 对实际 SIM02 CSV 三通道给出 `mode=continuous`，样本次
`emg 180000 / imu 36000 / flex 18000`。

A09 是唯一计数 owner；A00 不在 adapter 里手改事件计数。A00 `call_trace` 每步含
actual_calls、版本、输入/输出计数、事件/可用时间范围；prompt 日志为只读空快照。
测试还断言重复运行同一 session 的 event snapshot/classification/phase 逐字段
相同；原有 `tests/pipeline/test_revision_replay.py`（merge→两次 split 与 fresh
replay、同 ID 不增提示）、`test_dispatch.py`（重复、reset/session/stream/clock
回滚隔离）与 `test_reference_snapshot.py`（冻结引用不可见当前更新）继续运行通过。
A00 不自行创建 A15 回执或猜测 A15 排序；本路径无 A15。

## 4. 已执行三次离线回放（不是生产/实机）

证据目录 `experiments/A00/batch7_06/`：

| 运行 | 实测 | 输入/输出证据 |
|---|---|---|
| **单场** `SIM02 curl`, `via=offline` | 1 场，3600 bins，**29 candidates → 29 events/29 event_units**；29/29 A10 `curl`（`imu9_bp`）；A11 29/29 pending（`vision_unavailable`），four_stage 0；**prompt 0** | `single_session_result.json`（input digest `9c853364…3a55`，event snapshot `72107de8…ff5e`，phase `ef72fd38…`） |
| **按块** 同场 3600×100ms，`via=chunks` | A08 `push_samples`/flush 同得 **29 candidates→29 events**；与 offline 的数值/时间/得分/类别/phase 状态（按 ordinal 归一身份后）相同 | `chunks_session_result.json`；`chunk_comparison.json` |
| **百场** 全 manifest 100 sessions, offline | **100/100 跑完；3165 candidates→3165 events/event_units，prompt 0**；分类分布 `curl659/bench649/lateral_raise630/fly621/shoulder_press606`；phase `available2506/pending659`；无异常 | `hundred_sessions_summary.json`（`1a0c41d4…a8d8`）、`hundred_sessions_events_snapshot.json`、`hundred_sessions_prompts.json`、`run_summary.json` |

**首个分歧（必须记录，不掩盖）**：按块与 offline 的 `candidates.sha256` 不同，
第一处字段是 `events.snapshot[ordinal=1].id`：offline
`rep-a08-causal-emg_imu-0000`，按块
`rep-a08:emg_imu:sess-0bde220270e5f598:c1`。这是 A08 两套 API 的 candidate_id
命名空间不同，继而 A09 event id 与 A11 rep_id 不同；**按 ordinal 归一身份后
events/phase 逐字段相同、classification 全等、max 数值/时间/得分无差异**
（`chunk_comparison.json`: normalized events/phase true, classification true；
`first_semantic_divergence=null`）。A00 未静默改写候选/事件 id；需 A08/A09 约定
跨两 API 的稳定 candidate/event 身份命名（**待 A08/A09 confirm**）。这不是本次
重训/性能结论，也不能隐藏为“完全相同字节”。

**未覆盖路径**：A04/A05/A06/A13/A14/A15/A16/A17 全不在此链（blocked 见 §2.1）；
无 `A07` 滤波/特征、A12 对齐、A15 配对、A16 参考/反馈；无真实视频/设备/
在线到达、无音频/外发、无 A19。**未运行共享目录全库**（按 parallel06 边界），
无全链/D2/A18/A19/冻结。固定 offline 输入只承载合成检测/真实保存 CSV 的离线
结果，不是独立实测准确率；不要用它替换历史验收或报模型性能。

## 5. 测试、旧 anchor 与实测数

从 E，`PYTHONDONTWRITEBYTECODE=1 /opt/anaconda3/bin/python3 -B -m pytest -p no:cacheprovider`：

| 命令/范围 | 结果 |
|---|---|
| `tests/pipeline/test_offline_assembly.py`（6 new） | **6 passed**，3.03 s；`test_results_offline_assembly.xml`、`pytest_offline_assembly.log` |
| `tests/pipeline` 全组（含新测） | **69 passed / 1 failed = 70**，3.50 s；失败为旧 A16 anchor（见下），不是 offline assembly |
| `tests/pipeline --ignore=tests/pipeline/test_batch7_prepare.py` | **66 passed**，3.20 s（`test_results_pipeline_excluding_stale.*`） |
| 重跑 `build_offline_assembly` / `run_offline_assembly.py` | `run_summary.json`；重复同 session snapshot 相同；baseline 仍 `1f96240e…168e`；旧快照/旧证据未改 |

**旧 A16 anchor 旁路对照（不改值消失败）**：`tests/pipeline/test_batch7_prepare.py::
test_python_expected_nodes_reproduce_on_this_machine` 仍保留旧期望
`A16-B6-R2` 的 `8c98f55b…`；当前 A16 修复轮 evidence 是
`A16-B7FIX-R5`、`00f5df8b…`。只有
`a16_prompt_reference_write_order.source_round2_evidence_sha256` 与
`round2_versions` 两字段不同，其余 anchor 全等；见
`experiments/A00/batch7_06/old_anchor_bypass_comparison.json`（`other_fields_equal=true`）。
**不把旧期望改值来消除失败**；该 anchor 由 A16 版本变化引起，仍需 A00/A16
统一确认后另轮重建新旧对照，不属本轮离线入口的错误。

## 6. 本轮交付入口给 A18

A18 可只读验收入口：`smartmuscle.pipeline.build_offline_assembly()` +
`configs/runtime/no_scale_offline.v1.json`；证据/复跑：
`experiments/A00/batch7_06/run_offline_assembly.py`、
`run_summary.json`、`single_session_result.json`、`chunks_session_result.json`、
`hundred_sessions_summary.json`、`chunk_comparison.json`、
`old_anchor_bypass_comparison.json`。
**验收边界**：只此 A02→A08→A09→A10→A11 部分真实链（单边/单会话/连续或显式
正跳、无生产 dispatch），不能当完整的 A00-04/整体通过；**不开放生产接管、外发
提示、音频或 App 写入，不最终冻结，不作为 A19 联合基线**。

## 7. 依赖/待办（本轮停在此）

1. **A08/A09 identity**：fix 或文档化 `predict_offline` vs `push_samples` 的
   candidate_id 命名差异（导致 event ids 不同）；本报告记录未静默改 ID。
2. **A16 old anchor**：当前 `A16-B7FIX-R5` 使 old `python_expected_outputs`
   anchor 过期；保留旧期望，需 A00/A16 在确认后版本化重建。
3. **A04/A05/A06/A13/A14/A15/A16/A17**：仍需真实校准/质量/方向/视频/目标/
   reference/context 才可接入；GAP-02 的调用方版本化上下文包装、A15 排序/
   supersedes 关系仍未解决；不得把缺前置伪造入链。
4. **未做**：正式整体验收、D2 全链、共享目录全库、A18 独立复验、最终冻结、A19。
5. 版本变化需重测：本轮见 A09-B7-R5 / A11-B7-R1 / A16-B7FIX-R5；后续如有
   变更，A00 以 `stage_versions` 和上游交接为准重跑，不引用过期结果。

**修改范围**：仅 `smartmuscle/pipeline/`、`configs/runtime/`、`tests/pipeline/`、
`docs/integration/`、`docs/modules/A00.md`、`README.md`、`experiments/A00/`、
`reports/handoff/A00_交接报告.md`；不写其他角色/原 App/review/契约/旧快照。
未联网/安装/服务/提交 Git；未调用其他角色/Agent、下一轮、A19。
