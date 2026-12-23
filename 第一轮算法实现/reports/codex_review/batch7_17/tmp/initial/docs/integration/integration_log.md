# A00 集成记录

## A00-B1-R1 · 2026-12-20 · 第一批 A00 首轮

**状态：骨架可复测，等待 A01 实际契约。未冻结，无真实算法模块接入。**

### 配置与模型引用

| 类别 | 引用/路径 | 版本或摘要 | 说明 |
|---|---|---|---|
| 运行配置 | `configs/runtime/bootstrap.json` | `sha256 9ab407101f1a0accf8a4b64752c067ae47da283fa13cfe80d012553664f1c871` | `runtime.v1`，`profile=bootstrap`，`tasks=[]`，默认空注册表 |
| 包元数据 | `pyproject.toml` | `sha256 260db7867cdb6e488034db6db7d7dc867673c921a0a2af4ef69ebfde1f16acf8` | 运行依赖仅标准库；测试选项关闭 cache provider |
| 真实模型/权重/清单 | 无 | — | 本批未读取、未登记、未加载任何模型或权重；无训练/推理结果 |
| 上游真实模块 | 无 | — | 第一批只有 A00 骨架；所有可跑调用均来自 `tests/pipeline/fakes.py` 替身 |
| 公共契约 | 等待 A01 | 未冻结 | 本批仅在 `docs/integration/bootstrap.md` 写临时约定；未创建 `freeze.md` |

所有 A00 交付文件摘要见 `experiments/A00/batch1/file_manifest.sha256`
（该清单不把自身计入）。共享文件只写 A00 授权路径；`smartmuscle/core/`、
`contracts/v1/`、`configs/A01/` 等 A01 路径未改。

### 集成矩阵（当前证据级别：合成替身）

| 检查 | 输入/模式 | 期望 | 实测 | 证据 |
|---|---|---|---|---|
| 空配置启动诊断 | `{}` / `bootstrap.json`，空模块 | 构造成功；`state=empty`、`ok=true`、无任务 | 通过 | `test_bootstrap.py`、最小示例输出 |
| 必需/可选能力 | 有 activity、无 flex、无 imu；双任务 | count 可用且只报 flex 警告；posture 明确缺 imu，不连坐 count | 通过 | `test_diagnostics.py` |
| 缺模块依赖与依赖环 | 缺 raw.emg；两模块互需 | 缺项逐条列、独立任务可用；环节点具名并拒建 | 通过 | `test_diagnostics.py` |
| 注册来源/元数据 | 重名、坏 timeout、缺 reset、缺文件、测试标 real | 全部构造时拒绝 | 通过 | `test_diagnostics.py` |
| T1/T4 边界 | 同时注册 T1/T4 替身；T1 非法返回 T4 输出 | 流入口只调 T1；复查入口只调 T4；跨界输出抛错 | 通过 | `test_dispatch.py` |
| 依赖顺序与任务路由 | fast 需 slow，乱序注册 | slow→fast；无关模块不调；同能力多提供者不求和 | 通过 | `test_dispatch.py` |
| 去重/场次/断流/校时 | 重投、换 session、reset_stream、rollback | 重投不重调；换场 reset SESSION 范围；按源定向 reset；同段倒退拒绝 | 通过 | `test_dispatch.py` |
| 乱序到达控制面 | 先 avail=360 再 avail=250 | 两者均被接收；A00 记录 max=360 不回退；不把该值当 watermark | 通过（只限该语义） | `test_dispatch.py` |
| 来源顺序/无关源/副本 | 反注册、反 source 序、加 camera-99、重投 | 合成主事件 ID/输出不变，未额外调用；重复只一次 | 通过（替身） | `test_identity_and_order.py` |
| 修订替换与失效 | merged→left+right→final-left+final-right；重复/过期 | 旧叶 inactive；2 个最终有效叶；派生失效；重复/过期无副作用；新回放与从头回放相同；提示不增加 | 通过（替身 A09 通知） | `test_revision_replay.py` |
| as-of 参考隔离 | T4 A14 替身读取快照，随后模拟 A16 更新原对象 | A14 只见 revision 1 冻结副本；不能改只读映射；无 live reference 入口 | 通过（接口边界替身） | `test_reference_snapshot.py` |
| 100 ms 水位/闭合/补齐、真实算法链 | 未接入 | 需要 A02/A08/A09 真实交付 | **未运行** | 见交接单缺口 |

### 实际运行

从 E 执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/pipeline/ \
  -q --junitxml=experiments/A00/batch1/test_results.xml
