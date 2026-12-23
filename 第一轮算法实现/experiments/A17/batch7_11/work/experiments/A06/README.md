# experiments/A06 —— IMU 姿态与重力轨迹（第 5 批证据）

全部命令从 E 执行，`PYTHONDONTWRITEBYTECODE=1 python3 -B`。

| 文件 | 内容 |
|---|---|
| `minimal_example.py` / `minimal_example_output.json` / `minimal_example.log` | 三入口最小固定输入例（合成，见 `docs/modules/A06.md` §2.3） |
| `build_evidence.py` / `minimal_failures.json` | 12 个边界/负例输入的 预期-实际（缺包、gap、重复、乱序、磁骤变、磁移除、零主轴、低运动、缺 mount、默认复判、负增益不覆盖、真值字段忽略） |
| `evaluate_review.py` | **历史同折同段复判增益评估**：读 A10 保存预测 3,139 段（可复判 1,239 段）+ 40 个原始 100 Hz IMU CSV，通过真实 `update_imu → state.trajectory() → describe_orientation` 计算重力参考特征（`mode="gravity_reference"`，VQF 不可用）；每折阈值只在 19 个训练受试者上选择；训练侧净增益>0 才 enable。**结果：0/20 折通过；默认保留初始类别，无冻结规则** |
| `historical_review_features.csv` | 1,239 段特征（subject/exercise(truth,打分用)/start_ms/end_ms/boundary_ok/BP_pred/BP_confidence/status/mode/reason/quality/coverage/motion_level/peak_tilt_deg/gravity_change_deg/n_samples） |
| `historical_gain_report.json` | 汇总：A10 基线 1184/1239 正确（55 错）、gated corrected 0/new_wrong 0/coverage 0、反事实 corrected 28/new_wrong 400/net -372/coverage 0.3454、truth_fields_used_for_routing=false |
| `historical_gain_folds.csv` | 20 折明细（chosen threshold、training net gain、enable 标志、ungated/gated 纠正/新错/覆盖、base 正确/错误） |
| `reproduce_evaluate_review.log` | 评估 stdout（16.656 s，退出码 0） |
| `pytest_A06.log` / `pytest_A06.xml` | A06 单测 73 passed / 0 failed / 0 skipped（1.14 s） |
| `full_repo_pytest.log` / `full_repo_pytest.xml` | 全库 pytest 最新结果：**exit 0，843 passed in 31.46 s**（JUnit 843/0/0/0）。早段 06:27 曾因并行新增 `tests/unit/A07/_helpers.py` 与 A08 `from _helpers import …` 重名出现 3 collection errors（非 A06；已由并行角色修复；说明见 `full_repo_pytest_early_collision_note.md`） |
| `full_repo_pytest_excl_A07_A08.log` | 排除并行冲突目录后的全库结果：719 passed in 30.80 s（并行角色仍在增测试） |
| `full_repo_pytest_early_collision_note.md` | 早段（06:27）并行 A07/A08 `_helpers` 重名导致 3 collection errors 的记录；已由并行角色修复 |
| `ruff.log` | `ruff check`：All checks passed! |
| `write_manifest.py` / `file_manifest.sha256` / `scope_audit.json` | 文件摘要与范围自审 |

复现（从 E）：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A06/ -q
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A06/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A06/build_evidence.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A06/evaluate_review.py   # ~17 s, 读 40 个原始 IMU CSV
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A06/write_manifest.py
sha256sum -c experiments/A06/file_manifest.sha256
```

**禁止误用**：`historical_gain_report.json` 的 `ungated_candidate_rule_counterfactual`
是反事实数字，**不是**启用的规则；本批没有冻结复判规则，**不得开启覆盖**。
所有真实数据特征仅有加速度计重力参考（无 VQF、无 mount，无起止倾角/旋转轴）。
