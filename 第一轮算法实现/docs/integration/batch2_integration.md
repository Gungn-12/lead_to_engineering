# A00 第一批 · 第 2 批集成记录（A02 / A03 / A18）

| 项 | 值 |
|---|---|
| 集成标识 | `A00-B2-I1` |
| 日期 | 2026-12-20（Asia/Shanghai） |
| 状态 | **可集成的本地交付已复核；可执行范围全通过，保留非阻塞文档/接口待办** |
| 契约 | contract `1.0.0` / `A00-FREEZE-B1-R2`（本批未改冻结文件） |
| A02 | `A02-B2-R1` |
| A03 | `A03-B2-R1`（`datasets` 与 `evaluation` 同版本） |
| A18 | `A18-B2-R1` / 规则 `A18-RULES-B2-R1` |
| A00 | 包 `0.2.0.dev0`；第一批第二轮记录 `A00-B1-R2`；本集成 ID `A00-B2-I1` |
| 证据等级 | 合成测试 + 本地真实保存数据离线复核；**无重训、无因果实时回放、无端侧、无独立设备实测** |

本报告是 A00 对 A02/A03/A18 实际交付的集成复核，不代替 A18 的独立验收
（A18 自己的 `reports/acceptance/A18_batch2_round1/` 仍是独立证据），也不修改
任何上游业务代码。A00 本轮只写授权路径（本报告、`integration_log.md`、
`reports/handoff/A00_交接报告.md`、`experiments/A00/batch3/`、`README.md`）。

## 1. 结论与版本边界

- **可运行部分通过**：从 E 跑全库 pytest **264 passed / 0 failed / 0 errors /
  0 skipped，exit 0**。分角色：A02 60、A03 58、A18 55、A01+A00 前序 91。
- **A18 重新验收（A00 只读重跑）**：66 checks = **22 pass / 0 fail / 0 blocked /
  44 not_run**，defects=`[]`，exit_code=0；`contracts` 10/10、`baseline`
  12/12 通过。44 条 causal/integration/parity/support **都是未运行，不算通过**。
- **核对条目**：三种来源（CSV/log/replay）、20 折人员隔离、双边界配对与
  历史保存预测都由 A00 自己的 `integration_audit.py` 复核通过；完整 100 场
  A02 全量审计重跑 `all_ok=true`（见 §4）。
- **唯一发现的上游口径问题**是 A01 `OBJECT_DICTIONARY.md` 对 `rate` 的英文
  文字方向与 `INTERFACES.md`/`smartmuscle.core.timing`/A02 实现相反（非阻塞
  文档，详见 §5，待返修人 **A01**）。A02/A03/A18 的数值/文件/测试未发现
  可复现失败；无 A18 缺陷单。
- **接口冻结边角**：A01 只冻结了 A02/A03/A18 的入口名称/职责，未冻结其
  具体参数、返回对象、错误类型和函数名（A18 函数名为本轮假设）。本轮实际
  调用可用，无 A01 已冻结字段冲突；建议 A01 下一版契约收敛（见 §5，待办）。
- **仍未接入 A00 runtime**：`configs/runtime/bootstrap.json` 保持空任务；
  本批交付是离线数据/评估/验收接口，不伪造 T1/T4 业务事件适配器。A00
  没有把未冻结的返回对象写成运行事件。真实 A04 以后模块、真实水位/模型/
  端侧/秤仍未交付。

### 1.1 本轮上游文件及配置（只读）

