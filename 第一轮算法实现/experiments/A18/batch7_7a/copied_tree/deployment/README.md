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
