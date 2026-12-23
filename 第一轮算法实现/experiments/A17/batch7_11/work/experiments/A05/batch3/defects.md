# A05 第 3 批缺陷与边界追踪

## D1（已修复）跨模态右窗用 ceil，历史原式是 `//`

- 最小样本：`row_id=sess-19dfe165fd5508e1:set1:rep2`，SIM01/curl/set1/rep2，`t=41038 ms`。完整记录见 `first_floor_ceil_difference.json`。
- 首个偏差：正确 `//` 取窗 FLEX 步差/跨度 `4508/26317`；首版 ceil 取窗 `4604/26413`；accel 这一条碰巧相同。总体首版只有 407/3173 行在 `rtol=1e-6, atol=1e-9` 内；ceil 在 t 不整除 10/20 时偏移一个原生样本。
- 修复：`_floor_grid_index` 按历史 `(t-100)//10`、`(t+100)//10`、`(t-100)//20`、`(t+100)//20`；重新训练。`feature_parity.json` 现 3173/3173 通过，2/6/9 维 AP 分别 0.478495425 / 0.923364030 / 0.938739784；6/9 维与历史保存值对齐。
- 实测复测：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A05/batch3/reproduce_baseline.py`，退出 0；`pytest ... tests/unit/A05/` 通过。

## D2（已修复）成功路径未登记 message_id，重复消息被判 out-of-order

- 最小复现：先喂 14 个静息 50 点块（最后状态 clean），重复最后一个 `message_id=rest-13` 的完全相同消息；首版返回 `disposition="out_of_order"` 而不是 `duplicate`。首个失败保存于 `pytest_a05_first.log::test_duplicate_out_of_order_and_message_conflict_are_state_noops`。
- 修复：所有返回并设置 `last_result` 的分支统一调用 `_remember`（写入有界 `state.processed`）。重复 exact message 现返回原结果且 `state` 完全不变；同 id 改内容返回 `message_conflict`，旧序号返回 `out_of_order`，均不更新状态。
- 实测复测：`tests/unit/A05/test_causal.py` 该用例通过；最终 25 passed。

## 未修/未授权边界（不是通过删测试绕过）

- A09 自动段缺失：`assess_auto_rep` 只提供入口，given 模型被 `model_boundary_source_mismatch` 拒绝，自动边界覆盖率/误报未运行。
- T1 无群体窗口真值、无硬件延迟测量：阈值是 `unvalidated_heuristic_proposal`，无 AP/校准概率结论。`screen_stream` 只允许尾随窗和历史静息/恢复，不能用全段去均值/全局寻峰。
- A01 的正式 `model_manifest` 没有本给定段 feature profile（100 点/step 10，非 3 个 MDF profile）；A05 用 `a05.model_manifest.v1` 本地清单并由卡片/摘要明确标识，待 A01/A00 审核接入，未改共享契约。
- 全量 `research_full` 使用全部 3173 行的研究拟合已单列并标 `research_full_fit_not_deploy`，不把它冒充 LOSO 结果或部署/T1/端侧模型。
