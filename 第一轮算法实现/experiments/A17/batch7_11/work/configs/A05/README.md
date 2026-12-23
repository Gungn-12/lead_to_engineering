# A05 版本化参数

- `baseline.v1.json`：给定段历史复现参数。`parameters` 与代码 `BASELINE_PARAMS` 逐值相等；`parameters_sha256` 是规范化 JSON 摘要。历史成绩与重新从原始波形训练的结果分开保存在 `experiments/A05/batch3/`。
- `causal.v1.json`：T1 纯因果启发式初筛参数。`validation_status=unvalidated_heuristic_proposal`，**没有**群体 AP、敏感度或校准概率结论。阈值只服务于因果安全回放与合成边界测试；第四批若有独立窗口真值，另立版本调参，不能回写本版。
- 两个文件均仅属于 A05；没有改 `configs/runtime/` 或任何其它角色配置。读取参数不是加载模型；模型清单与文件摘要位于 `models/A05/`。