| 角色 | 版本 | 主要文件/配置 | 配置 SHA-256 | manifest |
|---|---|---|---|---|
| A02 | `A02-B2-R1` | `smartmuscle/acquisition/`、`configs/A02/acquisition.json` | `1359ec6a55865198a6e92b78696eabd451e0ff55d3d1aacac4eec06ad0c76461` | `experiments/A02/batch2/file_manifest.sha256`（35 条 OK） |
| A03 | `A03-B2-R1` | `datasets/`、`evaluation/`、`configs/A03/evaluation.json` | `7a2cb008abb8920ca2596ef2f8d87477649addf1738689a85ffda0cc9ebe8b79` | `experiments/A03/batch2/file_manifest.sha256`（50 条 OK） |
| A18 | `A18-B2-R1` / `A18-RULES-B2-R1` | `tests/integration/a18_acceptance/`、`configs/A18/acceptance_rules.v1.json` | `66f8170e6855fb1376678528bcf082da03d03259ff4167adbc8496eb1029a2c0` | `experiments/A18/batch2_round1/file_manifest.sha256`（51 条 OK） |
| A01 | `A01-B1-R1` / contract `1.0.0` | `contracts/v1/`、`smartmuscle/core/` | 见 `docs/integration/freeze.md` | `experiments/A01/file_manifest.sha256`（64 条 OK） |

A00 对四个 manifest 的只读核对均退出 0：
`experiments/A00/batch3/{A01,A02,A03,A18}_manifest_check.log`。
`configs/runtime/bootstrap.json` 仍为 `runtime.v1` / `tasks=[]`，SHA-256
`9ab40710…4f1c871`；**没有新增模型、权重、训练折或模型清单引用**。

### 1.2 固定输入（本地只读数据）

D = `/Users/huangleran/Desktop/lead_to_engineering/05_训练数据与评估/五动作成品数据与评估`；
R = `/Users/huangleran/Desktop/lead_to_engineering/06_算法研究与复算`。

| 输入 | 行/场 | SHA-256（完整） |
|---|---:|---|
| `D/右大臂五动作训练记录/五动作_分析结果/逐次动作指标.csv` | 3173 | `475199f88b20ed55954a2734634b15d571e8b67d90083b1b25ffd04ca4dd5958` |
| `D/右大臂五动作训练记录/五动作_时序与标签/sessions.csv` | 100 | `1e44a136e3b7df314f52f35ae6c00ae90edc5de83b5d1d76d76a7e8e1515c4c4` |
| `R/自动分段逐次预测.csv` | 9310 | `484ed7ed344183de08b62cbf1b128fdb18c021ada08ebc9231990550c74f9e01` |
| `R/自动分段与分类对照.csv` | 9 | `2d8eff9c84f12cdbcfeba19dc979942fa9199cfd60e77b0872b1b402b96b8796` |
| `D/评估/随机森林逐次预测.csv` | 22211 | `5e4e56f3f60960fba1dae2e4306774bca8c83d1a3af3afb1ee83510d9b19fd7c` |
| `D/评估/七组模态指标.csv` | 7 | `e3066bc25eb16105b2400b3c7576d821e39fd0076a92b515c1193a30f55c62cb` |

固定输入和配置摘要亦在 `experiments/A00/batch3/integration_audit.json` 的
`fixed_input_hashes` / `config_digests`。数据为 100 场、20 匿名 subject、
300 组、3173 计划重复、57 个 `flag`（全部保留）与五动作（每类 20 场）。

## 2. 接口与依赖复核

### 2.1 A02（`smartmuscle.acquisition`，A02-B2-R1，72 个导出）

- 公开面按 `docs/modules/A02.md` 与交接：`load_index`、`load_session`（三种
  mode）、`decode_block`/`try_decode_block`/replay 解码、`fit_clock`、`map_time`、
  `IngestState`/`push_block`/`expire_pending`、`path_watermark`、`box_closure`、
  A01 记录建造器。A00 已实际导入并调用前四项与数据加载 API；版本/导出正常。
- 输入设备 µs、CSV 的会话 ms、rate 公式、available_at 语义与 `docs/modules/A02.md`
  一致；`available_at_ms` 在没有到达时钟时明示为
  `coverage_right_assumed`，不是实测到达时间。
