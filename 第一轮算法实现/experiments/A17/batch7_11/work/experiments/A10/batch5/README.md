# experiments/A10/batch5 — 第五批 A07/A06 回接证据（A10-B5-R1）

> 证据等级：**A07 原始波形整次特征重训（LOSO） + A06 历史保存复判证据回放 + 合成 A07/A06 接口测试**。
> 不是在线因果、端侧、真机或独立实测；外层 LOSO 的 A08 边界是交付的 subject-OOF 预测（A10 未嵌套重训 A08，见交接风险）。

## 复现（从 E，均 `PYTHONDONTWRITEBYTECODE=1 python3 -B`，pytest `-p no:cacheprovider`）

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/batch5/build_no_imu_segments.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/batch5/reproduce_emg_flex_ws.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/batch5/evaluate_a06_review.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/batch5/build_batch5_manifests.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A10/batch5/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A10/ -q \
  --junitxml=experiments/A10/batch5/pytest_results.xml
```

## 文件

| 文件 | 内容 / 证据 |
|---|---|
| `build_no_imu_segments.py`、`a09_no_imu_emg_flex_segments.json` | A08 saved `EMG+FLEX`（3085） + FLEX helper；调用 A09 实际 `historical_split_interval` 得到 **3125** 个 no-IMU 预测段。A09 replay before/after double TP 3004→3077。保存预测回放，非在线 A09。 |
| `reproduce_emg_flex_ws.py`、`.log`、`emg_flex_ws_features_plan.csv`、`emg_flex_ws_features_no_imu.csv` | 用 A07-B5-R1 `whole_session_features` 提取：plan 3173、no-IMU 3125；A07 复算两处均覆盖 100%。重训 20 LOSO+1 full 的新 `EMG_FLEX_WS` 2.0.0 模型（21），并计算同折 A07-on-plan control（不保存权重）。 |
| `deployment_backup_metrics.json` | 主部署 LOSO：n=3125、错=1037、acc=0.66816、Macro-F1=0.662298；同折 plan control: 错=855、acc=0.7305389、旧历史LR 错=846/acc=0.7333754、delta=-0.2836pp；A07 覆盖/边界覆盖；逐人/逐动作/混淆。 |
| `a07_whole_session_feature_coverage.json` | plan 3173/3173、raw no-IMU 3085/3085、split no-IMU 3125/3125 均 100%、0 reject；start 覆盖 3125/3173=98.4872%，双边界覆盖 3077/3173=96.9745%。这些是条件于已检测候选的特征覆盖；runtime仍要求显式标定/无伪迹。 |
| `a07_sample_provider_parity.json` | 对 A07 官方 fixed sample：14 个 values **bitwise equal**、字段相同；rms 14.1421356 µV、mdf 79.98651575 Hz、profile welch_v04、scope whole_session。 |
| `training_audit.json` | 新 21 权重 SHA 全唯一、与第4批 105 旧权重交集空、旧权重仍匹配旧 snapshot。`nested_a08_retraining=false`。 |
| `evaluate_a06_review.py`、`.log`、`a06_review_integration_metrics.json`、`a06_review_integration_predictions.csv` | A06 1239 可复判段（实际 BP saved）→ A10 1184 正确/55 错；A06 20折0正增益；428 个 pose class冲突被 A10 标 `a06_review_conflict`，0 override_enabled/0 applied/0 corrected/0 new_wrong；默认无策略 1239 个 advisory/not_frozen。 |
| `build_batch5_manifests.py`、`build_batch5_manifests.log` | 生成 `configs/A10/classification.v2.json`、`models/A10/manifest.v2.json`、`models/A10/deployment_backup/2.0.0/manifest.json`、`models/A10/end_side_input_contract.v1.json`、`models/A10/FREEZE-B5-R1.json`。 |
| `minimal_example.py`、`.log`、`minimal_example_output.json` | 固定 A07 样例+全量冻结模型：无IMU默认A07 provider 返回 `lateral_raise`/confidence0.5746/path `emg_flex_whole_session`；A06 真实负增益候选冲突 flag；接口样例非性能。 |
| `batch4_*.snapshot` | 上批 manifest/config/file-manifest 原样快照；用于证明旧权重和旧根清单未改。当前 `experiments/A10/file_manifest.sha256` 保留为第4批历史清单；第五批最终文件摘要见 `experiments/A10/batch5/file_manifest.sha256`。 |
| `pytest.log`、`pytest_results.xml`、`full_repo_pytest.log`、`ruff.log` | 最终实际测试/回归/static evidence。 |
| `scope_audit.json`、`file_manifest.sha256` | 只写 A10 授权路径的 mtime 自审与第五批成品 SHA 列表。 |
