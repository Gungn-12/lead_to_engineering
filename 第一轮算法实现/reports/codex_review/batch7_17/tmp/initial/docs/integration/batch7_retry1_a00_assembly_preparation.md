# A00 · 第 7 批返修第一轮 · 真实装配前期准备（A00-B7-RETRY1-PREP-1）

| 项 | 值 |
|---|---|
| 准备记录 | `A00-B7-RETRY1-PREP-1`（**前期准备，不是正式集成/最终冻结**） |
| 日期 | 2026-12-21（Asia/Shanghai） |
| 依据 | `reports/codex_review/batch7_01/返修指令.md` 的 **A00 · 真实装配**；`第七批独立核验.md` 的 **P1/P4**；原 `A00_主控与工程集成.md`；上次 A00 交接；最新 A11/A16/A17 返修交接（只登记，不宣布统一确认） |
| 当前状态 | **候选装配入口、配置、测试骨架已准备；未注册真实 ModuleBinding，未跑真实链/全链路，未最终冻结，未改既有无秤快照，生产 takeover 仍关闭，A19 未接。** |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2`；未改 A01 契约、其他角色业务、原 App、评审目录或旧证据 |
| 空配置 | `build_pipeline()` 仍读原 `configs/runtime/bootstrap.json`，`diagnostics().state == "empty"` 保留 |

## 1. 读到的 P1/P4（只读，不重新裁决）

- **P1 阻塞，A00/A17**：`pipeline.py` 只逐个调度传入的绑定，默认空注册，
  handler 收到原消息副本；`smartmuscle/pipeline/` 和运行配置中没有上游输出
  传到下一阶段输入的**业务装配入口**。51 个可调用符号/单点测试不等于真实
  单场、百场或分块联调。本报告不把这次准备当作 P1 关闭。
- **P4 高，A09/A15**：A09 T4 改配缺原子撤回/替换或有验证的确定性重建；A09
  leaf 不带校准/测点/参考/校时上下文。GAP-01/GAP-02 仍不被本轮关闭。
- P1/P4 的返修对象：**A09、A11、A16、A17 的结果待统一确认**；本轮不能先接线
  或借用未确认结果。观察到 A11 返修测试（`A11-B5-R1`）、A16
  `A16-B7FIX-R1`/`A16-CFG-B7FIX-R1`、A17 `A17-B7C-REPAIR1` 的最新交接，但
  **只作待确认上游**，没有拿其证明集成完成。A09 仍是 `A09-B6-R1` 的旧交接，
  P4 没有本轮的关闭证据。

## 2. 本轮新增的 A00 自有候选入口/配置/测试骨架

| 文件 | SHA-256 | 作用 |
|---|---|---|
| `smartmuscle/pipeline/candidate_assembly.py` | `d6682836eb99a33dec5673ab1dd7d449144a7493bab213c83eb45bc2f25b19e5` | 候选声明 schema 读取/校验、只读 diagnostic entry、`CandidateAssembly*` dataclass；**没有 dispatch API** |
| `configs/runtime/no_scale_candidate.v1.json` | `c3066775503a6b233822dfdae86b6db6748fdcbb9c0d381e5acb9b1f0334782b` | 16 节点、25 个数据交接、8 条缺失降级路径；候选版本/依赖/边界 |
| `tests/pipeline/test_candidate_assembly.py` | `51daab4e819d69cf4fe22c757fa7be3b1452ac4f6e783b99a413ee9cd5a9308f` | 12 个新测试：guardrail、绑定解析、handoff、降级、空配置与缺省不升级 |
| `smartmuscle/pipeline/__init__.py` | 见准备清单 | 导出 `build_candidate_assembly` 等候选 API；原 `build_pipeline` 不变 |

可调用入口（从 E）：

```python
from smartmuscle.pipeline import build_candidate_assembly, build_pipeline

d = build_candidate_assembly().diagnostics()
assert d["candidate_only"] is True
assert d["status"] == "prepared_not_integrated"
assert d["ready"] is False and d["dispatch_enabled"] is False
assert build_pipeline().diagnostics().state == "empty"
```

`CandidateAssembly.ready=False`、`dispatch_enabled=False`；对象**没有**
`process_stream`/`analyze_session`，不是 `Pipeline` 子类。它只读声明和诊断，
不会调用任何上游业务函数。配置的 guardrail 验证：`candidate_only` 不能改
False、`final_freeze`/`production_takeover`/`a19_included` 不能改 True、
`status` 不能改成 `integrated`；未知 handoff 节点/非候选状态会被拒绝。

## 3. 真实绑定/数据交接地图（全部候选、尚未 attach）

完整机读：`configs/runtime/no_scale_candidate.v1.json`；
诊断快照：`experiments/A00/batch7_retry1_prepare/candidate_assembly_diagnostics.json`。
40 个 `smartmuscle.*` 入口经测试可解析为可调用对象；2 个 JS `path#symbol`
入口只作待确认声明（非 Python candidate 绑定）。**它们不是已注册
`ModuleBinding`，没有生成 `Registry.usable_bindings`。**

