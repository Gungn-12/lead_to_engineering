# 契约版本与不兼容变更策略

## 1. 当前冻结候选

| 项 | 值 |
|---|---|
| 契约族 | `smartmuscle-contract-v1` |
| 文件位置 | `contracts/v1/` |
| 当前 `schema_version` | `1.0.0`（精确字符串；每条记录必填） |
| `SUPPORTED_SCHEMA_VERSIONS` | `("1.0.0",)` |
| JSON Schema `$id` | `urn:smartmuscle:contract:v1:record`；运行信封为 `...:runtime-envelope` |
| JSON Schema 方言 | Draft 2020-12 |
| 适用范围 | 第一轮算法实现的公共数据/接口契约，不等同于产品发布版本 |

`1.0.0` 是 A01 第一批交付给 A00 复核的候选冻结版本。A00 只有在逐字段复核、运行
契约与回归测试并写入 `docs/integration/freeze.md` 后，才代表集成层面冻结。A01
不修改该文件。

`schema_version` 是记录线上的版本，不是角色交付版本，也不是模型/特征版本。
`revision` 是同一稳定 id 的记录修订号（从 1 起）；A00 运行时信封的
`set_revision` 是从 0 起的组/重放代数，两者不能互用。

## 2. 三类版本分开管理

| 版本 | 所有者 | 作用 |
|---|---|---|
| 契约/schema 版本 | A01，A00 冻结登记 | JSON 字段、单位、枚举、语义；`schema_version` 精确匹配 |
| 模型与特征版本 | A17 清单；A07/A10 提供特征定义 | `model_version`、`feature_version`、`mdf_profile`、`algorithm_version`，按精确值比较 |
| 记录修订号 | 各业务状态所有者（A09/A11/A16 等） | `revision` 从 1 递增；同 id 多修订时排序/冲突由 A01 验证 |
| 运行时 set 代数 | A00 | 信封 `set_revision` 从 0 起；不是记录 `revision` |

算法/模型版本不是 schema 版本。`check_model_compatibility` 只做显式字段相等比较，不选
“最新版本”作为回退。`mdf_profile` 的三个标识（`history_bin256`、`app_legacy`、
`welch_v04`）绝不互换，详见 `mdf_profiles.json` 和 INTERFACES.md。

## 3. 变更分类

### 3.1 补丁（无线上形状变化）

- 修正文档、描述、示例说明、错误消息，不改变合法输入集合或字段含义。
- `schema_version` 保持 `1.0.0`，不需要重新冻结记录形状；A01 更新交付摘要后由 A00
  在集成记录登记。
- 也不能借“补丁”放宽或收紧验证：那属于下面两类。

### 3.2 兼容的新增（minor，需显式评审）

只有同时满足以下条件才可作为 `1.1.0` 之类 minor：

- 只新增**可选**字段或新的可选记录类型；所有旧 1.0.0 记录仍通过新验证器。
- 字段不改变既有字段、单位、空值语义或默认行为；不得把缺省理解为新观测。
- 新验证器显式支持旧/新两个 `schema_version`；新版本数据写 `1.1.0`，旧记录保持
  `1.0.0` 不改写。
- 更新 `SUPPORTED_SCHEMA_VERSIONS`、Schema、对象字典、正反例、兼容性测试和变更记录，
  并由 A00 重新登记冻结摘要。

由于 v1 验证器对每条记录禁止未知字段（`additionalProperties:false`），旧版 1.0.0
验证器不会接受含新字段的 1.1.0 记录。因此“兼容新增”的承诺是**新验证器读旧数据**；
不认识新字段的旧读者必须升级或显式拒绝新版本，不得忽略未知字段后继续当 1.0.0 用。
这也意味着给枚举新增值会改变旧读者的封闭枚举解释，按兼容性评审严格处理；不能
仅因为它是字符串就默默放行。

### 3.3 不兼容变更（major，新目录）

