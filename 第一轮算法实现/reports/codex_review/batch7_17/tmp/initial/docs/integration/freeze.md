# A00 第一轮第一批 · 公共契约冻结登记

| 项 | 值 |
|---|---|
| Freeze ID | `A00-FREEZE-B1-R2` |
| 冻结日期 | 2026-12-20（Asia/Shanghai） |
| 冻结状态 | **A00 已复核，contract 1.0.0 在第一轮第一批范围内冻结** |
| A01 交付 | `A01-B1-R1` / contract `1.0.0` |
| A00 交付 | `A00-B1-R2` / `smartmuscle 0.2.0.dev0` |
| 运行组合 schema | `runtime.v1`（A00 自有，不是 record schema） |
| 证据等级 | 合成契约样例 + 替身调度/控制面测试；不是 A18 独立验收、不是真实设备实测 |

> 本登记是 A00 接收 A01 第一批交付后的集成冻结记录。A01 的交接文件/文档
> 保留其交付时点的“待 A00 复核”状态措辞；A00 的实际复核结论以本文件为准。
> A00 未改 `contracts/v1/`、`smartmuscle/core/`、`tests/unit/A01/`、
> `experiments/A01/` 或 `reports/handoff/A01_交接报告.md` 的任何文件。

## 1. 冻结结论

A00 已读取 A01 的 `A00_REVIEW_RESPONSE.md`、`INTERFACES.md`、
`OBJECT_DICTIONARY.md`、`VERSIONING.md`、两个 Schema、核心实现、样例、测试、
manifest 与交接报告，核对字段/单位/所有者和最小适配点后，接受：

- **record 契约**：`schema_version` 精确为 `1.0.0`；30 个 `record_type`；
  58 条合法合成记录；11 条故意非法样例；单条 + 集合级验证；
- **独立 runtime envelope**：`envelope_version="1.0.0"`，不是 30 个
  `record_type` 之一；T1/T4 入口硬门、`set_revision`、`available_at_ms >=
  event_time_ms`、未知字段拒绝；
- **A00 公共接口名称**：`build_pipeline` + `Pipeline` 上
  `process_stream`、`analyze_session`、`finalize_set`、
  `recompute_repetition`；返回形态仍是 A00 的 `DispatchResult`。

A01 的复核答复第 7 节要求 A00：补 `jsonschema` 依赖、适配
`envelope_version` 与 `set_revision` 等最小差异、跑两套测试并登记本文件；
本轮均已完成。**未发现需要退回 A01 修正的阻塞性字段冲突。**
契约冻结不等于真实模块/算法/模型验收通过；真实 A02 以后交付仍待逐批接入。

## 2. 冻结文件与摘要

核心文件的 SHA-256（相对 E）：

| 文件 | SHA-256 |
|---|---|
| `contracts/v1/INTERFACES.md` | `cb114e0f801e0cdbc5b241fb6568e0f03cae5d51fb9e75dedf412103f3134246` |
| `contracts/v1/OBJECT_DICTIONARY.md` | `70e7e2c00eb708b19c7d0a8022bdaeb6fb9adb6d1aee69f26d3e0294f57d55f0` |
| `contracts/v1/VERSIONING.md` | `6eebacf1c0aa0fe587fcdd710fc421c0ac3a2b70150a9707b8fbbb61cfe51e9a` |
| `contracts/v1/A00_REVIEW_RESPONSE.md` | `d988115caa1130d2dc13c70949596c7d8cd7b30b7f04b16fac84d91665cb1293` |
| `contracts/v1/mdf_profiles.json` | `9299ade24c20f0b9581e20611191fe190412fd565b679a02de8c1c27342f7d71` |
| `contracts/v1/schema/contract.schema.json` | `7b1a0193db840fbb661ebdd15c849718cf2275054509f1c03fc8acb943b4d9cc` |
| `contracts/v1/schema/runtime_envelope.schema.json` | `57e818e344553e067045013fac1ad97b8a0b52ee50a62b9c3b4a09a3fb780166` |
| `smartmuscle/core/runtime.py` | `b2dc9337d8957bd11fbab574f4207ba3485c2579a2620df704d3a0a75dd094d0` |
| `tests/fixtures/contracts/valid_envelopes.json` | `b779a8e8cb6d146e12409baf48a18e17b2649f618d854579e19d2673f6d1b241` |
| `tests/unit/A01/test_runtime_envelope.py` | `c57e99234654b1305b86f84214299696009dd22a4271ffcba6932843ed662570` |
| `experiments/A01/file_manifest.sha256` | `b90150285e5007a487e5b4c3409dedf7b3953c2aff264c6bb2c85d731b0e5702` |
| `reports/handoff/A01_交接报告.md` | `2c60e46522b0de96707321c696f7e9e39660e4d9e303f3122427c199427b9a9c` |

