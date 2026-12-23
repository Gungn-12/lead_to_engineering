# A17 7A · deployment / 独立 JS 推理层

交付版本 `A17-B7A-R1`，contract `1.0.0`。**只做 7A：模型导出 + Node 本地推理 + 特征/概率/类别对照。**
7B 流与事件、7C 提示与接管不在本轮；原 App（W）未改；无 A19 / 无秤。

## 目录

```text
deployment/
  export_model.py            Python 导出器（export_model / build_all / write_all / check_all，CLI --write|--check）
  make_fixture_bundles.py    两个明确标注 synthetic fixture 的微型树 bundle
  src/
    index.mjs                公共 JavaScript 入口（loadModel / ... / 7B reserved stubs）
    model.mjs                loadModel / BundleModel / loadModelFromIndex / compatibilityIssues
    forest.mjs               validateForest / predictForestProba / argmaxFirst / float32 阈值规则
    welch_v04.mjs            Node welch_v04（256/128 周期 Hann、平均 PSD、插值、MEP 积分、MDF）
    whole_session.mjs        A10 14 维整次特征（RMS + welch MDF + FLEX 分位/四段）
    detection_features.mjs   A08 每箱基础特征 + causal trailing-5 特征拼接
    thresholds.mjs           A08 固定数组 enter/exit/confirm 滞回（7A 类别对照用）
    inference.mjs            classifyWholeSession / scoreCausalBins
    compare.mjs              浮点/离散对照与 first-divergence 辅助
    errors.mjs               稳定 code 的错误类型
  cli/
    run_parity_7a.mjs        A00 固定向量 Python↔Node 86 checks，写 experiments/A17/7a/node_parity_7a_result.json
    real_threshold_parity_7a.mjs  真实模型的阈值相等/相邻 float32 对照，9 checks
    demo_first_divergence_7a.mjs  保存最小失败输入 + first divergence 的演示
  tests/*.test.mjs           node --test 用例（31 个）
  package.json               private ESM 元数据，无 npm 依赖
```

## 最小调用（从 E 运行）

```bash
# 1) 载入 bundle 并做纯森林推理（需要 14 维 A10 特征）
node --input-type=module -e '
import { loadModel } from "./deployment/src/index.mjs";
const m = loadModel("models/bundles/a10_emg_flex_ws_full", {
  expect: { mdf_profile: "welch_v04", feature_version: "2.0.0+welch-v04", dimension: 14 },
});
const p = m.predict(new Array(14).fill(0)).probabilities;
console.log(m.modelId, m.classes.length, p.length, m.featureNames[0]);
'
# -> a10_emg_flex_ws_full 5 5 emg_rms_uV

# 2) 固定向量 Python↔Node 对照
node deployment/cli/run_parity_7a.mjs
# -> total_checks 86, passed 86, failed 0, first_divergence null

# 3) 测试
node --test deployment/tests/*.test.mjs
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A17/ -q
```

A10 整次最简路径：

```js
import fs from "node:fs";
import { loadModel, classifyWholeSession } from "./deployment/src/index.mjs";

const model = loadModel("models/bundles/a10_emg_flex_ws_full");
const sample = JSON.parse(fs.readFileSync("experiments/A07/samples/a10_whole_session_feature_sample.v1.json", "utf8"));
const res = classifyWholeSession(
  model,
  { emg: sample.input.signals.emg, flex: sample.input.signals.flex },
  { start_ms: 1000, end_ms: 2000, rep_id: "a07-demo-rep-1" },
);
// res.status === "available"; res.predictedClass === "lateral_raise"
// res.probabilities ≈ [0.3241854, 0, 0.0218864, 0.5746001, 0.0793280]
```

A08 固定数组（无状态，7B 的输入特征/概率基础）：

```js
import fs from "node:fs";
import { loadModel, buildBaseFeatures, buildCausalWindowFeatures } from "./deployment/src/index.mjs";

const raw = JSON.parse(fs.readFileSync("experiments/A00/batch7_prepare/fixed_replay_input.v1.json", "utf8")).a08_causal_streaming;
const built = buildBaseFeatures({ emg: raw.emg, imu: raw.imu, flex: raw.flex });
const mode = "emg_imu";
const model = loadModel(`models/bundles/a08_causal_streaming_${mode}`);
const rows = buildCausalWindowFeatures(built.base, mode); // Float32Array[55], dim 45
const positive = model.positiveProbability(rows);        // 55 个正类概率
```

## 公开入口（契约冻结名）