```

- 退出码：0；`35 passed in 0.05s`（JUnit 记录 `tests=35, failures=0, errors=0,
  skipped=0`，timestamp 2026-12-20T12:38:56+08:00）。
- 测试日志：`experiments/A00/batch1/pytest.log`；机器可读：
  `experiments/A00/batch1/test_results.xml`。
- 最小示例：`PYTHONDONTWRITEBYTECODE=1 python3 -B
  experiments/A00/batch1/minimal_example.py`，退出码 0；输出保存
  `experiments/A00/batch1/minimal_example_output.txt`。
- 运行环境：macOS（Darwin 27.2.0 arm64），Python 3.13.9，pytest 8.4.2。
- 未写 `__pycache__`/`.pytest_cache`（测试运行后检查为空）。

### 接入顺序与下一步

1. A01 读取 `docs/integration/bootstrap.md`，交 `contracts/v1/INTERFACES.md`、
   `smartmuscle/core` 正式类型、Schema、正反例、测试与交接单。
2. A00 第二轮只读审核实际文件/字段/单位/时间/所有权与摘要，运行契约及本批
   回归；只在 A00 授权范围做适配，然后写 `docs/integration/freeze.md`。
3. 契约冻结前不启动 A02 以后真实模块接线；本批替身不得进入生产注册表。
4. 后续批次才做按测点/侧别/时间质量选证据、T2/T3、真实水位、模型清单、
   A17 端侧与 A19 可选插件；第七批再冻结无秤快照。

## A00-B1-R2 · 2026-12-20 · 第一批第二轮（A01 契约复核与冻结）

**状态：contract `1.0.0` 已按 A01 `A01-B1-R1` 实际交付复核并冻结，
冻结登记见 `docs/integration/freeze.md`。仍只有合成/替身证据，真实算法模块未接入。**

### 配置、契约与模型引用

| 类别 | 引用/路径 | 版本或摘要 | 说明 |
|---|---|---|---|
| 运行配置 | `configs/runtime/bootstrap.json` | 仍为 `sha256 9ab40710…4f1c871` | `runtime.v1` / `bootstrap` / `tasks=[]` 未变 |
| 公共契约 | `contracts/v1/INTERFACES.md` + `schema/contract.schema.json` + `schema/runtime_envelope.schema.json` | contract `1.0.0`；核心摘要见 freeze §2 | A01 `A01-B1-R1` 已冻结；A00 不改 |
| 契约证明 | `experiments/A01/file_manifest.sha256` | `sha256 b9015028…b0e5702`；64 文件 `OK` | A01 文件清单校验退出码 0 |
| 冻结登记 | `docs/integration/freeze.md` | `A00-FREEZE-B1-R2` | A01 文件摘要、A00 适配、角色/重置/版本/可选/环核对、实测证据 |
| 运行依赖 | `pyproject.toml` | `jsonschema>=4.18`；本机 4.25.0 | A01 core 验证器需要；无其他新增运行依赖 |
| 包/契约版本 | `smartmuscle` | `0.2.0.dev0`；`__contract_version__=1.0.0` | runtime envelope `envelope_version=1.0.0` |
| 模型/权重/训练 | 无 | — | 未读取、未加载、未训练；没有模型清单引用或推理结果 |
| 真实算法模块 | 无 | — | 仅 `tests/pipeline/fakes.py` 替身（`evidence=substitute`），未进入生产注册表 |

### 本轮适配与接口审查

- A01 复核答复六点已逐项读；接受其正式命名：envelope 的
  **`set_revision`（0 起）**，不与 A01 记录 `revision`（1 起）混用；
  envelope 新增必填 `envelope_version="1.0.0"`。
- A00 四个入口改为调用 A01 `validate_runtime_envelope`：`process_stream` 为
  T1，其余三个为 T4；`available_at_ms >= event_time_ms`、未知字段拒绝、
  `source_ids` 唯一、`payload` 必填等由唯一验证器裁决。失败包装为
  `InvalidEnvelopeError`，保留 `.codes`/`.violations`；失败不切换 session、
  不登记去重键、不调用 handler。
- `analyze_session` 接受完整正式 T4 envelope；保留的便捷映射只补允许的
  envelope 缺省元数据（最终仍通过 A01 验证），未知字段不放行。
  `finalize_set`/`recompute_repetition` 合成合法正式 T4 envelope；
  `recompute` 的 `available_at_ms=max(record.start_ms, A00 已见最大值)` 仅为
  满足时间序的调度合成值，不是证据/水位。
- `InvocationContext.set_revision` 承接组代数（旧 `.revision` 为兼容别名）；
  `reference_snapshot` 从普通 message 移除后递归冻结进上下文；T1/T4
  输出跨界校验保留；`latest_available_at_ms` 仍只诊断、不是 watermark。
- 逐角色核对输入/输出、状态所有者/重置、版本、可选通道、依赖环见
  `freeze.md` §4；未发现需交 A01 修正的字段冲突。A01
  `Capability` 的有效时间/质量/侧别选主来源仍未接入，当前保持字典序
  占位并明确未完成，不声称由契约冻结覆盖。

### 本轮实际运行与证据

| 检查 | 实际结果 | 证据（相对 E） |
|---|---|---|
| A01 manifest 复核 | 64 文件 `OK`，退出码 0 | `experiments/A00/batch2/a01_manifest_check.log` |
| A01 contract 测试 | **46 passed** in 0.26s，退出码 0 | `experiments/A00/batch2/a01_contract_pytest.log` |
| A00 pipeline 测试（35 旧更新 + 10 新集成） | **45 passed** in 0.11s，退出码 0 | `a00_pipeline_pytest.log`、`test_results_a00.xml` |
| 合并测试 | **91 passed**，0 failed、0 errors、0 skipped，0.32s，退出码 0 | `pytest_combined.log`、`test_results_combined.xml` |
| 契约/版本审计 | 30 record_type；58/58 合法记录；2/2 envelope；schema=builder；TIME_SCALES 一致 | `contract_audit.py`、`contract_audit.json` |
| 包导入 | `import_ok 0.2.0.dev0 1.0.0 30 runtime.v1`，退出码 0 | `package_import_check.txt` |
| 正式 envelope 最小示例 | A01 校验 true；空态诊断；首次 `no_handlers`、重投 `duplicate`；可用时间诊断 1260.0 | `minimal_example.py`、`minimal_example_output.txt` |

本轮无失败栈可报（0 失败）。`PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest
-p no:cacheprovider ...`，运行后无本项目新增的 `__pycache__`/`.pytest_cache`。
测试证据均从 E 可复跑；A01 原日志与 A00 batch1 历史证据保留不动，旧
`experiments/A00/batch1/file_manifest.sha256` 是上一轮历史，不再用于校验
本轮已变更的 A00 文件；本轮清单为 `experiments/A00/batch2/file_manifest.sha256`。

### 下一步

1. A00 冻结范围完成，可交给主控安排 A02/A03/A18 的第二批交付；A00 不自动
   启动其他角色。
2. A02 接入时用正式 envelope/A01 验证器；A00 须补真正的水位/闭合门与
   按来源质量选主路径，不能用 `latest_available_at_ms` 冒充 watermark。
3. 真实 A02+ 模块到达后逐批重跑 A01 契约 + A00 回归并追加本记录和交接；
   替身不计入真实联调。A18 独立验收仍未启动。

## A00-B2-I1 · 2026-12-20 · 第 2 批集成（A02 / A03 / A18）

**状态：本批可运行的本地交付已复核，全部实际回归通过；无阻塞性数值缺陷。
完整报告见 `docs/integration/batch2_integration.md`。**

### 版本、配置、输入与模型

| 项 | 版本/路径 | 摘要或核对结果 |
|---|---|---|
| A02 数据接入 | `A02-B2-R1`；`smartmuscle/acquisition/` | manifest 35 OK；`configs/A02/acquisition.json` sha256 `1359ec6a…76461` |
| A03 数据集/评估 | `A03-B2-R1`；`datasets/`、`evaluation/` | manifest 50 OK；`configs/A03/evaluation.json` sha256 `7a2cb008…e8b79` |
| A18 独立验收 | `A18-B2-R1` / `A18-RULES-B2-R1`；`tests/integration/a18_acceptance/` | manifest 51 OK；`configs/A18/acceptance_rules.v1.json` sha256 `66f8170e…29a2c0` |
| 已冻结契约 | contract 1.0.0 / `A00-FREEZE-B1-R2` | A01 manifest 64 OK；未改 `contracts/v1/`、`smartmuscle/core/` |
| A00 runtime 组合 | `configs/runtime/bootstrap.json` | 未改，`runtime.v1`、`tasks=[]`、sha256 `9ab40710…4f1c871`；未把未冻结签名写成运行路线 |
| 模型/权重/训练 | 无 | 无模型清单、特征版本、权重或重训引用；未读取模型文件 |
| 固定输入 | D 100 场 / R 自动分段 | 6 个只读输入 sha256 全与 A18 golden 一致；3173+100+9310+9+22211+7 行，详见 batch2 报告 §1.2 |

### 实际运行（从 E，退出码均为 0）

| 命令/检查 | 结果 |
|---|---|
| 全库 `pytest -p no:cacheprovider -q` | **264 passed**（14.74 s），0 failed/errors/skipped；`experiments/A00/batch3/pytest_all.log`、`test_results_all.xml` |
| A02 `tests/unit/A02/` | **60 passed**（7.66 s） |
| A03 `tests/unit/A03/` | **58 passed**（3.05 s） |
| A18 55 条入口/回归/性能预算 | **55 passed**（4.02 s） |
| A01+A00 前序回归 | **91 passed**（0.33 s） |
| A00 `experiments/A00/batch3/integration_audit.py` | `all_ok=true`；见下项与完整 JSON |
| A02 全量 `run_full_audit.py --out experiments/A00/batch3/a02_full_audit` | **all_ok=true**，100 场/450000 块/18000000+3600000+1800000 样本；100/100 三路对齐；105.88 s |
| A18 `run_acceptance(scopes=None)` 只读重跑 | 66 = **22 pass / 0 fail / 44 not_run**，defects=[]；与已发布 totals/scope_status 相同；`a18_acceptance_rerun.json` |
| A01/A02/A03/A18 manifest | 64/35/50/51 条全部 OK；`*_manifest_check.log` |

核对：CSV/log/replay 单场 SIM01 计数 180000/36000/18000，log==replay 逐值，
csv/log 最大差在 A02 半 LSB 内；全量 100 场 11 列 `n_over_tolerance=0`。
A03 LOSO：20 折、每折 95/5、总 train 1900/test 100、100 行各测试一次、
train/test 人员与行无交、fold0 `[2,22,42,62,82]`（与 A18 BL-07 一致）。
A03 保存预测审计 35/35、`retraining.performed=false`；主 BP
`Nref=3173/Npred=3139/双边界TP=3106/tail=33/jointTP=3052`，F1 精确分子
`6278/6312, 6212/6312, 6104/6312` 与 A18 BL-03/BL-04 逐位一致；A03/A18
matcher 在同一 500ms 含等号/500.001ms 尾例均 TP/tail 一致。

### 首个分歧与待返修人

- **无实跑测试失败/数值分歧**；A18 `defects.json=[]`。
- **非阻塞文档分歧（待返修人 A01）**：`contracts/v1/OBJECT_DICTIONARY.md:199`
  把 `rate` 英文写成 `Device seconds per session second`，与
  `INTERFACES.md §4.2`/`smartmuscle/core/timing.py` 的
  `session_ms=origin_ms+(device_us-origin_us)*rate/1000` 方向相反。
  最小复现与实测 `rate=1.0001 -> map_time(1_000_000)=1030.1 ms` 见
  `experiments/A00/batch3/integration_audit.json.rate_doc_conflict`；
  A00/A02 按公式/验证器优先级执行，需 A01 下一版修文字，不改冻结原件。
- **接口待办（非缺陷，待 A01+原 owner 下一版登记）**：A01 当前只冻结
  A02/A03/A18 入口名/职责，精确参数、返回 dataclass/schema、A18 函数名
  尚是各角色提案；本轮实际 import/调用/测试无冲突。A04–A17/A19 真实模块
  与其水位/模型/端侧/秤仍缺；A18 的 44 条 causal/integration/parity/support
  `not_run`，不计通过。A00 未自动启动任何角色。

### 下一步

1. A01 处理上述 `rate` 文档勘误并在下一契约版本决定是否登记 B2 接口形状。
2. A00 不将未冻结的 A02/A03 返回值直接伪装为 runtime 事件；后续接入
   A04+ 时按 owner/批次补实际适配、水位/模型引用和回归。
3. 本批独立/离线边界：无重训、因果实时、端侧、真实设备实测；不声称精密度/
   时延/覆盖率外推。完整证据索引见 `docs/integration/batch2_integration.md`。

## A00-B3-I1 · 2026-12-20 · 第 3 批集成（A04 / A05 / A08）

**状态：可运行交付全部实测通过，无阻塞性数值缺陷。完整报告见
`docs/integration/batch3_integration.md`。**

### 版本、配置、输入、模型引用

| 项 | 版本/路径 | 摘要/结果 |
|---|---|---|
| A04 校准/形变 | `A04-B3-R1`；`smartmuscle/calibration/` | config `A04-CFG-B3-R1`；manifest 45 OK；未改上游 |
| A05 EMG 质量 | `A05-B3-R1`；`smartmuscle/emg_quality/` | feature `a05_given_segment.v1.0.0` / `a05_causal_screen.v1.0.0`；config hashes 与 manifest 一致；manifest 173 OK |
| A08 活动检测 | `A08-B3-R1`；`smartmuscle/detection/` | 离线/因果两 profile；`models/A08/manifest.json` 294 卡 SHA 全过；配置 canonical SHA `aad788…` 对拍 |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2` | A01 文件未改；A04/A05/A08 均为本地清单/签名提案，未冒充冻结契约 |
| A00 依赖 | `pyproject.toml` | 新增显式运行依赖 `numpy>=2.0,<3`、`scikit-learn>=1.7,<1.8`、`joblib>=1.5,<1.6`；保留 `jsonschema>=4.18`；无模型/权重引用 |
| 运行配置 | `configs/runtime/bootstrap.json` | 未改，仍 `tasks=[]`；未把未冻结 A04/A05/A08 签名注册成 runtime event |
| 输入 | D 100 场、A03 manifest digest `9c440148…98e61` | A03 save-audited 6 输入 sha、3173 给定段/57 flag；A00 upstream snapshot 871 文件 OK；A04 A05 自带 manifest 全 OK；A08 无整体 file_manifest，由 A00 快照固定 |

### 必查项的实际结果

- **未标定降级**：A04 样例 02 `flex_gate.use_flex=true` → A08 `primary=emg_imu_flex`；
  样例 05 冲突 → `flex_gate=false (flex_polarity_conflict)`、A08
  `primary=emg_imu`、`allowed_modes=('imu','emg_imu')`，无 FLEX 模式；
  `route_paths(None)` 同样主路 `emg_imu`；`analyze_flex(05)` 为
  `unavailable` 且 features 全 null。释放分组 `bottom_release`(split=true,A09)、
  `top_hold`(false,A11)、`pending_release`(false)、low SNR unavailable。