A01 manifest 列出本轮交付的 **64** 个文件（含 core、Schema、样例、测试、
实验证据与交接）；核对命令（从 E）：

```bash
shasum -a 256 -c experiments/A01/file_manifest.sha256
```

实测退出码 0，64 行均 `OK`；完整输出见
`experiments/A00/batch2/a01_manifest_check.log`。**此 manifest 摘要 + 契约
`1.0.0` 的上述文件摘要是本冻结的可核对指纹。** 任一所列文件变更而使摘要
不符，本冻结失效，须按 A01 `VERSIONING.md` 重新评审/登记。

A00 本轮变更/新增文件清单和摘要见
`experiments/A00/batch2/file_manifest.sha256`（45 行；清单不计自身和对它的
校验日志）；`experiments/A00/batch2/a00_manifest_check.log` 保留
`shasum -a 256 -c` 的逐行 `OK` 结果。所有 A00 写入都在任务书授权路径，
未改 A01 范围。

## 3. A00 第二轮实际适配

改动只在 A00 范围：`pyproject.toml`、`smartmuscle/__init__.py`、
`smartmuscle/pipeline/`、`tests/pipeline/`、A00 文档/实验/交接。

1. **依赖**：`pyproject.toml` 运行依赖从 `[]` 改为
   `["jsonschema>=4.18"]`；本机 `jsonschema 4.25.0`，`smartmuscle.core`
   可导入。`smartmuscle.__version__ = "0.2.0.dev0"`，并暴露
   `__contract_version__ = "1.0.0"`。
2. **正式 envelope**：`process_stream(packet)` 只接受由 A01
   `validate_runtime_envelope(expected_time_scale="T1")` 验证通过的正式
   mapping；`analyze_session` 的完整 T4 envelope 也直接验证；
   `finalize_set`/`recompute_repetition` 由 A00 合成合法 T4 envelope 后验证。
   入口校验是派发前硬门。
3. **字段迁移**：`envelope_version="1.0.0"` 为必填；临时 `revision` 改名为
   `set_revision`（0 起组/重放代数），不再接受额外旧 `revision` 字段。
   记录 `revision`（1 起）与 runtime `set_revision` 分开；A01 的
   `revision_event` 与 A00 的 `apply_revision(notice)` 控制面通知分开
   （后者内部仍用 `revision` 作为组代数；不写成 A01 记录）。
4. **时间/单位**：`event_time_ms`、`available_at_ms` 为会话 ms；
   `available_at_ms >= event_time_ms` 由 A01 验证器强制；`source_ids` 必须是
   唯一字符串列表；`envelope_version`、`kind`、`time_scale`、`session_id`、
   `set_revision`、`dedupe_key`、`payload` 缺一不可；未知字段拒绝。
   设备 µs 字符串仍只在 A02/规范记录层，不混入 A00 envelope。
5. **A00 出口映射**：`InvocationContext.set_revision` 承接 envelope 的组代数
   （`.revision` 只作上一轮兼容别名）；`reference_snapshot` 仍从普通
   message 移到递归冻结的上下文中；`latest_available_at_ms` 仍只是 A00
   已见值诊断，不是 watermark。
6. **`analyze_session` 兼容入口**：除正式 T4 envelope 外，保留“只给允许
   envelope 字段 + 必填 `session_id`”的便捷映射；A00 只补缺省元数据
   （`envelope_version`、`kind`、`dedupe_key`、`time_scale`、缺省 ms、空
   `source_ids`/`payload`、当前组代数或 0），最终仍交 A01 验证；未知业务字段
   不再被放行。缺省时间只是调度元数据，不是新的观测/证据。
7. **最终 set/recompute 处理**：`finalize_set` 和 `recompute_repetition` 发出的
   envelope 均带 `envelope_version` 与 `set_revision`（取当前组代数）；
   `recompute_repetition` 的 `available_at_ms` 取
   `max(record.start_ms, A00 已见最大值)`，确保正式时间序成立；这些合成值
   不当作证据时间或水位。`recompute_repetition(rep_id, revision)` 的签名
   沿用任务书，`revision` 在此是组代数。