- 状态有 `IngestState` 实例（重复/乱序/缺口/重启/回退/切场/断流 reset）；
  A00 runtime 未替它持有状态；A00 现有 `reset_scopes/depends_on_sources`
  可以按源映射，但本批未加入 runtime 路线（见 §6）。
- 依赖：标准库 + `smartmuscle.core`（jsonschema 已由 A00 声明）；无新增
  第三方运行依赖；无模型。`numpy` 非 A02 依赖。
- **待 A01 文本修正**：`rate` 英文方向见 §5。签名 `push_block(state, block, ...)`
  等为 A02-B2-R1 提案，A01 只冻结名称；本轮实际调用无冲突，需下一版契约
  正式登记，不阻断本批。

### 2.2 A03（`datasets` + `evaluation`，A03-B2-R1）

- 已实际导入 `datasets`（30 个导出）与 `evaluation`（18 个导出）；`build_manifest`、
  `loso_splits`、`load_inference_view`、`match_events`、`score_predictions`、
  `run_saved_prediction_audit` 均可调用。`__version__` 两者一致为 A03-B2-R1。
- A03 依赖 A02 的 `load_session().inference_view()`/`opaque_session_id` 和 A01
  契约；A00 复核 public imports/返回值可用。推理视图不读标签/路径。
- 纯离线无状态（没有运行时 reset 需要）；重复调用一致性由 A03 测试覆盖。
  它不承担 T1/T4 状态机、重复消息、切场/断流/乱序（这些属于 A02/A08/A09）。
- 依赖：标准库为主；`numpy` 仅可选 bootstrap 历史复现引擎，包本体无 numpy
  硬依赖；无模型/权重/训练。接口签名/返回 dataclass 为 A03-B2-R1 提案，
  A01 尚未冻结具体形状（低级待办，不阻断本批）。

### 2.3 A18（`tests.integration.a18_acceptance`，A18-B2-R1）

- 实际导入并重跑 `run_acceptance(scopes=None)` 与独立 `match_events_independent`；
  导出 11 项、版本与 Rule version 正确；CLI/module 可执行由回归 55 条覆盖。
- A18 **不调用 A03 matcher**；其独立 matcher 与参考算术自写。A00 对同一
  `reference/pred` 对分别调用两者，得到相同 TP/tail 判定（§4.3）。
- 状态：无状态、无 reset、每次重读盘；`write_outputs` 才写指定 out_id；
  A00 重跑只写 `experiments/A00/batch3/a18_acceptance_rerun.json`。
- 函数名为 A18-B2-R1 假设，A01 只冻结 scope 字符串/职责；A00 复核当前
  调用可用，无冻结字段冲突；是否在下一版登记函数名/返回 schema 待 A01。
- `defects.json` 为 `[]`；A18 的 A01 契约、A03 baseline 复核与 A00 重跑一致；
  其余 44 项 `not_run` 明确列出缺失上游，非失败、非通过。

### 2.4 依赖/接口核对汇总

- 四个角色 manifest 均在 A00 读取后核对全 OK；未改 A02/A03/A18/A01 文件。
- 运行依赖本机：Python 3.13.9、pytest 8.4.2、jsonschema 4.25.0；A00 的
  `jsonschema>=4.18` 声明已满足；没有安装/联网/启动服务。
- A18 的 contract 独立检查（CT-01..10）与 A00 冻结记录一致；A18 baseline
  BL-00..11（12 条）全通过。A18 的 44 条未运行分别属于 causal、integration、
  parity、support，不是 A00 本轮可以代为运行的（缺 A04–A17/A19）。

## 3. 核对三种来源（A02）

### 3.1 单场三路（A00 独立重读）

取 `SIM01:curl`（`load_index` 原行），分别 `load_session(source, mode="csv"|"log"|"replay")`；
三路 sample counts 全等：

| 通道 | csv | log | replay |
|---|---:|---:|---:|
| EMG | 180000 | 180000 | 180000 |
| IMU | 36000 | 36000 | 36000 |
| FLEX | 18000 | 18000 | 18000 |

