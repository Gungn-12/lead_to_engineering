# A17 7A · 模型 bundle（models/bundles/）

交付版本 `A17-B7A-R1`。8 个真实、可直接 Node 推理的 bundle + 2 个明确标注 fixture 的
微型树；索引 `bundle_index.json`（`a17.bundle_index.v1`）。

## 真实 bundle（均从 A05/A08/A10 已冻结源权重导出，未重训）

| bundle_id | 来源 | 维度 | 树 | 节点 | streaming_eligible |
|---|---|---:|---:|---:|---|
| `a10_emg_flex_ws_full` | A10 `deployment_backup/2.0.0/full/EMG_FLEX_WS`（A10-FREEZE-B5-R1） | 14 | 100 | 89,404 | false（rep-end whole_session，非 T1） |
| `a08_causal_streaming_emg` | A08 `causal_streaming/1.0.0/deployment_full/emg` | 10 | 36 | 9,996 | true |
| `a08_causal_streaming_imu` | 同上 `imu` | 35 | 36 | 8,986 | true |
| `a08_causal_streaming_flex` | 同上 `flex` | 10 | 36 | 6,148 | true |
| `a08_causal_streaming_emg_imu` | 同上 `emg_imu` | 45 | 36 | 6,444 | true |
| `a08_causal_streaming_emg_flex` | 同上 `emg_flex` | 20 | 36 | 6,790 | true |
| `a08_causal_streaming_imu_flex` | 同上 `imu_flex` | 45 | 36 | 5,530 | true |
| `a08_causal_streaming_emg_imu_flex` | 同上 `emg_imu_flex` | 55 | 36 | 5,148 | true |

每个目录：`manifest.json`（来源、训练编号、版本、类别、特征顺序与单位、预处理、精度、阈值、
适用通道/时间模式、叶分布说明、校验摘要）、`forest.json`（扁平节点数组：
`children_left/children_right/feature/threshold/value/n_node_samples`；叶 `children=-1`；
`value[node][class]` 为 sklearn 归一化类比例）、`manifest.sha256`（manifest 字节 SHA-256）。

`bundle_index.json` 列出每个 bundle 的 `manifest_sha256`、`forest_sha256`、`forest_bytes`、
`forest_counts`、`source_weights_sha256`，并在 `a05_unavailable` / `not_exported` 里说明
**哪些没有导出及原因**：

- **A05**：无可部署冻结模型（given/auto 均 offline research / 历史保存边界回测）→ 不写 bundle。
- **A08 offline_baseline**（147）：有未来 +2/+4 箱特征，`streaming_eligible=false` →
  永久禁止接入 T1/A17 实时路径，不导出。
- **A08/A10 LOSO 折模型**：评估用，不是 deployment full，不导出。
- **A10 given/auto**（105）：`deployable=false` / `history_bin256`，不导出。

## fixture（不是训练模型，不是任何 A05/A08/A10 来源）

`fixtures/a17_fixed_tree_fixture_v1`（3 树 3 类 2 特征）与 `fixtures/a17_tie_fixture_v1`
（2 树 2 类 1 特征）。`evidence_level=synthetic_fixture_not_a_source_model`、`deployable=false`；
默认 `loadModel` 会以 `bundle_not_deployable` 拒绝，测试需显式 `allowFixture:true`。
用来验证 tree 序列化、`x<=threshold` 等号、float32 相邻浮点、跨树平均、类别平票的
class_order 首类规则。

## 载入（从 E）

```js
import { loadModel, loadModelFromIndex } from "./deployment/src/index.mjs";
const m = loadModel("models/bundles/a08_causal_streaming_emg_imu");
const viaIndex = loadModelFromIndex("models/bundles/bundle_index.json", "a10_emg_flex_ws_full");
```

校验失败显式抛错（`manifest_digest_mismatch`、`forest_truncated`、`forest_digest_mismatch`、
`feature_spec_inconsistent`、`model_compatibility_mismatch`、`feature_dimension_mismatch` …）。

## 再生成 / 核对

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/export_model.py --write
PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/export_model.py --check
PYTHONDONTWRITEBYTECODE=1 python3 -B deployment/make_fixture_bundles.py
```

`--check` 当前 `{"checked":16,"problems":[],"ok":true}`。完整协议见 `docs/modules/A17.md`。
