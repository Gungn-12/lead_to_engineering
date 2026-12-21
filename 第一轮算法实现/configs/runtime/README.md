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
