# A03 参数说明（A03-B2-R1）

`evaluation.json` 记录 A03 评估口径的版本化默认值、单位、来源与验证状态。
状态是 **candidate_defaults_for_A00_A01_review_not_frozen**：A01 只冻结了
A03 的入口**名称**，没有冻结本批的参数签名/配置结构；本文件不修改
`configs/runtime/`（A00 独占）或 `configs/A01/`。

| 参数 | 值 | 来源 / 状态 |
|---|---|---|
| `start_tolerance_ms` | 500.0 ms（含等号） | 任务书 A03 §2.3；历史 `复算.py`；已复现 3173/3139/3106/3052 与单元测试 |
| `end_tolerance_ms` | 500.0 ms（含等号，仅已配对事件上核对） | 同上（双边界口径） |
| 匹配顺序 | `(abs_start_error, ref_index, pred_index)` 升序贪心 | 任务书 §2.3；单元测试覆盖平局与不再择优 |
| 尾部超差 | 起点命中但 `abs(end_error) > end_tolerance_ms` | 单元测试 + 历史复算 |
| F1 | `2*TP/(Nref+Npred)`，分 start / double_boundary / joint 三层 | 历史核对通过 |
| P95 | 绝对误差排序后线性插值（type 7，同 numpy/pandas 默认） | 与历史明细复算 MAE/P95 一致 |
| 时间误差范围 | 全部起点匹配对（含 tail）；符号 = 预测 − 参照 | 历史 `复算.py` 口径 |
| 参照终点 | `pause_start_ms`（不是 `end_ms`）；换向 `ecc_start_ms` 只用于换向评分 | 任务书 §2.2；全 3173 行测试 |
| bootstrap | 按受试者重抽，seed 20261219，draws 10000，2.5/97.5 百分位 | 历史 `复算自动分段与分类.py` 的固定模型区间；`numpy_pcg64` 可选复现 |
| bootstrap 范围 | **fixed_model_saved_predictions_only** | 不重训；`retraining_not_run` 显式单列 |

没有阈值/归一化搜索阶段，也不在本批拟合任何模型；因此不存在用测试侧选
阈值的问题。下游做调参时，只可用 `loso_splits` 返回的 `train_rows`，不得用
`test_rows`，并应把样本索引按全场固定顺序预先生成后再按训练侧筛选（历史
`复算.py` 的 sample 即全场固定顺序生成、`people != person` 才用于拟合）。

`evaluation.json` 是本角色对默认值的书面记录，当前代码里的默认常量与之
一致；没有自动覆盖代码的机制（避免把候选默认伪装成 A00 冻结运行组合）。