8. **错误**：A01 校验失败由 A00 包装成 `InvalidEnvelopeError`，保留
   `.codes`（`SCHEMA_*`、`AVAILABLE_BEFORE_EVENT`、
   `ENVELOPE_TIME_SCALE_MISMATCH` 等）与 `.violations`（A01 `Violation`）。
   校验失败发生在会话切换/去重登记前，不调用 handler。

## 4. 逐项接口检查（输入输出、重置、版本、可选通道、依赖环）

以下为**契约/接口层核对**，每行依据 A01 `INTERFACES.md` 的入口/所有权表与
A00 注册规则；未运行该角色真实算法。版本列统一遵循 contract `1.0.0`，表中
不重复写同一标注。

A01 §10 的入口速查列出 A00、A02–A19 共 19 个调用/实现角色（A01 自身的公开
入口在 `INTERFACES.md` §3 全文）；本表补上 A01 行，共覆盖 A00–A19 二十个角色。
`contract_audit.py` 对入口速查的 19 个角色名做了自动覆盖检查。

| 角色 | 输入 → 输出（或入口） | 重置/失效规则 | 可选通道 / 依赖环核对 |
|---|---|---|---|
| A00 | runtime envelope + ModuleBinding/runtime config → `DispatchResult`/诊断/修订只读视图/追加提示日志 | session/stream/clock_segment/revision 按注册 scope 定向；提示日志永不改写 | `optional_requires` 缺失只警告；必需能力缺项阻塞相关任务；必需能力环 → `RegistryCycleError` |
| A01 | JSON mapping → `ValidationResult`/Schema 校验/序列化/纯谓词；无业务状态 | 无状态、无需重置；集合验证拒绝血缘环 | `validate_record(s)` 检查引用/替换/范围；A00 入口调用 envelope 验证，未发现冲突 |
| A02 | 原始来源 → 原生 `SignalStream`、`ClockSegment`、映射/误差、`Gap`、`CoverageBoundary` | 新场次/新 clock/新 continuity 重新建立；旧段关闭、同段水位不倒退 | 按来源/通道可用性；缺必需源不造数据；覆盖右界按样本数公式 |
| A03 | 场次/折记录 → 折清单、匹配明细、分组/总体指标 | 离线评估，无在线状态/无运行时 reset | 不在 T1/T4 调度路径；训练折由 A03 定义，A00 不读取标签 |
| A04 | rest/trials/binding → `Calibration`、`FlexEvidence`、校准更新 | binding/佩戴改变或新校准；旧标定不沿用 | 标定缺失只阻塞相关路径；无可用证据时 unavailable+reason，不补零 |
| A05 | 原语 EMG/代表段 → 质量风险、概率、受影响指标 | 新质量修订；旧标记不改写；不删次 | 污染只暂停关联肌电解释；主计数独立保留；输入依赖缺失→缺项 |
| A06 | IMU 样本/状态/标定 → `Orientation`、姿态特征、复判证据 | 新绑定/标定/场次；姿态状态重建 | IMU 缺席只阻塞相关任务；复判证据为可选，不静默用假值 |
| A07 | 原生 500 Hz EMG/phase/quality → 包络、PSD、频带、趋势 | 重算随新 revision；MDF 版本/作用域精确 | 缺 phase/质量→ unavailable/pending+reason；三个 MDF profile 不可互换 |
| A08 | 连续流/状态 → 候选、概率、`CoverageBoundary`/路径 `watermark_ms` | 缺口/重启/换路/新 clock 新 continuity；旧签名关闭 | 路径水位为所需通道最小；可选通道缺失不靠虚构样本补；必需缺项→拒判 |
| A09 | 各路径候选/证据 → `Repetition`、替换树、`RevisionEvent`、`active_reps` | 拆分级联失效；旧父 countable=false；历史不重写 | 同源副本不重复计数；必须的候选路径缺失→pending/unavailable；由 A09 独占计数 |
| A10 | rep/signals/availability/models → 类别、概率、路径、冲突标志 | 新 revision/模型；旧类失效或重判 | 备用识别是可选路径；模型/特征版本精确，不取最新；依赖缺→该路径 blocked |
| A11 | rep/candidates/predicted_class/vision → 换向点、四阶段、边界误差/pending | 新 revision 重新定稿；待确认不提前决；T1/T4 边界保留 | 类别/视觉/形变是可选依据；缺证据→ pending/unknown；不在 A10 定类前越权定稿 |
| A12 | native/quality/delays/valid_reps → 起点误差、同进度双向映射、投影 | 新 revision 重算；投影不反向改原生特征 | 无 IMU 备用路径是可选；特征版本明确；无证据不生成假对齐 |
| A13 | 视频帧/view/side/target/rep → 轨迹、独立候选、ROM 达标 | 无关状态在 A00；新 revision 失效达标记 | 遮挡/缺帧→ unavailable+reason；候选只交 A09，不自行改计数 |
| A14 | rep/goal/reference_snapshot/trajectory/phases → 节奏偏差、VL、力矩区间 | 只读；只接受当次 as_of 冻结快照；不反写当前参考 | 缺轨迹/负载/相位→ unavailable 原因；不得读取之后的当前参考 |
| A15 | 分侧/同侧臂、pair、limits → 关系指标、双侧配对、空配/歧义/差值 | 关系回执仅补归属/新 revision，不重新触发检测 | 第二侧缺失→ unpaired/空配原因，不双计、不补造；由 A09 管归属 |
| A16 | context/as_of/evidence/history → `ReferenceSnapshot`、至多一条 `Feedback`、更新 | 参考按 as_of 冻结；反馈只追加；旧提示不改写 | 证据缺失→ pending/unavailable；A14 后仲裁更新，A00 无删除提示接口 |
| A17 | model/manifest/block/set → bundle、`loadModel`、`processBlock`、`finalizeSet` | `finalizeSet` 只作用当前 set；版本/摘要不符即拒绝 | 模型特征/MDF/作用域精确匹配，无匹配路径禁用或影子；JS 本轮未接 |
| A18 | 冻结 manifest/契约/fixtures/资料 → 独立验收/消融证据与缺陷复现 | 无运行时自己的状态；不改业务代码 | 按范围独立取数；本轮未启动，不能以 A00 自测替代 A18 |
| A19 | measurement/support/spec → 独立测量、支撑窗、Metric 关联（无 rep） | 只读关联；仅在第七批无秤冻结后挂载；关闭不改主结果 | 无秤/缺角→ unavailable+reason；不得反向触发动作/拆分/提示 |