数值核对（A00 读取实际数组）：`log` 与 `replay` 三通道逐值 max abs diff=0；
`csv` 与 `log` 最大差 EMG `0.0238417990 µV`、IMU `0.075`（9 轴最大列差）、
FLEX 0。与 A02 半 LSB 约定一致（全量 100 场正式结论见 3.2）。

### 3.2 全量 100 场（A00 重跑 A02 `run_full_audit.py --out <A00 batch3>`）

`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A02/batch2/run_full_audit.py
--out experiments/A00/batch3/a02_full_audit`：退出 0，**all_ok=true**，
`elapsed_s=105.88`，100 场 × 4500 块：

- 450000 blocks、9000 replay fragments、450000 log lines、18000000 EMG /
  3600000 IMU / 1800000 FLEX 样本；replay bytes = log bytes = 225900000；
- 100/100 replay 字节==log、100/100 时间列等、100/100 zero gaps；clock pairs
  225000、validation pairs 225000；
- 11 个数值列 `n_over_tolerance=0`；最大 EMG 差 `0.0238418134262 µV`（半 LSB
  `0.02384186075`）；最大 IMU 各列均低于对应半 LSB，FLEX 全逐点等；
- 输入清点 100 行、20 subjects、300 sets、3173 reps、57 flagged，五动作各 20 场。

证据：`experiments/A00/batch3/a02_full_audit/full_audit.json`、
`.../full_audit_sessions.csv`、`experiments/A00/batch3/a02_full_audit_run.log`。
这证明 D 的可重编码 log/replay 与 CSV 在离线保存数据上对齐；**不是**真实
无线到达时钟/实时采集或外部实测。

## 4. 20 折人员隔离、双边界配对、历史保存预测

### 4.1 20 折人员隔离（A00 由实际 manifest 重算）

- `datasets.build_manifest(D)`：100 场/20 subjects/5 动作各20/300组/36000s；
  `manifest_digest=9c440148…98e61`；`sessions.csv` 行与场次索引核对。
- `datasets.loso_splits(manifest)`：折叠数 20，训练 95 / 测试 5（每折）；
  总 train rows 1900、test rows 100；20 个 held-out subject 各一次；100 行
  `sessions_csv_line` 2–101 恰为测试一次；每折 train/test 人员无交、行无交、
  同人 5 场全在测试；fold0 held_out SIM01，test_rows `[2,22,42,62,82]`。
- 结果：`experiments/A00/batch3/integration_audit.json` 的 `loso` 全部
  `ok=true`，并与 A18 BL-07 的 `fold_count=20/test_count_each=5/fold0.../
  a03_mismatches=[]` 对齐。
- 未进行训练/重训；折清单只是隔离口径，不能把离线保存预测当成训练结果。

### 4.2 双边界配对

- A03 `match_events` 与 A18 `match_events_independent` 同一手算对：
  ref `[1000,2000)` + pred `[1500,2500)` -> 两者 `tp`，start_error=500、
  end_error=500（含等号）；把 pred.end 改为 2500.001 -> 两者都 `tail`，
  起点误差 500，终点误差 `500.001...`。`integration_audit.json.boundary_example`
  的 `agreement=true`。
- 不要求类别时双边界 TP；类别/双边界联合另计。A03 `score_predictions` 与
  A18 独立 baseline 的 BL-03/BL-04 完全一致（下方），未发现配对次序/
  平局/拒判口径分歧。

### 4.3 历史保存预测

A00 调 `evaluation.run_saved_prediction_audit()`：**ok=true，35/35 checks
passed，0 failed**；`retraining.performed=false`。A18 独立 baseline 12/12
全部通过，重跑结果与 A18 已发布 `acceptance_result.json` 的 totals/
scope_status/defect_count 相等。

主目标 `detector=三路加FLEX拆分, code=BP`（保存预测重新配对后的实测数字）：

