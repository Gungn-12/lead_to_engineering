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