- **09 原始肌电分支**：A02 `load_session(SIM01:curl,csv)` 的 EMG `filtered=False`,
  500 Hz, µV，给定段 `[35000,37444)` 1222 点直接进 A05 `RawRecording`；
  `assess_rep` p=`0.012124305782424044` 与 A05 `loso_predictions.csv` OOF
  逐值一致；A05 T1 命中仅 `emg.local.*`/`emg.cross_modal.*`，`rep.count`,
  `rep.status`, `pace.rhythm`, `video.rom`, `encoder.speed` 均不受影响。
- **80 ms 到包 / 100 ms 分箱**：真实 `SIM01:curl` 前5个 A02 `DecodedBlock`
  每包 40/8/4 样本=80 ms；A08 状态机每包新增箱数 `[0,1,1,1,1]`，箱
  `[0,100),[100,200),[200,300),[300,400)`，首箱 `available_at_ms=160.0`；
  第5包后 `watermark_ms=400.0`；没有把80ms包/末样本当100ms覆盖。
- **因果前缀不变性**：A05 14 个 T1 快照在 artifact/clean 两种未来后完全不变；
  A08 真实 LOSO-SIM01 留出场 480 箱重跑：480 条前缀消息哈希
  `98725a8d…fb7` 在 full/prefix/mutated 三路一致、此后缀确实改变、前缀概率与
  state vs offline 概率 max diff=0.0；offline model 被
  `offline_model_not_streamable` 拒绝。无未来回填。
- **模型清单**：A05 60 LOSO+3 research_full=63，model/card SHA 全部匹配，
  `streaming_eligible=false`、auto 须重训；A08 两 profile×147（140 LOSO+7 full）
  共294，model SHA/卡片链接/future及streaming标志全匹配；causal=true/false，
  offline=false/true，root `sha_validation={294,0}`；A05 config hashes、A08
  canonical config hash 与文件一致。

### 实际运行（从 E，退出码均 0）

| 检查 | 结果 | 证据（`experiments/A00/batch3_integration/`） |
|---|---|---|
| 全库 pytest | **414 passed** in 17.03s; 0 failed/error/skipped | `pytest_all.log`, `test_results_all.xml` |
| A04 / A05 / A08 | **74 / 25 / 51 passed** | `pytest_a04.log`,`pytest_a05.log`,`pytest_a08.log` 与对应 xml |
| 前序 A01/A00/A02/A03/A18 | **264 passed** in 14.84s | `pytest_prior.log`, `test_results_prior.xml` |
| A00 `integration_audit.py` | `all_ok=true`；六项检查全 true | `integration_audit.py`, `integration_audit.json` |
| A08 leakage 重跑（输出重定向A00） | exit 0；480前缀不变 | `a08_leakage_rerun.py`, `a08_leakage_rerun.log`, `a08_leakage_rerun/leakage_checks.json` |
| A04 样例/最小例 | 10/10；exit0 | `a04_verify_samples.log`, `a04_minimal_example.log` |
| manifests/snapshot | A04 45 OK、A05 173 OK；A00 snapshot 871 OK | `A04_manifest_check.log`, `A05_manifest_check.log`, `upstream_snapshot_b3*.log` |

### 首个分歧、待返修人、未运行项

- 实跑测试/数值 **无失败**；没有 A04/A05/A08 的失败栈。
- **A01 待修（沿用 batch2，未关闭）**：`OBJECT_DICTIONARY.md:199` `rate` 英文
  方向仍与 `INTERFACES.md §4.2`/core timing/A02 相反；最小复现仍在
  `experiments/A00/batch3/integration_audit.json.rate_doc_conflict`。
- **A01/A17 待决（非失败）**：A05 用 `a05.model_manifest.v1`、A08 用
  `a08.model_manifest.v1`，其 active-detector/给定段特征不能填 A01
  `model_manifest.mdf_profile` 的三种枚举；未冒充 contract 记录。需 A01
  决定下一版扩展/映射，A17 决定导出引用。A04/A05/A08 的具体函数签名/
  返回 shape 也未由 A01 冻结；A08 未交整体源码 file_manifest（A00 自建快照）。
- **未运行/不外推**：A05 自动段（缺 A09）/T1 群体AP/校准；A04 真实重戴、
  阈值、EMG谱形；A08 真实到达/在线延迟、A09真实计次、A10非目标门控、
  端侧 JS、真人/硬件实测。A04/A05/A08 尚无 A00 runtime `ModuleBinding` 注册
  （待接口冻结和T1/T4适配）；不把离线/合成结果当临床/端侧性能。

### 下一步

1. 主控可交 A18 做第3批独立复验；A00 不自动启动角色。
2. A01 修 rate 文档并决定本地模型清单/接口的下一版登记；A17/A09/A10 收到
   A05/A08 交付后接导出/自动段/门控。
3. A00 后续按冻结接口做 runtime 适配，T1 绝不能调用 `assess_rep` 的整段模型；
   新增依赖已登记。完整细节与路径在 `docs/integration/batch3_integration.md`。

## A00-B4-I1 · 2026-12-21 · 第 4 批集成（A09/A10/A11 + A05 自动段回测）

**状态：可运行交付全部实测通过；H01–H07 全通过；单场 raw-data 全链通过。
无阻塞数值/测试失败。** 完整报告 `docs/integration/batch4_integration.md`，
证据 `experiments/A00/batch4_integration/`，契约仍 `1.0.0`/`A00-FREEZE-B1-R2`。

### 版本、输入、命令（均从 E；`PYTHONDONTWRITEBYTECODE=1 python3 -B`，pytest 禁 cache）

| 项 | 实际值 |
|---|---|
| A09 | `A09-B4-R1` / `A09-CFG-B4-R1`；config sha `ee314a6b…06eb` |
| A10 | `A10-B4-R1` / `A10-CFG-B4-R1`；config sha `007d3474…19d8`（root manifest 对拍）；模型 105（auto 63=60 LOSO+3 full，given 42=40+2，均不可当部署） |
| A11 | `A11-B4-R1` / `A11-CFG-B4-R1`；config sha `dcdbadca…1d9f`；无模型 |
| A05-B4 | `A05-B4-R1`（实现仍 `A05-B3-R1`），auto config `50d466d1…e9f`；auto 60 LOSO+3 research_full 独立模型，`boundary_source=a09_auto`；given 旧 AP 不复用 |
| A00 | `0.2.0.dev0`；新增 A09 通知适配 3 测；`RevisionLedger` 接受 `set_revision`/`affected_ids`/空 creates/同id修订/迟到重拆 |
| 输入 | D 100 场/20 人/300 组/3173/57 flag；A03 manifest `9c440148…98e61`；A09 split check；A10 物化 3139 段 sha `a09d8df3…bcc0`；A08 保存候选 sha `97e17bea…13a6`；全批 681 文件 upstream snapshot OK |
| 模型/清单 | A05 given 63 + auto 63、A10 105 的 model/weights/card SHA/feature 全部匹配；A10 root family manifests 与 config sha OK；A10 given 42 张 A01 model_manifest 全 valid、auto 63 不伪造 A01 manifest。A09 无整体 file_manifest（A00 snapshot 补）。 |

| 执行 | 结果 | 证据（`experiments/A00/batch4_integration/`） |
|---|---|---|
| 全库 `pytest ... -q --junitxml=.../test_results_all.xml` | **625 passed** in 24.43 s；0 failed/error/skipped | `pytest_all.log`, `test_results_all.xml` |
| A09/A10/A11/A05 | **80 / 61 / 57 / 29 passed** | `pytest_a09/a10/a11/a05.log`+xml |
| 前序（A01/A00/A02/A03/A04/A08/A18+integration/regression/performance） | **398 passed** in 22.93 s | `pytest_prior.log`, `test_results_prior.xml` |
| `historical_h01_h07_audit.py` | H01–H07 **7/7 true** | `historical_h01_h07_audit.json` |
| `end_to_end_session_audit.py` | 7 阶段全 true | `end_to_end_session_audit.json` |
| `model_manifest_audit.py` | all_ok true | `model_manifest_audit.json` |
| `integration_audit.py` | all_ok true；`tests_partition_625=true` | `integration_audit.json` |

测试计数：进批原状 **622 passed**；A00 新增 3 条 `test_a09_notice_adapter.py`
后 **625 passed**；A09 80+A10 61+A11 57+A05 29+前序 398=625。A05 batch4
file_manifest 152 OK、A10 262 OK、A11 40 OK；A04/A01 等旧 manifest 仍 OK。
A05 batch3/A00 batch3 manifests 是历史快照，追加后不再当前有效。

### 必查项实测摘要

- **H01–H07**：H01 20/100/300/3173/57/450000/18M/3.6M/1.8M；H02 n_pred
  3079/startTP3079/doubleTP2995；H03 n_pred3139/startFN34/FP0/F1 .994613、
  doubleTP3106/FN67/FP33/F1 .984157；H04 B 3041、BP3052、joint F1
  .9670468948（6312）；H05 3106 段、非弯举2478段7.38418079ms、弯举628段
  37.42356688ms、整体13.45782357ms（24段>100ms全弯举）；H06 given 6D
  AP .9233640297(52/4/5)、9D .9387397842(52/3/5)、coverage1/reject0；H07
  6D L 66.72%、14D LR 73.34%、错1056/846、`history_bin256`不可部署。
- **A05-B4 自动段回测单列，非 H06/H07**：3139 自动段；primary 3106 双边界
  （56正/3050负，33 tail 不入主分母），6D AP .8688773540、9D .8783966287
  （det44/42、FP10/9、miss12/14、coverage1），sensitivity 3139 的 AP
  .8577775658/.8656143595；given_segment_ap_reused=false。
