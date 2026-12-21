# configs/A18 · 独立验收规则（版本化）

`acceptance_rules.v1.json` 是 A18 第 2 批第 1 轮的**验收规则清单**，不是业务阈值：

- `acceptance_version = A18-B2-R1`，`rule_version = A18-RULES-B2-R1`，`contract_version = 1.0.0`（contract 已由 A00 `A00-FREEZE-B1-R2` 冻结）。
- scope 名严格使用 A01 `contracts/v1/INTERFACES.md` §10 的六个冻结字符串：
  `contracts`、`baseline`、`causal`、`integration`、`parity`、`support`。
- 本轮共 **66** 条检查：contracts 10、baseline 12、causal 11、integration 14、parity 7、support 12。
- 已可执行的 `contracts` / `baseline` 的 expected 由 `tests/integration/a18_acceptance/` 与
  `tests/fixtures/acceptance/expected/*.json` 提供；后四个 scope 的 `expected` 已按任务书
  **准备**，但状态一律 `not_run`，`missing_upstream` 给出缺口，不能当作通过。
- 未指定参数没有猜：例如 `top_pause_no_split_ms` 明确写“未冻结”，A18 不设业务阈值。
  容差来自任务书 §2/§3 的明文：匹配起点/终点 500 ms（含等号）、T1 箱 100 ms、
  上臂不足 20°、时长不足 800 ms 仍保留候选；数值容差 1e-9/1e-6/1e-15 是验收浮点比较
  容差，不是算法阈值。
- 参数/规则的验证状态：**A18 第 2 批第 1 轮验收规则，待 A01/A00 复核**；未冻结的函数名
  （`run_acceptance`、`run_scope`、`match_events_independent`）在交接单中声明为假设。

## 怎么运行

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"
PYTHONDONTWRITEBYTECODE=1 python3 -B -m tests.integration.a18_acceptance \
  --scope contracts baseline --out reports/acceptance/A18_batch2_round1
```

`acceptance_rules.v1.json` 中每条检查有 `id`、`title`、`requirement`（任务书/契约出处）、
`owner`（负责 Agent）、`severity`、可选 `tolerance`/`expected`/`not_run_reason`/
`missing_upstream`。修改规则必须升版本并保留旧版本文件与证据；不要原地改写历史 golden。