| 节点（owner） | 真实入口（只读引用） | 输出/交接与关键缺失、降级 |
|---|---|---|
| `A02.input` | `acquisition.load_session`、`decode_block` | native streams/coverage/gaps/clock；缺 A00 envelope adapter；无连续网格不猜覆盖 |
| `A04.calibration` | `calibrate`、`rest_from_streams`、`analyze_flex` | calibration/flex gate/evidence → A08/A15；无有效标定→FLEX gate 关闭 |
| `A05.quality` | `screen_stream`、`assess_rep` | quality → A07/A16；质量不可用只暂停肌电解释，不阻断计数 |
| `A06.orientation` | `update_imu`、`describe_orientation`、`review_class` | orientation；vqf 缺失只留 gravity_reference；真实安装参考未到 |
| `A07.emg_features` | `process_emg`、`phase_features`、`whole_session_features` | phase/whole 特征 → A10/A12/A14；无 phase 不拿整次冒充阶段；真阶段 EMG 未到 |
| `A08.detection` | `push_samples`、`flush` | detector candidates → A09；A00 流式 adapter、S3/S4 返修确认未统一 |
| `A13.vision` | `extract_trajectory`、`visual_candidates`、`assess_rom` | trajectory/visual/rom → A09/A16；无视频→unavailable，不造假候选 |
| `A09.repetitions` | `ingest_candidates`、`resolve_pending`、`active_reps` | events/revision notices → A10/A11/A14/A16/A00；**P4/GAP-01 receipt 撤回替换 + GAP-02 上下文待统一确认** |
| `A10.classification` | `classify_rep`、`classify_for_a11` | predicted_class/probability → A11；A00 event/signal adapter 未装；无模型→unavailable |
| `A11.phase` | `turn_candidates`、`resolve_phases` | phases → A07/A14/A16；**P6/最新 A11 返修待统一确认**；轴退化/无视觉不强制四阶段 |
| `A12.alignment` | `estimate_onsets`、`fit_progress`、`project_features` | onsets/progress → A07/A14 的副本投影；缺相位/窗不足 unavailable，不改原时间/MDF |
| `A14.performance` | `assess_tempo`、`estimate_velocity_loss`、`review_moment` | reference→tempo/velocity/moment→A16；无参考不补；仅角度不报 m/s；未标定不报 N·m |
| `A15.coordination` | `shoulder_arm_metrics`、`pair_bilateral`、`decompose_delays` | receipt→A09；需每侧校准/测点/参考/clock 包装；缺上下文/单侧不猜；alternating 不折 |
| `A16.coaching` | `get_reference`、`decide_feedback`、`update_reference`、`review_response` | reference→A14 只读；feedback→append-only prompt；**P2/P3 + 最新 A16 返修待统一确认**；缺证据/pending/髋遮挡拒判 |
| `A17.edge_shadow` | `shadow_session.mjs#runShadowReplay`、`runtime_mode.mjs#RuntimeModeController` | shadow candidate only；**S1–S4、A17-01/A17-03 待确认；production takeover 仍禁用，qualifiedPaths=[]** |
| `A00.revision_replay` | `Pipeline.apply_revision`、`recompute_repetition` | 输入 A09 revision notice，输出失效/重放计划；**真实派生 key/阶段 owner 与 A09 新 revision 约定未装**；不能改历史提示 |

序列主干（候选，不是本次执行）：A02→A04/A05/A06/A08→A09→A10→A11→A07/A14→
A16→A00 revision/replay；A13 只作为独立视觉候选→A09/A16，A15 回执→A09。
每项 `handoffs[]` 都记录了 from/to/payload，共 25 条（含 A16 reference 回 A14、
A09 notice 回 A00、A15 receipt 回 A09）。

### 3.1 缺失与降级路径（配置 8 条，不是已执行）

| 缺什么 | 受影响 | 安全降级/禁止路径 |
|---|---|---|
| camera/keypoints | A13→A09/A11/A16 | A13 unavailable；不造视觉候选/ROM；A11 仅真实可用策略，必要时 axis_degenerate；不报幅度/代偿提示 |
| calibration | A04/A08/A15 | FLEX gate 关闭、FLEX 路线不可用；不用未标定形变；不猜对侧 |
| FLEX | A04/A08/A09/A15 | 选可用非 FLEX 模型/route；缺失留空，不零填充；不把三路模型当无 FLEX 可用 |
| IMU | A06/A08/A11/A10 | 仅明确支持的备用路径；无模型/轴证据→unavailable/pending，不猜类别/四阶段 |
| vqf | A06 | 仅 gravity_reference；不报 VQF 四元数/动态姿态 |
| A05 端侧模型 | A17/A13/A16 | 端侧路径 unavailable；Python 离线质量不当部署模型，不导出 |
| as-of reference | A14/A16 | unavailable/pending，不补参考；只留观测，不触发 update_reference 或改善结论 |
| independent acceptance | A09/A11/A16/A17/A00 | 只登记候选；不最终冻结、不接生产接管、不跑完整链；等统一确认 |

## 4. 依赖清单与停止点（后续正式集成前必须确认）