| 项 | 数值 |
|---|---:|
| Nref / Npred | 3173 / 3139 |
| start matched | 3139 |
| 双边界 TP（不要求类别） | 3106 |
| tail | 33 |
| 双边界且 BP 类正确 joint TP | 3052 |
| start F1 | 6278/6312 = 0.9946134347275 |
| double-boundary F1 | 6212/6312 = 0.9841571609632 |
| joint BP F1 | 6104/6312 = 0.9670468948035 |

其他核对：9310/9310 保存 `boundary_ok` 与独立重配一致；9/9 detector×code
历史表行与 A03/A18 一致；7/7 给定段模态**保存预测**（7 模态）一致；
A03/A18 都标明 AP 因无概率列是 `null`（不是 0）、turn 时间戳缺失、重训
未运行。证据：`integration_audit.json` 的 `a03_saved_prediction_audit`,
`boundary_example`, `a18_acceptance_rerun.json`；A03 原始
`experiments/A03/batch2/saved_prediction_audit.json` 仅作对照，不替代独立重算。

### 4.4 留出/证据等级边界

以上是**离线保存预测复核**，不是重新训练/因果在线回放/端侧/独立实测；
20 折隔离和按人 bootstrap 是固定模型重采样，不是重训区间。无真实设备
到达时钟、真实 100 ms 水位（A02 只给覆盖分量和 path_watermark 投影）、
A08 状态机、A09 拆分确认、A10/A11 模型等，相关 scope 保持未运行。

## 5. 首个分歧、待返修人和未运行项

### 5.1 首个可复现分歧（非阻塞文档）——A01

- **位置**：`contracts/v1/OBJECT_DICTIONARY.md:199` 对 clock_segment.rate 的
  英文是 `Device seconds per session second`；同版本
  `contracts/v1/INTERFACES.md §4.2` 与 `smartmuscle/core/timing.py` 的公式是
  `session_ms = session_time_origin_ms + (device_us - device_time_origin_us) * rate / 1000`。
  即 `rate = Δsession_ms / Δdevice_us × 1000`（会话对设备时间的变化率），
  不是“每会话秒对应多少设备秒”的英文短语方向。
- **最小复现**（只读，不写盘）：A00 的 `integration_audit.py` 在
  `rate_doc_conflict` 输出：`fit_clock` 四点得 `rate=1.0001`，
  `map_time(fit, 1_000_000)` 得 `1030.1` ms；若按错误英文方向会得到
  约 `1029.9` ms。公式/实现一致（A02 `test_clock` 也按公式并通过）。
- **处理**：A00 按 contract 自身优先级（Schema/验证器/公式 > 字典说明）继续使用
  公式与 A02 实测；**待返修人 A01** 按 A01 版本流程在下一版修文字/勘误，
  A00 不在本轮改 `contracts/v1/`、不阻塞本批可运行范围。
  **无 A02/A03/A18 的数值失败或 A18 缺陷单。**

### 5.2 待 A01 后续冻结的接口（非失败）

A02/A03/A18 的精确签名、返回 dataclass/JSON schema、函数名（A18 为假设）
尚未在 A01 `INTERFACES.md` 中冻结；本轮 A00 已通过 import/调用/回归复核，
未发现与已冻结 scope 名称/契约冲突。请 A01 在下一版契约中决定是否登记
这些接口形状（负责人 A01 + 原 owner），不影响本批离线结果。

### 5.3 未运行 / 非缺陷

- A18 `causal` 11、`integration` 14、`parity` 7、`support` 12 共 44 条
  `not_run`：缺 A04–A17/A19/模型/JS/秤，保持未运行，不填通过。
- 真实到达时钟/实时丢包、真实 100 ms 水位/确认、A08/A09/A10/A11 算法、
A17 端侧、A19 支撑、A05/A10 重训与概率 AP、真实设备独立实测均未运行。
- A02 的 `arrival_ms` 缺省 assumption、warmup 示例参数未校准、
  CSV 无设备 clock/缺口等已在其交接明示；不是本轮可关闭的缺陷。