| 名称 | 7A 状态 |
|---|---|
| `export_model(model, manifest)` | Python，已实现（`deployment/export_model.py`） |
| `loadModel(bundle, options?)` | JavaScript，已实现（`deployment/src/model.mjs` / `index.mjs`） |
| `processBlock(block)` | **7B**，占位抛 `A17_7B_NOT_IMPLEMENTED` |
| `finalizeSet()` | **7C/7B 后续**，占位抛 `A17_7B_NOT_IMPLEMENTED` |

`loadModel` 校验 `forest.json` 字节数/SHA、manifest SHA（存在时）、维度/类序/树数/节点数、
叶分布和=1、feature names 唯一、`mdf_profile` 与算法/窗口自洽；
`expect:{mdf_profile:"history_bin256"}` 等错配会抛 `ModelCompatibilityError`。

## 重新导出

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/export_model.py --write
PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/export_model.py --check
PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/make_fixture_bundles.py
```

只写 `models/bundles/`。`--check` 会内存重建 8 个真实 bundle 并与落盘字节逐字节比较
（16 个文件），当前 `{"checked":16,"problems":[],"ok":true}`。

完整接口、单位、错误、数值规则见 `docs/modules/A17.md` 与 `reports/handoff/A17_交接报告.md`。

---

# 7B 追加（A17-B7B-R1）· SMB1 / 水位 / 流式事件 / 只读影子回放

7A 的“7B 未做、processBlock 抛 A17_7B_NOT_IMPLEMENTED”声明由本节更新。**7C 仍未做，无接管。**

## 新增模块

```text
deployment/src/
  smb1.mjs              SMB1 v1 decodeLine/tryDecodeLine/summarizeBlock/crc16Ccitt（BigInt t0_us）
  ingest_state.mjs      IngestState: seq/coverage/pathWatermark/boxClosure/dup/out-of-order/gap/reset/switchSession
  detector_stream.mjs   DetectorState: 100ms bins/warmup50/trailing5/真实森林概率/hysteresis/candidate/flush
  shadow_session.mjs    ShadowSession/runShadowReplay：只读、零 ledger/count/prompt/audio 写入
  routing_7b.mjs        routePaths：A04 FLEX gate 条件路由（gate 关→禁用 FLEX 并给 reason）
deployment/cli/
  run_7b_parity.mjs     75 行原始 SMB1 端到端影子对照 29/29（max_abs_diff=0）
deployment/patches/
  w_shadow_wiring.proposed.patch (+README)  **未应用**的 W 接线提案；dry-run 通过，未改 W
```

## 最小调用

```js
import {
  loadModel, configureShadowRuntime, processBlock, finalizeSet,
  decodeLine, IngestState, DetectorState, ShadowSession, routePaths,
} from "./deployment/src/index.mjs";