以下任一即不兼容，必须进入 `contracts/v2/` 并声明 `schema_version: "2.0.0"`（或更高
major）；不得原地修改 `contracts/v1/` 的已冻结字段：

- 删除、重命名、合并字段或记录类型，改变必填/可空/默认值。
- 改变单位、坐标、时钟、时间区间端点的开闭，或改变字段的意义（例如把
  `available_at_ms` 用作接收时间/水位）。
- 改变枚举值的意义、移除枚举值，或让旧合法值变为非法。
- 改变引用目标、作用域语义、计数/替换/双侧汇总规则。
- 任何会让此前通过 v1 的记录不再通过，或让旧读者误读为同一含义的变化。

流程：

1. A01 提交变更提案：受影响 record_type、旧/新字段表、样例差异、不可兼容原因、
   迁移/适配假设和建议接受版本；不改 A00 文件。
2. A00 做集成影响评审（调度/配置/模型引用），相关角色确认，A18 独立复验；涉及
   模型/特征契约时同时核对 A07/A10/A17。
3. A01 新建 `contracts/v2/` 与 `smartmuscle/core` 的显式版本分支（或迁移适配器），
   保留 v1 文件与 v1 验证器；不得让 v1 静默接受 v2。
4. 新版本给出逐字段迁移/拒绝规则（明确无法映射的字段给不可用+原因，不造假值）。
5. 更新测试、样例、对象字典和交接版本；A00 在 `docs/integration/freeze.md` 记录
   新版本、文件摘要与实际通过证据，再通知下游切换。旧版本仍是默认直到主控决定。
6. A18 做跨版本对拍/拒绝测试；旧记录历史不得被重写成新语义。

## 4. 当前验证器的错误行为

- `validate_record`：未知/不同 `schema_version` 会被 JSON Schema `const` 拒绝（错误码
  `SCHEMA_CONST`）；不能靠 `from_json` 的 `expected_type` 绕过版本检查。
- `validate_records`：在当前集合内处理多修订、引用、替代树、时钟/覆盖与计数约束。
- `check_model_compatibility`：缺失字段 `MODEL_FIELD_MISSING`，不等值
  `MODEL_FIELD_MISMATCH`，并返回调用方应记录的 issues；调用方必须拒绝此路径，不能
  回退到另一 MDF 定义。
- Schema 文件与 `build_contract_schema()` 不一致会被测试立即发现；不可只改其中一边。

## 5. JavaScript 大整数时间戳

`unit`/`time` 的安全表示是契约的一部分：

- 会话时间 `*_ms` 是 JSON number（整数或有限小数），Schema 限制在
  `[0, 2^53-1]` 以便 JS `Number` 安全解析；不得传 NaN/Infinity。
- 设备时钟微秒字段名称以 `_us` 结尾，线上值为十进制字符串（例如
  `"9007199254740993"`，2^53+1），Schema 模式 `^(0|[1-9][0-9]*)$`。
  用 JS `BigInt` 或 Python `int` 解析；用 JS `Number` 会变成
  `9007199254740992`，属于数据损坏。
- 该规则适用于 `device_time_origin_us`, `grid_origin_device_us` 以及任何未来
  `*_us` 字段。不得把 `*_us` 转成数值后放进普通 JSON 信封；也不得为它编造
  “安全”的浮点近似。
- 测试 `test_javascript_reads_device_microseconds_as_bigint_string` 在本地 Node 中
  验证字符串类型与 BigInt 解析；无 Node 时只跳过该交叉语言用例，字符串/Schema
  断言仍执行。

## 6. 当前变更记录

| schema 版本 | 日期 | 状态 | 内容 |
|---|---|---|---|
| 1.0.0 | 2026-12-20 | A01 第一批候选冻结，待 A00 复核 | 30 个 record_type、独立运行信封、JSON Schema、验证/序列化/时间/水位辅助、MDF 与模型清单兼容规则、58 条合法 JSON 样例与 11 条拒绝样例 |