- 44 条 not_run 不阻塞 contract/baseline；A00 不把本批结论外推到真实设备、
  新动作或临床。

## 6. A00 资产/配置变更与回归

- `configs/runtime/bootstrap.json` 未改（仍空 tasks，避免把冻结前的
  A02/A03/A18 函数签名伪装成稳定 runtime event）；本批的版本/输入/
  配置摘要记录在本报告与 `integration_log.md`，没有模型/权重引用。
- A00 包代码无改动；新增的集成审计脚本与所有证据在
  `experiments/A00/batch3/`。A00 没有改 `smartmuscle/acquisition/`、`datasets/`、
  `evaluation/`、`tests/integration/`、`tests/unit/A02|A03|A18/`、`tests/fixtures/`、
  `configs/A02|A03|A18/`、`reports/acceptance/` 或 A01 文件。

### 6.1 实际运行命令与结果（从 E）

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"

PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q \
  --junitxml=experiments/A00/batch3/test_results_all.xml
# 264 passed in 14.74s; exit 0

PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A02/ -q
# 60 passed in 7.66s
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A03/ -q
# 58 passed in 3.05s
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider \
  tests/unit/A18/ tests/integration/test_a18_acceptance_entry.py \
  tests/regression/test_a18_acceptance_regression.py \
  tests/performance/test_a18_baseline_scan_budget.py -q
# 55 passed in 4.02s
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider \
  tests/unit/A01/ tests/pipeline/ -q
# 91 passed in 0.33s

PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A00/batch3/integration_audit.py \
  > experiments/A00/batch3/integration_audit.json
# exit 0; all_ok=true; 输出含 20 folds、3173/3139/3106/3052 保存预测核对、
# 22 pass/44 not_run、rate_doc_conflict

PYTHONDONTWRITEBYTECODE=1 python3 -B \
  experiments/A02/batch2/run_full_audit.py \
  --out experiments/A00/batch3/a02_full_audit
# exit 0; all_ok=true; 100 场；105.88s
```

- 证据文件：`experiments/A00/batch3/pytest_all.log`、`test_results_all.xml`、
  各角色 `pytest_*.log` / `test_results_*.xml`、`integration_audit.py/.json`、
  `a18_acceptance_rerun.json`、`a02_full_audit_run.log`、
  `a02_full_audit/full_audit.json`、`a02_full_audit/full_audit_sessions.csv`。
- A01 manifest 64/A02 35/A03 50/A18 51 条检查全 OK，保存在
  `experiments/A00/batch3/*_manifest_check.log`。
- A00 本轮全部授权文件清单/摘要（不含清单自身及其校验日志）：
  `experiments/A00/batch3/file_manifest.sha256`；校验日志
  `experiments/A00/batch3/manifest_check.log`。
- 运行环境：macOS Darwin 27.2.0 arm64，Python 3.13.9，pytest 8.4.2，
  jsonschema 4.25.0；无安装/网络；测试后无新增 `__pycache__`/`.pytest_cache`。

## 7. 下一步

1. A01 处理 §5.1 的 `rate` 字典勘误，并评估是否冻结 A02/A03/A18 的具体
   签名/返回 schema（下一契约修订；不影响当前 contract 1.0.0 的已冻结
   字段）。
2. 主控可据本记录安排 A18 对第 2 批的后续独立复验（A18 本轮自己的
   acceptance 已记录）；A02/A03 可被后续 A04–A17 消费。A00 不自动启动角色。
3. 收到 A04–A17 真实交付后再逐批接 runtime/水位/模型；当前 A02/A03 是离线
   loader/评估入口，未接入 `bootstrap` 空 runtime，不伪称 T1/T4 全链。
4. 本批 no 模型/重训/端侧/真实设备实测结论；A18 44 条 not_run 保留到后续
   批次补上游后重跑。