- **单场 raw-data 全链（SIM02:curl，sess-0bde…598）**：A02 原始 180000/36000×9/
  18000，filtered=false；A08 保存候选 29 main+30 flex → A09 historical 30叶、
  1 父拆2子（[252900,255400)/[255700,258700)，gap [255400,255700)），与
  A10 物化边界全等；A00 采用 A09 to_dict 1 通知 applied，30 active；
  A10 LOSO-SIM02 BP 30/30 `imu9_bp`→curl、与保存BP预测/confidence一致；
  A11 30/30 turn 与 H05 保存相同，选中孩子 turn253980 vs ref254028=48ms，
  两阶段半开无重叠/valid，但 30/30 pending vision_unavailable、四阶段false；
  A05 auto 9维 30/30 概率与存档逐值一致，29 clean+1 contaminated
  （[42000,44700) p .7844783421932657，参考flag set1:rep3）。
- **证据分开**：H02/H03=保存预测复核无重训；H04/H06/H07=原始波形重训LOSO；
  H05=保存预测选择+原始波形离线复算；A05-B4=另一份重训+历史自动边界；
  本轮未把 A08 causal_streaming/第3批480箱前缀纳入 H。A11 四阶段未验证。

### 首个分歧、待返修人、未运行

- **首个接口分歧，待返修人 A09**：`RecomputeNotice.to_a00_notice()` 实际不含
  `affected_ids/reason/revision_time_ms`（7 keys）；同id内容修订通知
  `replaces=[]/creates=[]` 时直接旧 A00 抛 `RevisionError`。A00 现已兼容
  `notice.to_dict()`（完整10 keys）并 applied。证据
  `a09_to_a00_notice_probe.json`。A09 应修方法/文档或明确用 `to_dict()`。
  A09 亦未交整体 `file_manifest.sha256`（低；A00 snapshot 681 条补）。
- **A00 已修**：旧 `RevisionLedger` 要求 creates 非空、拒绝 inactive 父与
  unknown affected；新增适配与 3 条真实 A09 序列测试（45→48 pipeline tests）。
  其它 A00/A01 既有 `rate` 文字未闭合、A01/A17 模型清单 schema 三枚举不适用
  A05/A10 活动检测 features（均非失败，待 owner 下一版）。
- **未运行/不可外推**：A13 真实视觉/A15 配对回执；A10 无IMU的 EMG_FLEX_WS
  部署备用（A07 未交、无权重）、A06；A11 真实 A13/ A04联调及完整四阶段
  精度（无独立标签）；A05 T1 群体AP/校准/真实因果流；端侧/真实设备/独立实测；
  A00 runtime 未注册 A09/A10/A11/A05 `ModuleBinding`。**A18 第4批独立验收待安排**。

## A00-B5-I1 · 2026-12-21 · 第 5 批集成（A06/A07/A12/A13 + A09/A10/A11 回接）

**状态：本轮新增范围检查全部通过；当前全库 959 passed / 1 failed，唯一失败
是 A18 的旧 B4 验收断言 `A18-B4-D01` 未刷新（A09-B5 已修，非业务回归）。
排除该条为 959 passed / 1 deselected，exit 0。** 完整报告
`docs/integration/batch5_integration.md`，证据
`experiments/A00/batch5_integration/`，契约仍 `1.0.0`/`A00-FREEZE-B1-R2`。

### 版本、输入、命令

| 项 | 实际值 |
|---|---|
| A06 | `A06-B5-R1` / `A06-CFG-B5-R1` / feature `A06-FEAT-B5-R1` / review `A06-REVIEW-B5-R1`；config sha `ff1dc787…5377` |
| A07 | `A07-B5-R1` / `A07-CFG-B5-R1`；config sha `da828784…9dec`；三 MDF `history_bin256`/`app_legacy`/`welch_v04` |
| A09 | `A09-B5-R1`（config 仍 `A09-CFG-B4-R1` 未改）；新增 A13 回接、source_key 修复、`to_a00_notice` 修复；90 tests |
| A10 | `A10-B5-R1` / `A10-CFG-B5-R1` / model 2.0.0；config sha `967ee359…dc3b`；root `manifest.v2.json` 126 模型；新 EMG_FLEX_WS 21（20 LOSO+1 full） |
| A11 | `A11-B5-R1` / `A11-CFG-B5-R1`；config sha `543ab4fa…7fe1`；A13 真 Trajectory 回接；68 tests |
| A12 | `A12-B5-R1` / `A12-CFG-B5-R1`；config sha `d115003d…2f42`；86 tests |
| A13 | `A13-B5-R1` / `A13-CFG-B5-R1`；config sha `f6d072ec…e7ca`；63 tests；合成关键点，无真实视频 |
| 输入 | D manifest digest `9c440148…98e61`；mdf_profiles sha `9299ade2…7f71`；A07 历史 3173/3173 5dp 复现有 source sha 对拍；A10 B5 新 weights 全非旧 105，旧 105 仍匹配 |
| 模型/清单 | A10 v2 root sha `6b736bdd…3bd7`, count126；deployment root sha `4f72d7b3…2323`；freeze `A10-FREEZE-B5-R1` 54 critical SHA OK；21 新卡 A01 valid；旧新 hash overlap=0。当前 file_manifest：A06 43/A07 47/A09 61/A10 batch5 343/A11 batch5 64/A12 41/A13 37 全 OK；A10/A11 顶层旧 manifest 是 B4 历史。A00 upstream snapshot 714 OK。 |
| 依赖 | 无新增直接依赖；仍然 jsonschema/numpy/scikit-learn/joblib；`vqf` 未安装 (`vqf_backend_unavailable`)；pandas 仅实验脚本。 |

| 执行 | 实际结果 | 证据（`experiments/A00/batch5_integration/`） |
|---|---|---|
| 全库原样 | **960 tests: 959 passed, 1 failed**, 30.75 s | `pytest_all.log`, `test_results_all.xml` |
| 全库去陈旧 A18 断言 | **959 passed, 1 deselected**, 29.77 s | `pytest_all_excluding_a18_stale.log/xml` |
| 7 角色 | A06 **73** / A07 **73** / A09 **90** / A10 **71** / A11 **68** / A12 **86** / A13 **63** = 524 passed | `pytest_a06…a13.log`, `test_results_a06…a13.xml` |
| 前序（去陈旧） | **435 passed** in27.92 s；524+435=959 | `pytest_prior_excluding_a18_stale.log` |
| 定向真实上游回接 | **55 passed** in0.50 s | `pytest_upstream_links.log`, `test_results_upstream_links.xml` |
| `three_mdf_timeaxis_range_audit.py` | all_ok true | `three_mdf_timeaxis_range_audit.json` |
| `real_upstream_chain_audit.py` | all_ok true（A13→A09→A10→A11、A07→A10、A06 review、A09→A00） | `real_upstream_chain_audit.json` |
| `model_manifest_audit.py` | all_ok true | `model_manifest_audit.json` |
| `integration_audit.py` | scope_checks_ok true；full_suite_ok false；all_ok false（因 A18 陈旧） | `integration_audit.json` |
| 上轮 H01–H07 | 重跑 `batch4/historical_h01_h07_audit.py` 仍 all_ok true，7/7 | `prior_h01_h07_rerun.log` |

### 必须复核的实际值

- **三种 MDF**：固定向量 8×3＝24 组逐字段全等，0 失配；80Hz/768 点 welch_v04
  `79.986515758` 而 history/app `80.078125`；255 点 welch/history
  `window_too_short`、app 可算 `78.125`；tiny welch `low_power` 而另两可算。
  `history_bin256` 对原 3173 行 3173/3173 匹配，最大差 5.0e-6 Hz；welch 与
  history 最大差 1.4123 Hz（不同定义，不要求相等）。
- **时间轴隔离**：A07 `phase_features`/`whole_session_features` 无 progress/template
  参数；官方 A12 样例经 process_emg→phase_features 逐字段复现；A12 投影后
  86 点 `time_ms` 10325…11175（10ms）及 values 不变，MDF `79.9863879724`
  不变，只加 progress `[0,50]` 与窗 progress；A13 37 帧 t_ms 0…1200 逐值
  保持输入原生时标。
- **行程统计**：A13 12 次合成弯举 total12/achieved9/below2/unknown1，
  judgeable11，achieved_rate=9/11=.8181818，coverage=11/12=.9166667，
  conservation_ok=true；加2 failed_attempt 不改分母；同 rep 重复两份只归并1
  （total仍12）；全遮挡 coverage0/rate null；空 total0、both null；
  `synthetic_checks.json` 28/28。
- **真实上游替换**：实际 A13 `extract_trajectory→visual_candidates`（37 帧合成
  弯举）→A09 visual ledger 1 事件/1 unit（two sources 含 arm-ring+video-cam-1）
  →A10 B5 实际保存 `curl`→A11 zero-axis extended 得 `axis_degenerate`，
  vision turn **600 ms**/confidence .95，二阶段 [0,600)/[600,1200)、pending、
  four_stage false、两 A01 phase valid。A07→A10 不显式传 provider 的实际
  diagnostic `a07_provider=smartmuscle.emg_features.whole_session_features`，
  输出 `lateral_raise/emg_flex_whole_session` conf .5746001342，model2.0.0。
  A06 review 1239/1184/55，0/20 折正增益、428 冲突 flag、0 override。
- **A09→A00 修复**：`to_a00_notice` 现含 affected_ids/set_revision/reason/
  revision_time_ms；同 id 修订经 build_pipeline.apply_revision(.to_a00_notice())
  两次 applied、单 active 叶。上轮 A18-B4-D01 缺陷已关闭但旧测试失效：
  `tests/unit/A18/test_batch4_acceptance.py:141` 仍要求 False。

### 首个分歧、待返修人与未完成