### 4.1 逐类结论

- **输入/输出与公共入口**：A01 明确接受 A00 四个公开方法与
  `DispatchResult` 形态；A01 的 30 个 record_type、公共验证/序列化/时间谓词
  与各角色入口表齐全。A00 不解析 `payload` 内部；真实模块返回的业务记录须由
  其 owner 生成并通过 A01 `validate_record(s)`。未发现字段/所有权冲突。
- **版本**：record `schema_version` 与 runtime `envelope_version` 都是
  `1.0.0` 但作用域不同；A00 `runtime.v1` 是运行组合的独立 schema；`set_revision`
  从 0 起，A01 记录 `revision` 从 1 起；包交付版本为 A00 `0.2.0.dev0` /
  A01 `A01-B1-R1`。三套版本未混用。
- **状态所有权/重置**：A09 独占计数与替换树、A10 类别、A11 阶段、A16 参考/
  提示、A08 路径水位、A02 原始流/时钟、A01 契约无状态；A00 仅控制面状态。
  A00 会话/来源/时钟段/修订 reset 与 A01 §5.3 一致；被验证拒绝的 envelope
  不切换会话；提示日志只追加。`SET` reset 仍仅保留词表，自动路径未实现
  （不冒充完成）。
- **可选通道**：A00 对 `optional_requires` 缺失只给 warning、不阻塞可用
  route；`requires` 缺失逐项列依赖并只阻塞相关任务。A01
  `Capability.status/valid_to_ms/min_quality` 的正式选主来源尚待后续真正
  接入；当前仍是确定性字典序占位，本轮未把它声称为完成。
- **依赖环**：A00 对 `ModuleSpec.requires` 的必需能力提供者建立依赖并
  拓扑排序，环被 `RegistryCycleError` 拒绝（已有替身测试）；A01 对替换树/
  双侧/引用环返回稳定错误码（A01 测试覆盖）。两层环不是同一概念，均未
  发现冲突。

## 5. 实际测试与复测证据

所有命令从 E 执行；`PYTHONDONTWRITEBYTECODE=1`、`python3 -B` 与
`-p no:cacheprovider`，运行后检查无 `__pycache__`/`.pyc`/`.pytest_cache`。

