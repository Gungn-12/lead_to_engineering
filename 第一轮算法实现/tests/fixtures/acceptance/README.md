# tests/fixtures/acceptance · A18 人工算例、最小反例与独立期望值

本目录**独立于 A01 的 `tests/fixtures/contracts/`**（只读引用，不修改）。这里不放产品逻辑；
所有内容是 A18 验收规则的输入或可复查期望值。

## expected/

| 文件 | 内容 | 期望来源 |
|---|---|---|
| `matcher_cases.v1.json` | 12 个匹配最小反例 + 6 个错误码例（M-01…M-12、E-01…E-06） | 手算/任务书 §2.2 规则推演；独立 matcher 是执行器 |
| `coverage_cases.v1.json` | 4 个覆盖右界算例（含 250@500Hz→500ms、BigInt µs、rate 1.001、30Hz 视频） | §2 公式 `map_time(t0_us + N×1e6/fs)`；`reference_math.py` 独立 Fraction 复算 |
| `box_closure_cases.v1.json` | 6 个 100 ms 箱闭合/不可见/缺组件布尔例 | §2 闭合谓词 |
| `watermark_ledger_sequence.v1.json` | 9 步 ledger 状态序列（initial/duplicate/unchanged/rewound/advance/stale_visibility/new_segment/stale_segment/other_session） | §2 水位语义独立推演 |
| `baseline_golden.v1.json` | 3173/3079/3139/3106/3052、9×detector×code、7 模态、20 折与输入 sha256 | 任务书/`R/自动分段与分类对照.csv`/`D/评估/七组模态指标.csv` + A18 独立 matcher 逐折重算（非 A03 结果） |
| `support_golden.v1.json` | 600 N/+66.67 mm、55%/+10 pp、5 mm/s、84% 覆盖 | 任务书 §3.3 + A19 §3.7 公式独立复算；**尚未运行 A19** |
| `mdf_expected.v1.json` | app_legacy 窗口幂次/225 Hz 上限、三 profile 声明 | §2 MDF 口径；**A07 数值未运行** |

`counterexamples/causal/` 是 `causal` scope（未交付）的最小反例规格：
`future_tamper_case.v1.json`（篡改 as_of 后样本）、`label_shuffle_case.v1.json`（打乱身份/类别/路径）。
它们当前 `status_now=not_run`，不能在报告里记作通过；等 A08/A09/A16 交付后按同一输入重跑。

## 独立性与可复查

- 生成器：`experiments/A18/batch2_round1/build_expected.py`（`--write` 重建；不加参数是逐文件
  相等校验）。
- **不导入** `evaluation` / `datasets` / `smartmuscle`，**不调用** A03 `match_events`；
  历史期望的顶层数字来自任务书和历史汇总 CSV，不来自 A03 审计 JSON。
- `expected/baseline_golden.v1.json` 的 `inputs.*.sha256` 是 6 个只读输入文件的指纹；
  `BL-00` 每次运行重算 sha256，输入变化会让后续期望失效并显式失败。
- `tests/integration/a18_acceptance/` 的独立 matcher 只按任务书规则；A03 配对结果只在
  `BL-10` 作为被验收对象对账，不作为期望来源。
- 本目录所有期望都是**合成/保存预测复核**，不是重训、因果回放、端侧或独立实测。