- **首个/唯一实际回归失败=待返修 A18**：`test_batch4_known_a09_notice_defect_minimal`
  断言旧 A09 `to_a00_notice_has_affected_ids is False`，A09-B5 实际 True；
  是 A18 的 batch4 验收数据/测试过期，不是业务回归。A18 需刷新
  `reports/acceptance/A18_batch4_round1/*` 与 `tests/integration/a18_acceptance/batch4.py`，
  刷新并关闭旧 defect `A18-B4-D01`。A00 未改 A18 文件；排除后 959 全过。
- **A06 VQF 依赖缺口**：vqf 未安装，`vqf_availability.available=false`；
  四元数姿态无真实 VQF 证据，仅 gravity_reference 可算（合成/开发测试的
  `IntegratingTestBackend` 是替身）；未联网/安装。
- **A13 a11_elbow 缺 break_before**：必须给 A11 完整 Trajectory/to_dict；否则
  break_metadata_present=false/vision_break_metadata_absent。不是本轮失败。
- A10 B5 no-IMU LOSO accuracy 66.8160%、MacroF1 .662298（n3125）；same-fold
  A07-on-plan control 73.0539%；外层 A08 boundary 未嵌套重训，端侧未运行。
  A13 synthetic_checks 是合成，不是实测摄像头；A12 阈值 many unfrozen；
  A11 完整四阶段无独立标签；A06 复判负增益不覆盖（0 override）。
- **未运行**：真实视频/关键点、真实设备、在线因果、端侧/A17、A14/A15/A16
  真实消费者、A06 VQF、A00 runtime `ModuleBinding` 注册；不得报独立实测/
  完整四阶段/端侧性能。A00 未改任何角色业务，只加本批证据/文档。

## A00-B6-I1 · 2026-12-21 · 第 6 批集成（A14/A15/A16 + A09 回接）

**状态：本轮新增范围检查全 true；全库原样 1235 tests / 1234 passed / 1 failed。
唯一失败是 A11-B5 测试仍 pin 旧 A09-B5-R1，而 A09-B6-R1 正常升版；不是业务
回归。排除该条 1234 passed / 1 deselected exit0。** 完整报告
`docs/integration/batch6_integration.md`，证据 `experiments/A00/batch6_integration/`。

### 版本、输入、命令

| 项 | 实际值 |
|---|---|
| A14 | `A14-B6-R1` / `A14-CFG-B6-R1`；config sha `d6ad2f02…cc3`；`assess_tempo`/`estimate_velocity_loss`/`review_moment` |
| A15 | `A15-B6-R1` / `A15-CFG-B6-R1`；config sha `b473bb03…d51`；`shoulder_arm_metrics`/`pair_bilateral`/`decompose_delays`/`CoordinationLedger` |
| A16 | `A16-B6-R2` / `A16-CFG-B6-R2`；config sha `a01aa629…3a`；第2轮真实 A14/A13/A15 适配器；116 tests |
| A09 回接 | `A09-B6-R1`（配置仍 `A09-CFG-B4-R1`）；`ingest_pairing_receipts` 接真实 A15 回执；新增 AlternatingRelation/receipt_results；94 tests |
| 输入/证据 | D digest `9c440148…98e61`；A16 round2_evidence (真实 A14/A13/A15/A16 模块)；A15 required 15/15；A09 batch6_a15 26/26；A14 minimal output；上一轮 H01–H07 重跑仍 7/7 |
| 依赖/模型 | 无新增直接依赖（仍 jsonschema/numpy/sklearn/joblib；A14/A15/A16 运行用 stdlib）。本轮无新模型。current manifests：A14 37 / A15 71 / A16 round2 52 / A09 69 全 OK；A00 upstream snapshot b6 **235** 文件 OK。A16 round1 manifest 是历史；A10/A11 B5 manifest 为其历史。 |

| 执行 | 实际结果 | 证据（`experiments/A00/batch6_integration/`） |
|---|---|---|
| 全库原样 | **1235 tests / 1234 passed / 1 failed**, 32.99 s | `pytest_all.log`, `test_results_all.xml` |
| 去陈旧 A11 pin | **1234 passed, 1 deselected**, 32.51 s | `pytest_all_excluding_a11_stale.log/xml` |
| 本批角色 | A14 **94** / A15 **50** / A16 **116** / A09 **94** = 354 passed | `pytest_a14…a09.log`、`test_results_a14…a09.xml` |
| 前序（去 stale） | **880 passed** in30.48 s；354+880=1234 | `pytest_prior_excluding_a11_stale.log` |
| `algorithm_inventory_audit.py` | 18/18 入口解析 | `algorithm_inventory.json` |
| `scenario_order_audit.py` | A/B 状态及写入顺序 checks true；A/B 均 not_run_scenario | `scenario_order_audit.json` |
| `integration_audit.py` | scope_checks_ok true；full_suite_ok false；all_ok false | `integration_audit.json` |
| 上轮 H01–H07 | 重跑仍 all_ok true 7/7 | `prior_h01_h07_rerun.log` |

### 复核结果

- **场景 A/B**：A 应有 01–14,16,17 共16项；B 全部18项。所有入口存在，
  但**没有端到端单场景（12次右弯举 / 10次双臂推肩）运行**：缺真实视频/
  校准/同步/到达/参考/阈值及 A00 runtime。没有 `reports/acceptance/A18_batch6*`，
  不得报场景或独立验收通过。
- **提示/参考写入顺序**：A00 重放 A16 round2 builder，和保存 JSON 全等。
  正常 cycle `get_reference`（rev1,n=3,v=.5）→`decide_feedback`（用该冻结
  snapshot，写1条feedback）→`update_reference`（rev2,n=4,v=.5）；旧 snapshot
  不变、之后读/复核不改 feedback log；suspected_merge 的 order 是
  `get_reference→decide_feedback→update_reference_skipped`、0 feedback/
  0 obs。**先读冻结参考→用旧参考仲裁写提示→后写参考更新**。
- **A09-A15 回接**：真实 A15 pair_bilateral→A09，19叶/10右+左缺#5→9个
  BilateralGroup、event_units10；成员边界/revision 保留、unpaired留痕；
  重放含逆序幂等；alternating 4叶 event_units4/2 relations 不折；
  15/15 required、26/26 A09回接 checks。
- **A16 R2 真上游适配**：A14 tempo 0.5→lowering_fast；A13 ROM短→rom_short、
  髋遮挡→pending/unavailable；A13 复核 Δ6°>MDC4→improvement、ROM缩假改善→
  not_confirmed、下一组无提示→maintenance；A15 left_started_later→
  bilateral_onset_lag。A16 116 passed（108→116）。
- **算法 01–18**：逐项入口/测试/已验证范围/待补输入在
  `algorithm_inventory.json` 与报告 §4；全部入口解析成功，18 项均为部分/
  合成或历史验证，**不是**18项已实机通过。
- **A14**：VL ±20%，near-zero ref→unavailable/null；四阶段 tempo 0目标不除零；
  10kg×0.3m→29.41995N·m，三峰300/500/700ms 单列、未标定→relative_lever。

### 首个分歧、待返修人、未完成

- **首个/唯一实际回归失败=待返修 A11**：`tests/unit/A11/test_a11_batch5_integration.py:83`
  （重复 :84）仍 `assert A09_VERSION == "A09-B5-R1"`；A09-B6 实际。A11需更新
  旧版本 pin 或改能力断言；A00 未改 A11。排除该条全库 1234 passed。
- **A15-B6-GAP-01（A09/A00，中，未修）**：A09 无 receipt 改配/撤回的原子
  supersede API；T4 新 pairing_version 在旧 ledger 会被 member_already_grouped
  拒；需 A09 下一版。**A15-B6-GAP-02（A00/A04/A09/A15，中）**：A09 leaf 无
  body_site/calibration/reference/clock 上下文，调用方须包装层。
- **A16/A14/A15 质量接口**：A14 tempo 无顶层 0–1 quality，A16 adapter 取
  metrics 最小正值；A13/A15 quality/coverage 由调用方提供；阈值/MDC 均
  example_not_frozen。A14/A15/A16/A09 未接 A00 runtime `ModuleBinding`。
- **未运行**：真实视频/关键点/摄像头、真实设备、同步时钟/校准/参考/负重、
  A06 官方 vqf、A11 完整四阶段独立标签、A07 T1、A10/A17 端侧、A14 真实编码器、
  A16 真实 MDC、A18 第6批独立验收。A01 rate/模型清单契约仍沿用待决。
- 上一轮 A18-B4-D01 closure probe 已通过；本轮唯一失败为 A11 版本 pin，
  **不可报全绿**，也不能把 A14/A15/A16 的合成接口通过当场景A/B实测通过。

## A00-B7-PREP-1 · 2026-12-21 · 第 7 批准备（无秤，不接 A19）

**状态：只完成准备材料与实测；A17 尚未交付，不能报 7A/7B/7C 或场景通过。
全库 1249 tests / 1248 passed / 1 failed（既有 A11-B5 pin A18-B6-D01）；排除该条
1248 passed /1 deselected。** 文档 `docs/integration/batch7_preparation.md`；
证据 `experiments/A00/batch7_prepare/`。

- 固定回放输入 `fixed_replay_input.v1.json` SHA `2de1a327…89d1`：A02 合成
  SMB1 block（crc16=55110, 370 bytes）；A08 55 箱三路数据 seed20261220
  （同 A08 minimal_example）；A07 filter parity 与 A10 whole-session 样例按
  路径+SHA 引用（A07 样例 136079 bytes / 固定向量）。