| 检查 | 命令（简） | 实际结果 | 退出码 | 证据 |
|---|---|---|---:|---|
| A01 manifest | `shasum -a 256 -c experiments/A01/file_manifest.sha256` | 64 个文件 `OK` | 0 | `experiments/A00/batch2/a01_manifest_check.log` |
| A01 契约测试 | `python3 -B -m pytest -p no:cacheprovider tests/unit/A01/ -q` | **46 passed** in 0.26s | 0 | `experiments/A00/batch2/a01_contract_pytest.log` |
| A00 替身调度回归 | 同上，`tests/pipeline/` | **45 passed** in 0.11s | 0 | `a00_pipeline_pytest.log`、`test_results_a00.xml` |
| 合并回归 | 同上，`tests/unit/A01/ tests/pipeline/` | **91 passed**，0 failed/0 skipped in 0.32s | 0 | `pytest_combined.log`、`test_results_combined.xml` |
| 契约/版本审计 | `python3 -B experiments/A00/batch2/contract_audit.py` | 30 record_type；58/58 合法记录通过；2/2 envelope 通过；schema 与 builder 相等；TIME_SCALES 一致 | 0 | `contract_audit.json` |
| 导入/依赖 | `python3 -B -c 'import smartmuscle, smartmuscle.core, smartmuscle.pipeline; ...'` | `import_ok 0.2.0.dev0 1.0.0 30 runtime.v1` | 0 | `package_import_check.txt` |
| 最小运行 | `python3 -B experiments/A00/batch2/minimal_example.py` | A01 envelope 校验 true；诊断 `state=empty,ok=true`；首次 `no_handlers`；重投 `duplicate`；`latest_available_at_ms=1260.0` | 0 | `minimal_example_output.txt` |

JUnit 汇总：`tests=91, failures=0, errors=0, skipped=0`（combined，timestamp
`2026-12-20T12:54:45.629001+08:00`）；A00 子集 `tests=45, failures=0, errors=0,
skipped=0`。A01 原自己的 46 条与 A00 更新后的 45 条均无失败；无失败栈可报
（0 失败）。新增的关键行：

- `tests/pipeline/test_contract_integration.py`：A01 的两条 valid envelope
  经 A00 `process_stream`/`analyze_session` 可进入合法模块；A00 合成的
  analyze/finalize/recompute envelope 经 A01 验证通过并带
  `envelope_version`/`set_revision`；7 个非法变体（缺版本、旧 `revision`、
  时间倒序、负 `set_revision`、错尺度、未知字段、坏 payload）在 handler 前
  抛 `InvalidEnvelopeError`，且 `.codes` 含对应稳定码。
- 既有 35 条 A00 控制面测试（更新 envelope fixture 后）：空诊断、缺必需/
  可选能力、依赖环、T1/T4 边界、去重、session/reset、修订失效与从最终叶
  回放、as-of 快照仍全部通过。 
- **数据来源/划分/模型**：只使用 A01 合成 fixtures 与 `tests/pipeline/fakes.py`
  替身；无真实样本、无训练/测试划分、无模型/阈值/端侧或独立实测。不得报告
  真实精度/覆盖率/时延或将合成样例当独立实测。

未运行项：A18 独立验收；真实 A02 以后模块接入；真实 100 ms 水位/覆盖闭合；
A09 真实拆分/计数；A10/A11 真实判类/分相；模型、JS/端侧与 A19。上述仍未
验证，需各自 batch 的 owner 实现并由 A18 独立复验。

## 6. 接收条件与变更规则

- 本冻结仅覆盖 **A01 contract 1.0.0 的公共类型/校验/序列化/Schema/
  envelope** 与 A00 第一轮第二轮的调度适配，不覆盖真实算法实现或效果；
- 运行者必须保持 A01 manifest 与 §2 核心摘要一致，且通过 §5 命令；
- 任何不兼容变更按 A01 `VERSIONING.md` 进 `contracts/v2/`，A00 重新评审、
  更新冻结文件名/日期/摘要并通知下游，不得原地改本版本；
- 任何新真实模块接入须在 A00 的 `docs/integration/integration_log.md`
  登记版本/配置/模型引用/摘要，先替换 test substitute 再重测；
- 下一批可进入 A02/A03/A18 的独立交付准备；A00 不自动启动任何 Agent。
