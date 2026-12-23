# configs/A09（模块版本 A09-B7-R5；配置版本 A09-CFG-B4-R1，参数未变）

`repetition_config.v1.json` 是 A09 连做拆分与统一计次的版本化参数：

| 参数 | 值 | 单位 | 来源 | 验证状态 |
|---|---:|---|---|---|
| `branch` | `deployment` | enum (`deployment`,`historical`) | 任务书 §2：部署分支需标定/极性、底部释放、方向往返；`historical` 仅供离线复算 | 在线必须 deployment |
| `min_subsegment_ms` | 500.0 | ms | `06_算法研究与复算/复算长段拆分.py`: `a+500 ≤ t < u ≤ b-500` | 保存预测复核：3079→3139、双边界 TP 3106 |
| `pending_window_ms` | 3000.0 | ms | 设计稿 T3 “秒级/跨次”，无冻结数值 | **example_not_frozen** |
| `evidence_interval_tolerance_ms` | 50.0 | ms | A09 示例：证据 interval 与 FLEX 间隙的匹配容差 | **example_not_frozen** |

读取：`from smartmuscle.repetitions import load_config; cfg = load_config()`；
测试 `test_public_api_and_schema.py::test_default_config_json_matches_baked_defaults`
对拍配置与 `RepetitionConfig()` 默认值。

A00 独占 `configs/runtime/`；本目录仅属 A09，不改运行组合。
