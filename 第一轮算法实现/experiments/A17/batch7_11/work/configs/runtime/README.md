# configs/runtime — A00 运行组合

此目录归 A00 独占，保存运行组合与调度占位，不含业务模块参数、阈值、标签
或模型权重。模块参数只能由各角色写入 `configs/Axx/`；A00 仅只读引用。

第二轮（2026-12-20，`A00-B1-R2`）已按 A01 contract `1.0.0` 冻结接口；
本目录的 `runtime.v1` 组合 schema 未改，A00 runtime envelope 已改用正式
`envelope_version` / `set_revision` 字段，详见 `docs/integration/freeze.md`。

## `bootstrap.json`

第一轮默认配置（`schema_version="runtime.v1"`, `profile="bootstrap"`）：空
任务、空注册表。它用于验证空配置能启动诊断；没有声明任何真实算法已接好。

`build_pipeline()` 不带参数时读取此文件。也可以把配置映射直接传给
`build_pipeline(mapping, modules)`，测试中使用这种形式插入临时任务。

## `runtime.v1` 结构

```json
{
  "schema_version": "runtime.v1",
  "profile": "bootstrap",
  "tasks": [
    {
      "name": "任务名（本文件内唯一）",
      "routes": [
        {
          "route_id": "路由名（本任务内唯一）",
          "requires": ["必需能力A", "必需能力B"],
          "optional": ["可选能力C"]
        }
      ]
    }
  ]
}
```

- 顶层、任务与路由的未知字段均会被 `ConfigError` 拒绝，避免拼写错误静默。
- 一条任务的 `routes` 是备选路线（OR）；每条路线的 `requires` 全部满足
  才可用，`optional` 缺失仅作为诊断警告。
- 第一轮能力名是 A00 临时的不透明角色限定字符串；A01 冻结正式
  `Capability` 后在此处替换并记录版本。
- 模块的实际加载由调用 `build_pipeline(config, modules)` 的装配者负责。
  所有传入模块须给 `ModuleSpec.source_path`（相对 E 的现有文件）、
  `evidence`、`timeout_ms`、`reset_scopes` 等元数据；A00 不自动扫描、不
  按设备数量调度。

## 版本与禁止事项

- 修改任何组合须在下一次交接与 `docs/integration/integration_log.md` 登记
  配置版本、摘要、命令、结果和回退点。
- 本目录不得写入其他角色的阈值、训练超参、标签或模型文件；不得充当
  `contracts/v1` 的替代品。
- 第一轮 `bootstrap.json` 的 SHA-256 记录在交接单和集成记录中，之后修改
  必须重新登记。

## 第 7 批返修第一轮候选配置（A00-B7-RETRY1-PREP-1，非可执行 runtime）

`no_scale_candidate.v1.json` 是 **候选装配声明**，独立 schema
`a00.candidate_assembly_config.v1`，不是 `runtime.v1`，**不能传给
`build_pipeline()`，也不是已接入的运行配置**。它由
`smartmuscle.pipeline.load_candidate_assembly_config()` /
`build_candidate_assembly()` 读取；返回的 `CandidateAssembly` 只读诊断，
`ready=false`、`dispatch_enabled=false`，没有 dispatch/process_stream API。

- 16 个候选节点、25 条 handoff、8 条缺失降级；未注册真实 ModuleBinding，未跑
  真实单场/百场/分块全链，未启用生产 takeover，未最终冻结，A19 未接。
- `candidate_only=true`、`final_freeze=false`、`production_takeover=false`、
  `a19_included=false`；这些 guardrail 改动会被 loader 拒绝。候选缺失和降级
  见配置 `nodes[].missing/degradation`、`degradation_paths` 与
  `docs/integration/batch7_retry1_a00_assembly_preparation.md`。
- `bootstrap.json` 仍是默认空配置（`build_pipeline()` 的 `state="empty"`）。
  候选配置不改变默认 runtime，也不代表任何模块已注册/任何全链已通过。

## 第 7 批第二阶段隔离装配（A00-B7-06-OFFLINE-1）

`no_scale_offline.v1.json` 是独立的显式离线配置（schema
`a00.offline_assembly_config.v1`），不是 `runtime.v1`，不影响默认 `bootstrap.json`
或 `build_pipeline()`。入口 `smartmuscle.pipeline.build_offline_assembly()` 注册
5 个真实 ModuleBinding（A02→A08→A09→A10→A11 部分链），只支持单会话、单边、
连续时钟或显式验证的正跳；`production_dispatch`, `production_takeover`,
`external_prompt_delivery`, `audio_output`, `app_write`, `a19_included` 均为
false。A14/A16 等节点在 `blocked_nodes` 中，未发提示/未更新参考。

本配置不能作为生产配置；旧候选 `no_scale_candidate.v1.json` 仍是 ready=false
的声明，空配置诊断和历史配置不变。证据见 `experiments/A00/batch7_06/` 与
`docs/integration/batch7_06_a00_offline_assembly.md`。