1. **A09 P4/GAP-01/GAP-02**：给出 receipt 改配/撤回的原子 supersede（或等价
   全历史重建）及版本/关系字段；A15 配套：`pairing_version`、成员 revision、
   `requires_replay`、`left/right`、旧/新组关系；A00 配套：A09 leaf 之外的
   `body_site/calibration_id/calibration_version/reference_id/clock_group_id` 包装。
2. **A11 P6/返修确认**：实际 A09 事件、A10 类别、A13 视觉的兼容断言通过后再
   给 A00 结果；A00 不按未确认测试 pin 推断业务。
3. **A16 P2/P3/返修确认**：同条件/身份/时间/重复/版本、角度单位校验与有效
   正例结果确认；之后才可把其 evidence builder 接进 candidate。
4. **A17 S1–S4 与 7B/7C 范围确认**：S1–S4 复测结果、A17-01/A17-03；生产
   takeover 必须继续 `qualified_paths=[]`；A17 第二轮 JS A09/A11/A16 未交付。
5. **A00 自身**：为各节点编写真实 `ModuleBinding` handler（当前只声明）、
   修正/回放 derived key 的 owner/依赖、只追加 prompt log 的真实接线、真实
   数据适配器、运行配置与同源快照；需另一次明确指令才可正式集成/跑
   「按块、单场、百场」。
6. **其它下游前提**：A04/A05 真数据与阈值；A06 vqf；A13 真视频/目标；A16 真
   MDC；A10/A17 真机；A01 若需新增交接契约由 A01 协调；A19 不接。

**本轮停止点**：未改 `configs/runtime/bootstrap.json`，未在运行配置里注册
真实模块，未构造可 dispatch 的真实无秤 pipeline；未跑真实/模拟全链，未作
同源事件/提示快照，未最终冻结，未动 A19/秤，未改原 App/评审目录/其他角色。
无 `reports/codex_review` 写入；无 Git 操作。

## 5. 实测与环境

- 新候选/空配置测试（从 E）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider \
  tests/pipeline/test_candidate_assembly.py tests/pipeline/test_bootstrap.py -q \
  --junitxml=experiments/A00/batch7_retry1_prepare/test_results_candidate_prep.xml
# 24 passed in 1.12 s（12 新 +12 原有 bootstrap）
```

- `experiments/A00/batch7_retry1_prepare/build_preparation_evidence.py`
  已产生 `preparation_evidence.json`、`candidate_assembly_diagnostics.json`、
  `empty_bootstrap_diagnostics.json`：`ready=false`, `dispatch_enabled=false`,
  node=16, handoff=25, degradation=8, empty state=`empty`, baseline unchanged。
- **A00 pipeline 全组实跑**：`tests/pipeline` 64 tests = **63 passed /1 failed**,
  1.46 s。失败是既有 `tests/pipeline/test_batch7_prepare.py::
  test_python_expected_nodes_reproduce_on_this_machine` 的 anchor：
  `downstream_anchors.a16_prompt_reference_write_order.source_round2_evidence_sha256`
  期望 `8c98f55b…6fca`，A16 返修后 `experiments/A16/round2/round2_integration_evidence.json`
  当前为 `3a70a297…95b3`，且版本从 `A16-B6-R2` 变 `A16-B7FIX-R1`。
  **A16 返修使旧 anchor 过期，不是本轮 candidate 引入；本轮不改旧 baseline/gold，
  不把它算通过；待 A16/A18 统一确认后由 A00 另轮登记。** 新候选12 tests与
  bootstrap12 tests均通过。
- baseline 快照 `experiments/A00/batch7_integration/batch8_baseline_digest.v1.json`
  SHA-256 仍为 `1f96240e93dfbfd3643e86613a13ad9b8c0ea198a5036b4f23c59f7dff76168e`，
  未改；`preparation_evidence.json.baseline_digest.unchanged=true`。旧快照、
  旧 manifest 保留；上一时点的 closeout 文件清单是历史（本轮 README/日志/
  交接追加后不再应被当成当前全量清单）；本轮新 manifest 在
  `experiments/A00/batch7_retry1_prepare/file_manifest.sha256`。
- 未跑全库/真实链；未使用网络、安装或服务；未修改其他角色/原 App；未提交 Git。
- 本次仍只按 A00 授权路径写入：`smartmuscle/pipeline/`、`smartmuscle/pipeline/__init__.py`、
  `configs/runtime/`、`tests/pipeline/`、`docs/integration/`、`docs/modules/A00.md`、
  `README.md`、`experiments/A00/`、`reports/handoff/A00_交接报告.md`。

## 6. 下一步（等指令）

先收集 A09/A11/A16/A17 的统一确认（含 P4 的字段约定与修订 API、A16 锚点
处理口径、A17 范围/接管禁令）。获得明确指令后再：将候选表逐节点变成真正
`ModuleBinding` 和运行配置 → 处理修订/重放 → 按块、单场、百场各跑一次并
保存同源事件/提示快照 → 申请 A18 独立复验。**在复验前仅登记候选版本，保持
空配置诊断，不开生产接管。**