const model = loadModel("models/bundles/a08_causal_streaming_emg_imu");
configureShadowRuntime({ model, sessionId: "a17-7b-demo", sourceIds: ["arm-ring-1"] });
const rec = processBlock(lineFromFixedStream, { arrivalMs: 100 }); // {ingest_status:'accepted', boxes:[...], ...}
const fin = finalizeSet();                                         // {status:'finalized', complete, coverage_complete, candidates}
```

未 `configureShadowRuntime` 时 `processBlock/finalizeSet` 抛 `A17Error(code="A17_SHADOW_NOT_CONFIGURED")`。
没有 takeover/接管函数。`ShadowSession.stats` 的 `ledgerWrites/countWrites/promptWrites/audioCalls` 恒 0。

## 测试（从 E）

```bash
node deployment/cli/run_7b_parity.mjs
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A17/7b/verify_local_injection_7b.py
node --test deployment/tests/*.test.mjs                 # 51 tests / 51 pass
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A17/ -q  # 17 passed
```

范围：JS 原始 SMB1 → decode → ingest 水位 → A08 streaming → candidate 为端侧 Node 实测；
A09 重复/修订与 A11 分相是 Python reference + **注入中间量局部测试**（18/18，LOCAL ONLY，
JS 未移植，不等同端到端）。7C 未做；无真机/浏览器/A18 7B/A19。

---

# 7C 追加（A17-B7C-R1）· 提示抑制 / 历史读取 / 发声去重 / 显式接管与回退

7C 的提示层与状态机在 `deployment/src/prompt_governor.mjs` 与 `runtime_mode.mjs`。
**生产 takeover 未开放**：`qualified_takeover_paths=[]`，无 JS A09/A16 端到端等价出口。

```js
import {
  decideFeedback, PromptLedger, AudioPromptScheduler,
  RuntimeModeController, A17_MODES,
} from "./deployment/src/index.mjs";

// 1) 提示决策（A16 decide_feedback JS port）
const d = decideFeedback(rep, evidence, history);   // status issued/suppressed_cooldown/duplicate/...
// 2) 有状态提示账本 + 读历史
const ledger = new PromptLedger({ sessionId: "s17" });
const d2 = ledger.decideFeedback(rep, evidence);    // issued -> feedbackLog + decisionLog
ledger.readHistory({ sessionId: "s17", asOfMs: 200000 }); // deep copy, read-only
// 3) 发声去重
const audio = new AudioPromptScheduler();
audio.speak(d2);                                    // {spoken:true,...}; 同一 feedback.id 再次 -> already_spoken
// 4) 三模式 + 回退；生产默认 fail-closed
const ctl = new RuntimeModeController();            // mode closed, qualifiedPaths=[]
ctl.enableShadow({ shadowSession });                // 只读影子，outlet 不调用
ctl.requestTakeover({ path: "a17:candidate", explicit: true }); // throws A17_TAKEOVER_BLOCKED_NO_QUALIFIED_PATH
```

仅 `testOnly:true` 的 unit-test harness 可传 `qualifiedPaths:["fixture:test-only-qualified"]` 来验证
显式 takeover → 只走 A09/A16 等价 outlet → 旧会话可读 → rollback 回 shadow/closed 状态机；
它不是生产资格。`AudioPromptScheduler` 仅做 speak-once 决策，不调用真实音频 API。

新增 CLI：`deployment/cli/run_7c_parity.mjs`（23/23）、`run_7c_mode_check.mjs`（30/30）；
测试 `deployment/tests/07_prompt_7c.test.mjs`、`08_mode_7c.test.mjs`（Node 总 65/65）。
未应用补丁：`deployment/patches/w_prompt_takeover_wiring.proposed.patch`（advice.js 可选过滤钩子 +
默认禁用 `a17-prompt-bridge.js`；不含 index 标签；不是 takeover 补丁）。
完整细节见 `docs/modules/A17.md` §14–18 与 `reports/handoff/A17_交接报告.md` 7C 节。

---

# 第七批返修第一轮（A17-B7C-REPAIR1）

按 `reports/codex_review/batch7_01` S1–S4 修复（先复现后修复；未执行 A17 第二轮）。

- **S1/S2** `runtime_mode.mjs`：`qualifiedPaths` 为 #private Set，非 testOnly 的非空
  可迭代资格输入一律 `A17_TEST_QUALIFICATION_OVERRIDE_FORBIDDEN`；公开 getter 是冻结副本；
  takeover 中重复 `requestTakeover` 抛 `A17_TAKEOVER_ALREADY_ACTIVE`，不改 `previousMode`；
  一次 rollback 后两个出口不再发送（outlet 调用 0）。
- **S3** `shadow_session.mjs`：构造和新增 `switchPath()` 真实使用 `routePaths(calibration)`
  标定门控、availableModalities、可用模型（models / provided / sibling）与 `flexPolarity`；
  `-1` 传到 detector；FLEX 路缺 polarity 抛 `A17_FLEX_POLARITY_REQUIRED`；换路重置 detector。
- **S4** `ingest_state.mjs`：恢复 continuity 起点用实收 block t0；每块重建 grid_origin，
  coverage right = t0 + N*1e6/fs；时钟跳变后 right 由 200 → 1200；缺口前的 box 为
  `residual_box` 而非 closed。
- 测试隔离：CLI 支持 `A17_EVIDENCE_DIR`；Node/pytest 的 CLI 输出固定写
  `experiments/A17/repair1/test_scratch/…`，不再覆盖旧 7A/B/C 结果。
- 新增 `deployment/tests/09_repair1_regression.test.mjs`（9 条 S1–S4 回归），Node 总
  **74/74**。详见 `docs/modules/A17.md` §19–22 与
  `experiments/A17/repair1/README.md`；**生产 takeover 仍关闭**。

---

# 第七批返修第二轮（A17-B7-ROUND2-R1）· 窄 JS A09/A11/A16 端口

新增 `deployment/src/repetition_ledger.mjs`（A09 单叶账本 + revision/duplicate/order/conflict）、
`phase_stage.mjs`（A11 historical `turn_candidates`/`resolve_phases`）、
`coaching_reference.mjs`（A16 pure-mode `get_reference`/`update_reference`/`review_response`）。
`index.mjs` 同时导出 snake_case 别名（供 A18 export audit）。`prompt_governor.mjs` 的
`A16_PROMPT_CONFIG.config_version` 更新为 `A16-CFG-B7FIX-R1`（阈值未变，14 固定 decision 仍全等）。

`node deployment/cli/run_round2_parity.mjs` → **33/33**、`first_divergence=null`
（合同投影；A11 两项为 to_dict 全量 deep-equal）。新增 `deployment/tests/10_round2_ports.test.mjs`
（8 个），Node 总 **82/82**；pytest A17 **26**。

三条 A13-Python 合成视觉候选（400ms<800、ROM15°<20、peak130°<145）均到达 JS A09 可计数
（`experiments/A17/round2/parity_round2_result.json.visual_chain`）；**不是 A13 JS/视频**。
未改 W，未应用补丁；**production takeover 仍关闭，qualified_takeover_paths=[]**；
A09/A11/A16 仅窄端口，未移植部分见 `docs/modules/A17.md` §23–27 与
`experiments/A17/round2/README.md`。

---

# 第七批返修第二轮续（A17-B7-ROUND3-R1）· 单一固定向量链

`deployment/cli/run_round3_chain.mjs`：**同一条 7B 固定 SMB1 流**依次走
decode → ShadowSession candidate → wholeSessionFeatures → classifyWholeSession(A10) →
RepetitionLedger rev1→rev2 → turnCandidates/resolvePhases(A11 historical) → decideFeedback(A16) →
PromptLedger → AudioPromptScheduler。`experiments/A17/round3/chain_parity_round3_result.json`
**18/18，first_divergence=null**（分阶段 contract projection；A11 为全量 deep-equal）。

顺带修复链中暴露的 A11 非零 rep 起点问题：FLEX 锚点用 `floor(start_ms/20)` 起切、
IMU grid 索引按实际 t（`imu_first_index=500`, last=564, flex first=5000, count=33）。
`deployment/tests/11_round3_chain.test.mjs` 4 个回归；Node **86/86**、pytest **29**。

**仍不是 A00 真实装配/生产资格**：A00 仍 `A00-B7-RETRY1-PREP-1` 候选（ready=false,
dispatch_enabled=false）；A17-01/A17-03 仍待 A18 独立复验；W 未改；takeover 仍关闭。

---

# batch7_02 第一相（A17-B7C-REPAIR2-R1）· S3a S3b S4a S4b S4c

只修 S3a/S3b/S4a/S4b/S4c；**D2 chain integration 未做**。
`shadow_session.switchPath` 复用 detector 并 soft-reset 索引/时间网格（same-mode同极性保留 warmup）；
switchPath 与构造器共用 flexPolarity 校验；`IngestState._drainPending` 做 t0 jump 检查；
`finalizeSet` 先 `expirePending`+`pushIngest` 再 flush 并返回 `ingest_pending_*`/`ingest_gaps`；
`_gapAndContinue` gap 时间使用 expected_t0。新回归 `deployment/tests/12_batch7_02_edge.test.mjs` 6 条；
Node 92/92、pytest 32；100场80ms replay 100/100。未开 takeover、未改 App。

---

# batch7_03 第一相（A17-B7C-REPAIR3-R1）· A17.1–A17.4

- A17.1 `DetectorState.pushIngest`: accepted 按 continuity `:cN` 分组逐个消费；ordered/reordered
  跳时后边界相同 [5000,5100) interrupted、boxes52。
- A17.2 仅 `requiredChannels` 参与判定；非必需 FLEX 丢包不重置 EMG+IMU（`_applyOptionalCoverage`
  只维持 snapshot coverage）；真实三路缺 FLEX 仍降级。
- A17.3 finalize 汇总 pending-stage candidates 并只交付一次；重复 finalize 返回 duplicate +
  首轮终态（complete/coverage/watermark/state 相同）、candidates []；新增 `has_gaps/gap_count/
  has_partial_bins/has_unresolved_pending`。`coverage_complete` 无残箱≠无缺口。
- A17.4 `flexGate` 只接受 boolean use_flex；非布尔降级关闭 (`flex_gate_non_boolean`)。
新测 `deployment/tests/13_batch7_03_stream.test.mjs` 7；Node 99/99、pytest 35；
100 场 80ms replay 100/100；verify.py failed=[]。**D2 未做；production takeover 仍关闭。**

---

# batch7_04 追加补修（A17-B7C-REPAIR4-R1）· Standards 1–2

- `detector_stream.pushIngest` 不再按各通道局部 continuity 的 `:cN` 后缀跨通道分group；改为按
  accepted chunks 的实际 `t_session_ms` 区间重叠成 time cohort、按采集时间升序逐段消费
  （缺第1包 EMG + 第7包起 t0+1000 的两顺序均 wm1900、warmup6/17/18、boxes相同）。
- `_applyOptionalCoverage` 按可选通道 continuity 边界刷新快照 coverage（FLEX t0回拨时
  200→100）；EMG/IMU 300、watermark300 不变。
- 新测 `deployment/tests/14_batch7_04_mixed_stream.test.mjs` 6；Node105/105；pytest38；
  100场80ms replay 100/100；verify04 A17.required true + diagnostic true（failed 仅其他角色 A09 四项）。
  **D2 未做；production takeover 仍关闭。**

---

# batch7_06 追加补修（A17-B7C-REPAIR6-R1）· Standards 1

- `detector_stream.pushIngest` 不再用 session-time 区间重叠/时间排序分 cohort；改为按
  `sample_index_start*1000/fs_hz` 源序列网格分组并升序消费（先旧段，再 continuity reset/预热新段）；
  缺源序号抛 `source_order_unresolvable`。
- 30/30 时钟顺序对照相等（−5/−100/归零/切点7、51/缺EMG或IMU），cut51 −5 both 52箱 +
  [5000,5100) interrupted, wm5295；ordered 基线逐项不变；真实 available_at（box50 6100 vs6200）保留。
- 新测 `deployment/tests/15_batch7_06_clock.test.mjs` 4；Node109/109、pytest41、replay100 100/100；
  verify06 A17 全 true（failed 仅 A16 其他角色4项）；verify04/03 failed=[]。
  **D2 未做；production takeover 仍关闭。**

---

# batch7_07 定向返修（A17-B7C-REPAIR7-R1）· Standards 1

- `detector_stream.chunkSourceOrderMs` 用 decoded source `seq_start*1000/fs_hz`（不再
  sample_index_start），修复首包缺EMG/IMU时各通道首见零点不同导致的源序 cohort 错位；按源序
  升序消费，先旧段后 reset/warmup；缺源序号抛 `source_order_unresolvable`。
- start 45/45 equal（前21）、clock30/30、cut52 emg−5 both 53箱 [5100,5200) interrupted；
  45 ordered 基线不变；availability box51 6200 vs6300 preserved。
- 新测16_... 3条; Node112/112、pytest44、replay100 100/100；verify07 A17两项/control全true
  (failed 仅A11/A00其他角色7项)；verify06/04/03 failed=[]。**D2未做；takeover 关闭。**

---

# batch7_08 并行补修（A17-B7C-REPAIR8-R1）· Standards 1

- `detector_stream`：每通道首见用 `anchor=round(t0_us*fs/1e6)` 标定 `origin=u32(seq_start-anchor)`，
  后续 `sourceOrderMs=u32(seq_start-origin)*1000/fs`；按源序 cohort 先旧段再 reset/warmup；
  缺校准抛 `source_order_unresolvable`。处理独立起点、首包缺路、共同偏移、EMG单独回绕与共同回绕。
- seq 36/36 equal groups all0；delta0 flushed、其余 interrupted；full boxes/warmup/候选/水位同；
  availability box50 6100 vs6200 retained；repeat finalize幂等；start45/clock30 still45/30。
- Node117/117、pytest48、replay100 100/100；live copied verify最终 failed=[]；verify07/06/04/03 failed=[]。
  **D2 未做；production takeover 仍关闭。**

---

# batch7_09 并行补修（A17-B7C-REPAIR9-R1）· Standards 1

- IngestState 每 pushBlock 分配共享 `source_block_id`（WeakMap，pending 释放后保留）；
  DetectorState 不再用首见 t0 反推 origin，改由包含全部必需通道的 source block 用该块
  seq_start 标定每通道 u32 origin；按 `u32(seq-origin)*1000/fs` 源序先旧段再 reset/warmup。
- 未标定且一次 accepted 跨多个 source_block 的批显式抛 `source_order_unresolvable` 并记诊断。
- order 36/36（原28/36）；cut52 difficult both [5200,5300) interrupted wm5595；delta0 flushed；
  full boxes/segment/state/warmup/candidate/watermark equal；availability causal retained；
  missing IMU/wrap+missing extension pass；Node124/124、pytest51、replay100 100/100；
  verify09 failed=[]；verify08 copied failed=[]；seq36/start45/clock30仍 pass。
  **D2未做；takeover关闭。**