- Python 期望节点 `python_expected_outputs.v1.json`：A02 decode；A07 filter
  `app_legacy mdf=80.078125 Hz`；A07→A10 14 维值 (`rms=14.1421356237`,
  `mdf=79.9865157531`, 2 windows [1000,1256])；A10 full class
  `lateral_raise` conf `.5746001341702143` path `emg_flex_whole_session`；
  A08 causal 7 模式 50–54 箱 probabilities/active/candidate（emg_imu 1 个
  flushed [5000,5500)）；下游锚 A13→A09→A10→A11 与 A16 提示/参考顺序
  （场景A/B仍 not_run）。
- 源模型清单 `frozen_source_models.v1.json`：7 族、546 模型权重+546 卡
  SHA 全重算匹配、0 缺/失配；A10 FREEZE-B5 54/54 critical。分类：
  real_frozen_deployment_backup 21（A10 backup 2.0.0，1 full+20 LOSO）、
  real_causal_streaming 147（A08 causal 1.0.0，7 full+140 LOSO）、
  offline_lookahead 147（A08 offline baseline，+2/+4，禁 T1）、
  offline_research 231（A05 given/auto 126 + A10 given/auto 105）。
  A17 候选源=A10 full 1+A08 causal deployment_full 7；A05 无可导出端侧模型。
  测试夹具单独列出（tests 中 FixedProbabilityEstimator 等，不在 models/）。
- 契约/依赖 `contract_dependency_status.v1.json`：contract 1.0.0，INTERFACES
  SHA cb114e0f…4246、mdf_profiles 9299ade2…7f71；Python 3.13.9/numpy2.3.5/
  sklearn1.7.2/joblib1.5.2/jsonschema4.25.0/pytest8.4.2；Node v24.15.0 可用；
  无新增依赖；vqf unavailable；a19_included=false。
- 实测：新测试 `tests/pipeline/test_batch7_prepare.py` 4 passed；
  `verify_batch7_prepare.py --write` 13/13 checks true；全库 1249 tests/1248
  passed/1 failed（A11 pin，owner A11）；deselect 后 1248 passed/1 deselected。
- 已知偏差：A10 RandomForest `predict_proba` 同参两次 Python 可差 1 ULP
  （0.5746001341702143 vs .344）；比较规则离散全等、浮点 rtol1e-9/atol1e-12，
  **不得**要求概率 bitwise 或改 gold。无 A17 JS 实测；A19 不接；A18 batch7
  验收未出现；A00 runtime ModuleBinding 未注册。

## A00-B7-I1 · 2026-12-21 · 第 7 批集成（7C + 整体验收复核，无秤）

**状态：7C Node 提示/回退层可复测；整体验收未完成。** 全库原样 **1295 tests
/ 1294 passed / 1 failed**（唯一 fail = A11 旧 `A09-B5-R1` pin，A18-B6-D01，
owner A11；deselect 后 1294 passed）。A18 无 7C 验收，JS 全链缺 A09/A11/A16
reference；`full_no_scale_chain_complete=false`。完整报告
`docs/integration/batch7_integration.md`，证据 `experiments/A00/batch7_integration/`。

| 项 | 实测 |
|---|---|
| A17 三轮 | `A17-B7A-R1` → `A17-B7B-R1` → **`A17-B7C-R1`**；配置 7a/7b/7c SHA `269ab242…` / `fac7275d…` / `57f05cf3…`；A16 阈值来源 `A16-CFG-B6-R2` |
| 契约/依赖 | contract **1.0.0** / `A00-FREEZE-B1-R2`；Python 3.13.9, numpy2.3.5, sklearn1.7.2, joblib1.5.2, jsonschema4.25.0, pytest8.4.2；Node **v24.15.0**；无新增依赖；vqf 不可用；**A19 未接** |
| 输入/模型 | 固定输入 `2de1a327…89d1`；期望 `0bb338be…0a11`；源模型清单 `1e040131…4575`（546 weight+546 card 全匹配，21 真实部署备用/147 因果流/147 离线前瞻/231 离线研究）；bundle index `eda6dac6…c736` 8 真 +2 fixture；A05 无部署模型 |
| 输出/清单 | A17 7C manifest 137/137 OK；7A parity `2116790f…`、7B parity `9a0df138…`、7C parity `1475ae58…`、7C mode `77356b62…`；Python 去 stale `94f9f4e5…`；全量 baseline 见 `batch8_baseline_digest.v1.json` |
| Python | 全库 1295 /1294 passed /1 failed（36.93s）；deselect `test_real_a09_b5_events_a10_b5_class_and_a13_minimum_drive_a11_curl_route` 后 1294 passed /1 deselected（37.11s）；A17 单测 22 passed（2.03s） |
| Node | 全测 **65/65**；7A parity **86/86** max float diff 1.776e-15；7B raw SMB1→shadow candidate **29/29**, max diff0；7C prompt **23/23**; 7C mode **30/30** |
| 7B | 75 SMB1→75 accepted/75 boxes/1 candidate；ledgerWrites/countWrites/promptWrites/audioCalls 全 0；read_only true；watermark7500；JS 仅到 A08 candidate，A09/A11 是 Python-only |
| 7C | 14 fixed A16 decisions全字段 deep-equal、5 ledger/history、4 audio；`production_qualified_paths=[]`，生产 takeover fail-closed；testOnly 成功接管/回退、回退后 outlets 不再调用、旧会话可读、rollback from shadow closes、closed rollback throws、re-takeover 仍需 explicit |
| W 原 App | A17 审计的 5 studio 核心文件 SHA 与 7A 相同，all_unchanged=true；2 patch dry-run exit0 applied=false；未改 W |
| A18 | 7A 10/10 pass；7B 10 pass /0 fail/0 blocked/**1 not_run**，full_7b_complete=false（JS A09/A11/7C）；**无 A18_batch7_7c_round1**；整体独立验收未交 |

**首个/唯一实际回归失败=待返修 A11（高）**：
`tests/unit/A11/test_a11_batch5_integration.py:83-84` 仍 pin
`A09_VERSION=="A09-B5-R1"`，实得 `A09-B6-R1`；非业务回归，A00 未改 A11。
**整体验收第一阻塞=待 A17（高）**：7B-11 not_run，JS A09 ledger/revision、A11
phase、A16 ref/review/update 未移植，无 production takeover/W 接线；A18 7C
验收未交。**既有未完成**：A15-B6-GAP-01/02、A05 无冻结端侧模型、A06 vqf、
A11 四阶段独立标签、A16 真 MDC、A10/A17 真机、A00 runtime 仍开。

无秤范围：18/18 算法入口仍在；A19 未接（`a19_included=false`、
`scale_input_present=false`）；`no_scale_chain_audit.json` 明确
`full_no_scale_chain_complete=false`。7A/7B 旧 file_manifest 是历史快照，
后轮共享文件修改导致 8/7 条不再匹配；当前以 7C 的 137/137 为准，非篡改。
本轮未改其他角色业务代码，未联网/安装/服务，A00 runtime ModuleBinding 未注册。

## A00-B7-CLOSE-1 · 2026-12-21 · 第 7 批收尾（A18 复验后）

**结论：整体独立验收 `A18-B7-ALL-R1` = `blocked_not_all_passed`，
`overall_pass=false`；A00 不标记通过。** A18 官方 A17-01…04 = **2 pass / 0 fail
/ 2 blocked**：A17-02、A17-04 pass；A17-01、A17-03 blocked。报告
`docs/integration/batch7_closeout.md`；证据 `experiments/A00/batch7_closeout/`。

- A18 7A **10/10 pass**；7B **10 pass /0 fail/0 blocked/1 not_run**（7B-11 未运行）；
  7C **8 pass/0 fail/1 blocked/2 not_run**。7A/7B/7C parity 86/86、29/29、23/23，
  first_divergence=null；Node 65/65；7C mode 30/30；A18 全部 126 tests passed。
  这些只证明有限分层/影子/testOnly 范围；**不能填整体通过**。
- **先列返修人**：① **A11** `A18-B6-D01`：`tests/unit/A11/test_a11_batch5_integration.py:83-84`
  仍 pin `A09-B5-R1`（实得 A09-B6-R1），不是业务回归但使全库仍失败；
  ② **A17** `OVERALL-B7-JS-FULL-CHAIN`（A17-01）：JS A09 ledger/修订、A11 phases、
  A16 reference/review/update 未移植；③ **A17** `OVERALL-B7-A17-03`：<800ms /
  <20°候选、145°视觉候选过滤链无实现/测试证据；④ **A17**
  `OVERALL-B7-PRODUCTION-TAKEOVER`：`qualified_takeover_paths=[]`，仅 testOnly
  接管，不能当生产资格；⑤ carryover：A05 无端侧模型、A06 vqf、A15 GAP-01/02、
  A16 真 MDC、A00 runtime、A19 未接。
- A00 收尾再跑：**1316 tests / 1315 passed / 1 failed**（42.06 s）；deselect
  唯一 A11 旧 pin 后 **1315 passed /1 deselected**（40.21 s exit0）。
  `experiments/A18/batch7_overall/file_manifest.sha256` 161 条 `shasum -c` rc0。
  `closeout_audit.json` `all_checks_ok=true` 只表示 A18 判定被正确记录，**不是
  overall_pass**。
- **无秤快照实际路径**：`experiments/A00/batch7_integration/batch8_baseline_digest.v1.json`，
  SHA-256 **`1f96240e93dfbfd3643e86613a13ad9b8c0ea198a5036b4f23c59f7dff76168e`**；
  A18 `reports/acceptance/A18_batch7_overall_round1/batch8_baseline_reference.v1.json`
  `source_sha256` 同；A18 复核 21 路径，missing/mismatched 空、all_refs_ok=true。
  快照固定输入 `2de1a327…89d1`、Python 期望 `0bb338be…0a11`、源模型清单
  `1e040131…4575`、bundle index `eda6dac6…c736`（8 真+2 fixture）、7C manifest
  `9b36d1a3…04fc`。`a19_included=false`、`scale_input_present=false`。
- **仍禁用**：production takeover（`qualified_takeover_paths=[]`）、完整 JS
  A09/A11/A16 端到端、A17-03候选过滤、真实 audio/设备/浏览器/视频/时延、
  A05 端侧模型；`full_no_scale_chain_complete=false`。7A 推理、7B 影子候选、
  7C 提示/回退及 Python 18入口仅按已通过有限范围报告。快照是第八批比较基线，
  不是通过证书；不改 A18、A17 交付。

## A00-B7-RETRY1-PREP-1 · 2026-12-21 · 第 7 批返修第一轮 · A00 真实装配前期准备

**状态：只做准备，未正式集成/未跑真实链/未最终冻结。** 读 Codex
`reports/codex_review/batch7_01/返修指令.md` A00 段与 `第七批独立核验.md` P1/P4；
P1（缺真实装配）与 P4（A09/A15 T4 改配）均未在本轮关闭。报告
`docs/integration/batch7_retry1_a00_assembly_preparation.md`，证据
`experiments/A00/batch7_retry1_prepare/`。

- 新增 A00 候选入口 `smartmuscle/pipeline.build_candidate_assembly` /
  `load_candidate_assembly_config`（`candidate_assembly.py`）与
  `configs/runtime/no_scale_candidate.v1.json`：16 节点、25 handoff、8 降级；
  只读诊断 `ready=false`、`dispatch_enabled=false`、无 process_stream；
  40 个 Python 绑定可解析、2 个 JS 绑定只声明；`candidate_only=true`,
  `final_freeze=false`, `production_takeover=false`, `a19_included=false`。
- 保留空配置：默认 `build_pipeline().diagnostics().state=="empty"`；未改
  bootstrap 或 runtime.v1。候选 config 是独立 `a00.candidate_assembly_config.v1`，
  不可当可执行 runtime；guardrail 改生产/冻结布尔会被拒绝。
- 绑定图覆盖 A02→A04/A05/A06/A08→A09→A10/A11→A07/A14→A16→A00 revision，
  A13 视觉候选、A15 双边回执作为分支；逐项记录 missing/degradation。
  **未注册真实 ModuleBinding，未接真实数据，未跑按块/单场/百场。**
- 实测：candidate+bootstrap 24 passed（12 新测试+12 原 bootstrap，1.12 s）。
  `tests/pipeline` 全组 63 passed / **1 failed**（64）：已有
  `test_batch7_prepare` anchor 因 A16-B7FIX-R1 更新 round2 evidence（version
  `A16-B6-R2`→`A16-B7FIX-R1`，sha `8c98f55b…`→`3a70a297…`）而失败；**不是
  candidate 引入，未改旧 baseline/gold，仍待统一确认**。
- baseline `experiments/A00/batch7_integration/batch8_baseline_digest.v1.json`
  SHA 仍 `1f96240e93dfbfd3643e86613a13ad9b8c0ea198a5036b4f23c59f7dff76168e`，
  未改；旧快照/证据保留。本轮停止等待 **A09(P4/GAP-01/02)、A11(P6)、
  A16(P2/P3)、A17(S1–S4/7B/7C)** 统一确认；生产 takeover 不开放；A19 不接。

## A00-B7-RETRY1-FREEZE-1 · 2026-12-21 · 第 7 批返修第一轮有限冻结

**依据最新本地 `A18-B7-RETRY1-R1` 与 Codex 第七批反例：14 编号 = 11 pass /0 fail
/3 blocked；`overall_pass=false`、`overall_decision=not_passed_full_chain_still_blocked`。
只冻结 11 个独立通过项，不标记整体验收通过，不把当前结果当 A19 已通过联合基线。**
报告 `docs/integration/batch7_retry1_freeze.md`；机读
`experiments/A00/batch7_retry1_freeze/freeze_manifest.json`（SHA
`774d9e1705bf992d36c8cfde7ef5a6d688aa264a1d5bf315d9e6d019d1839e33`）。

- 冻结（仅限定范围）：**S1 S2 S3 S4 P2 P3 A17-02 A17-04 A16-02 A11-P6 A09-P4**。
  版本 A17-B7-ROUND2-R1 / A16-B7FIX-R1 / A11-B5-R1 / A09-B7-R1；配置 SHA
  A17 round2 `dd394bd8…`、A16 coaching `1869492b…`、A11 phase `543ab4fa…`、
  A09 repetition `ee314a6b…`。冻结证据全部 48 个 path SHA 已重算：0 missing/
  0 mismatch。整包冻结/manifest 记录每项旧/新输出、evidence、输入与版本。
- **未冻结/阻塞**：A17-01（窄 JS A09/A11/A16 端口是33项contract投影，不是
  同一输入完整链）、A17-03（三条合成边界可达 A09，但无 JS A13/视频/W 全链）、
  A00-04（candidate ready=false/dispatch=false，真实 ModuleBinding/单场/百场/
  按块未跑）。仍开：production takeover（qualified_paths=[]）、GAP-02（leaf
  上下文）、A11 upstream_snapshot 仍记 A09-B6（待刷新）、全库隔离
  **1362 passed/10 failed**（1 个 A00 旧anchor +9 个 A18 R1 旧快照，不是新
  功能回归但全库不全绿）、real device/A19 not_run。
- 修复前后摘要：S1 绕过 Set 阻断（test override code+输出0）；S2 重复 takeover
  ALREADY_ACTIVE→一次 rollback 回 shadow/calls0；S3 无标定→emg_imu sibling/
  boxes75/candidate1，负极性→-1/candidate0；S4 缺口 residual_box false/
  clock jump right1200；P2 load/time→not_comparable/null；P3 0.4rad vs 8°→
  pending metric_unit_mismatch；P6 A11 69 pass旧pin移除；P4 A09-B7
  replan event_units2/groups1旧组superseded。**无新的确定数值 first_divergence；
  但核心链 blocked，不能通过。**
- 旧快照保留未改：`batch8_baseline_digest` SHA `1f96240e…168e`、A18 R1 summary
  `98b267db…`/result `b9633124…`、A00 closeout audit `5099ce41…`、candidate
  prep `63c688bb…`。下一轮需查文件清单见冻结报告 §5（A00 candidate 与 A16
  旧anchor、A17 窄JS链、A18 旧快照9条、A09 GAP02/A11 snapshot 等）。
  未改其他角色/原 App/评审目录/旧快照；未联网/安装/Git；生产 takeover 关闭，A19 未接。

### A00-B7-RETRY1-FREEZE-1 · 22:24 源更新复核（冻结集不变）

`A18-B7-RETRY1-R1` 与 Codex 第七批反例文件 hash 未变（无新独立复验）。
新增上游仅 A17 自报 `A17-B7-ROUND3-R1`：`configs/A17/round3.config.json` SHA
`807081cb…5396`；`chain_parity_round3_result.json` SHA `01bbb0ae…f5b2`
自报单一 fixed 7B 流 JS 单链 18/18 first_divergence=null、Node86/86、pytest29；
`qualified_takeover_paths=[]`。**尚无 A18 复验；不计入冻结集**。
冻结仍 11 项；A17-01/A17-03/A00-04 仍 blocked；不整体通过、不是 A19 联合基线。
记录 `experiments/A00/batch7_retry1_freeze/round3_pending.json`；
下一轮 A18 先查 `deployment/cli/run_round3_chain.mjs`、
`deployment/src/phase_stage.mjs`、`configs/A17/round3.config.json` 与
`experiments/A17/round3/`。旧快照/原冻结 manifest 未改。

## A00-B7-06-OFFLINE-1 · 2026-12-22 · 第 7 批第二阶段隔离装配

**按 `reports/parallel06/a00.md`：完成显式离线单会话真实子链
A02→A08→A09→A10→A11（5 个 real ModuleBinding）。** 这不是整体验收/冻结；
A14/A16 等仍 blocked，未发提示；未开放生产 dispatch/takeover/音频/外发/App写/A19。
报告 `docs/integration/batch7_06_a00_offline_assembly.md`；证据
`experiments/A00/batch7_06/`。

- 新入口 `smartmuscle.pipeline.build_offline_assembly`（`offline_assembly.py`
  `29fd28d0…8a76`）+ `configs/runtime/no_scale_offline.v1.json`
  `d1351220…f55a` + `tests/pipeline/test_offline_assembly.py` `830fd973…dc7d`。
  旧 `candidate_assembly` 仍 ready=false/dispatch=false；默认 bootstrap 仍
  state=empty；旧快照未改。配置显式 `offline_only`, single_session,
  single_side_only, production_dispatch/takeover/A19/external_prompt/audio/app_write=false。
- 真实绑定顺序/版本（本轮实际）：A02-B2-R1 load_session →
  A08-B3-R1 causal emg_imu model/predict_offline（warmup50）→ A09-B7-R5
  RepetitionLedger → A10-B5-R1 classify_for_a11 → A11-B7-R1 turn candidates/
  resolve phases。`call_trace` 记录 actual_calls、输入输出、event/available 时间。
  并行版本已观察到 A09 B7-R5、A11 B7-R1、A16 B7FIX-R5，以后续重测为准。
- 实测：SIM02 curl 单场 **29 candidates→29 events/event_units，29/29 curl，
  A11 29 pending vision_unavailable，0 prompt**；按块 3600×100ms 同 29 events；
  百场 **3165 candidates→3165 events**（class counts curl659 etc；phase
  available2506/pending659），0 prompt，无异常。输入 digest 单场 `9c853364…3a55`、
  event snapshot `72107de8…ff5e`；100-session summary `1a0c41d4…a8d8`。
- **首个分歧**：chunk/offline candidate 的 id 命名空间不同
  (`a08-causal-emg_imu-0000` vs `a08:emg_imu:sess-…:c1`) → event id/phase rep_id
  不同；按 ordinal 归一的 events/phase 全等、classification 全等，无数值差异。
  不静默改写 id；需 A08/A09 约定 stable identity（owner A08/A09）。
- Guard：`validate_offline_clock` 只收连续或显式
  `verified_positive_jumps_ms` 的正跳，回拨/重叠/未知gap前拒；候选跨会话/混模式/
  同id异内容/重叠前拒，重复同id同内容只记 duplicate。A09 唯一计数。
  旧 pipeline revision/replay/reset/rollback/reference snapshot 测试仍跑通过。
- 测试：新 `tests/pipeline/test_offline_assembly.py` **6 passed**；`tests/pipeline`
  全组 **69 passed /1 failed**：旧 `test_batch7_prepare` A16 anchor（expected
  `A16-B6-R2` sha `8c98f55b…`，actual `A16-B7FIX-R5` `00f5df8b…`，仅 version/
  sha 两字段，其余相等）保留旧期望不改；忽略该文件后 66 passed。新 A16 anchor
  对照 `old_anchor_bypass_comparison.json`。未改旧 baseline、未跑共享全库。
- 未覆盖：A04/A05/A06/A13/A14/A15/A16/A17 全部 blocked；无真实视频/设备、
  无 A19。A16 不发提示/更新参考；无完整无秤链通过，不冻结。证据详见
  `run_summary.json`、`single_session_result.json`、`chunks_session_result.json`、
  `hundred_sessions_summary.json`、`chunk_comparison.json`、`call_trace`。

## A00-B7-07-REPAIR-1 · 2026-12-22 · 第 7 批定向返修（边界与证据）

依据 `reports/repair07/a00.md` / `resumea00.md`；4 项 A00 Spec 已最小修复，
仍仅 A02→A08→A09→A10→A11 离线部分链，无完整反馈/生产/A18/A19/冻结。
报告 `docs/integration/batch7_07_a00_boundary_repair.md`；证据 `experiments/A00/batch7_07/`。

- **命令/测试**（E，`PYTHONDONTWRITEBYTECODE=1`）：新
  `tests/pipeline/test_offline_assembly.py` **10 passed**；`tests/pipeline`
  **73 passed /1 failed**（唯一历史 `test_batch7_prepare` 旧 A16 anchor，未改旧期望）；
  忽略该文件 **70 passed**。修后 `reports/codex_review/batch7_07/verify.py`
  **exit0, 13/13 true**，A00.gap/grid/session/mag/config 与 control.normal/undeclared
  全 true，45/45 clock equal。修前 capture（review 的 `extended.json`）5 项 A00 false；
  本会话未本地重跑修前，来源限制已写入 `before_after_verify_summary.json`。
- **时钟**：`validate_offline_clock` 逐 step；100Hz `[0,10,110,111]` 的 1ms 短步长
  拒绝；真实入口对任何已验证正跳在 A02 后、A08/A09 前 `OfflineInputError
  (positive jump validated but segmented replay is not supported…)`，offline 与
  chunks 都会拒绝；不跨 gap 计数。连续/未声明/回拨/重叠与原 validator 对照保留。
- **来源/配置**：`validate_manifest_entry` 先对 `datasets.build_manifest()` 可信
  清单按 session_id 核对 subject/exercise/11 个源文件字段及文件存在；A02 alias
  必须等于 canonical `subject:exercise`。SIM02 源换 SIM01 ID 在 A02 前被拒（测试
  BombLedger 证明未建账）；`build_offline_assembly(mapping)` 与文件共用同一
  validator，拒绝 mixed/single_session_only=false/越界开关。
- **磁场**：`assess_magnetic_validity` 用轴标签+stream_id+finite+nonzero 数等证据
  （含 mag_sha256），无证据/全零不走 `imu9_bp`；零场改 `imu6_sp` 29，normal 仍
  `imu9_bp` 29；未改 A10/模型。
- **可见时间/源码**：A10 分类 items 与 A11 phase summary 均逐项带 source_ids 和
  `visible_time.status=unknown, available_at_ms=null`（明确上游无独立测量时间）；
  trace 的 A10/A11 改用 `input_event_time_range_ms` + `output_visible_at_ms=null`。
  不把 A09 时刻冒充后续实测；无修订/重置/已提示保留接入，不宣称覆盖。
- **新回放**：SIM02 单场 29 candidates/events、29 curl/imu9_bp、29 phase pending
  (`vision_unavailable`)、prompt[]；chunks 同 29、normalized events/phase/class
  相同、**max confidence delta 0.0**，首差仍是 A08 candidate_id 命名
  `a08-causal-emg_imu-0000` vs `a08:emg_imu:sess-…:c1`（29 个 event/rep id 不同，
  不静默改）；100 场 3165 candidates/events、3165 分类 items 全 available 且
  path imu9_bp、phase 2506 available/659 pending、prompt0。逐事件分类原值已存
  `hundred_sessions_classifications.json`。
- **旧 38 场**：review `compare.json` n_changed=38，aggregate/其他字段同、仅
  classification_sha 差；4 个 probe 样本 24/27/30 labels/status 同，最大
  confidence spread **2.22e-16**。旧交付无全 38 场 per-event 浮点，不承诺统一；
  新 schema 加 trace 使新 hash 与旧 38 不可直接比。详见 `review38_probe_audit.json`。
- **A11 并行变化**：开工 review phase tree `c622568b…4b64` → 交付
  `34c88c34…4fd6`，`resolver.py`/`types.py` 改、新增 `nextrep.py`，版本仍 A11-B7-R1；
  发现后重跑单场/按块/百场/tests/最终 verify（`a11_source_snapshot_compare.json`）。
- 改动：`offline_assembly.py` `5d3fe6d6…43c4`、`pipeline/__init__.py` `e30c2a75…aa15`、
  `test_offline_assembly.py` `c6e50619…d26c`；只 A00 范围；旧 baseline
  `1f96240e…168e`/旧快照未改。仍 blocked：A04/A05/A06/A13/A14/A15/A16/A17；
  A15 顺序、GAP-02 上下文、反馈修订/回滚/已发提示保留无覆盖；无整体验收/冻结。

## A00-B7-08-REPAIR-1 · 2026-12-22 · batch7_08 来源/局部磁场/物理时间补修

依据 `reports/repair08/a00.md`；三项 A00 Spec 已修并复测；仍仅 A02→A08→A09→A10→A11
离线部分链。报告 `docs/integration/batch7_08_a00_boundary_repair2.md`；D=`experiments/A00/batch7_08/`。

- **修前/修后**：`R/verify.py`、`boundaries.py`、`seq.mjs` 原样拷 D/live_review_script 后从 E
  运行（TMPDIR=D/tmp）；修前 exit1（A00 source/mag/origin 两 via 中5 false；control.normal true），
  修后 exit0 **16/16 true**（A00 6/6、control.normal true；matrix different 全0），
  旧 `batch7_07/verify.py` 修后 exit0；`--saved` 只读旧结果 exit1。
- **修复**：① `validate_manifest_entry` 对 canonical A03 manifest 比较实际的 resolved
  raw/device/replay/sessions_dir/data_root 路径并只用 canonical `session_source()` 加载；
  sessions_dir 换 SIM01 同名副本/other-source symlink 在 A02 前 `OfflineInputError`
  (resolved_source_paths)，normal/合法同源 symlink alias 仍通过，guard audit 证明
  A08/A09 未调用、无建账。② `assess_magnetic_validity(stream,start_ms,end_ms)` 镜像 A10
  `ceil(start/10):ceil(end/10)` 并用 t_session_ms 复核；逐动作窗口全部 finite 且每样本
  三轴 nonzero 才 `imu9_bp`；local-zero 35–40s 后两路均 29 events、`imu6_sp:2/imu9_bp:27`，
  首个 36–38.8s 为 SP，正常仍29 BP，未改 A10。③ `validate_channel_alignment` 核对
  共同零起点/coverage_right/last+dt/available_at/sample_count；IMU +40s 后两路均 A02 后
  A08 前拒绝（origin/coverage mismatch），不重零，不跨 gap。
- **测试**：新 `tests/pipeline/test_offline_assembly.py` **14 passed**；`tests/pipeline`
  **77 passed/1 failed**（历史 A16 anchor，未改旧值），忽略后 **74 passed**；未跑共享全库。
- **回放**：SIM02 单场29、chunks29，归一后 events/phase/classification items 全等，
  confidence 最大差0.0；raw 首差仍 events.snapshot[1].id (A08 candidate_id 命名)，29 个
  event/classification rep_id/phase rep_id 不同，ID 未改。百场100/3165 events/3165
  classification items，全 available/imu9_bp、alignment 全 valid、prompt0。
- **对上一轮**：labels/status/path/rep_id/source_ids/visible_time 差全0；event snapshot/
  prompt 全同；confidence 92 事件(39场)差 ≤**2.22e-16**（第一处 sess-05d… ordinal4），
  item 仅新增 `magnetic_evidence`；classification_sha 100 场因新增字段改变，不拿新 hash
  声称旧 38 场浮点同。reviewer 38 场/95条/max3.33e-16 作为核对而非重写。
- **A11 并行**：baseline phase tree `34c88c34…4fd6` → 交付 `f5ff11ae…e913f`，改
  nextrep.py/state.py/types.py；发现后重跑 verify/单场/chunks/百场/tests（14:05–14:07
  后），版本仍 A11-B7-R1。证据 `a11_source_snapshot_compare.json`。未改 A11。
- 变更：`offline_assembly.py` `85415325…2e02`、`pipeline/__init__.py` `76048222…4d2c`、
  `test_offline_assembly.py` `27c0a54e…2dc2`；旧 baseline `1f96240e…168e`/旧快照未改。
  仍 blocked：A04/A05/A06/A13/A14/A15/A16/A17；反馈/修订/重置/已提示保留/GAP-02/
  A15 顺序未接；无整体验收/冻结/D2/A18/A19/生产 takeover。
