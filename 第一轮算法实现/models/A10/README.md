# A10 模型产物（第四批历史快照；第五批增量见下）

> **第五批增量（2026-12-21）**：下文第4批“没有部署备用模型”的历史描述不再代表当前状态。当前冻结部署备用是 `deployment_backup/2.0.0/EMG_FLEX_WS`：20 LOSO + 1 full，共21个**全新**权重（模型版本2.0.0），由 A07-B5-R1 整次 `welch_v04` 特征重训。当前读 `manifest.v2.json` 和 `FREEZE-B5-R1.json`；`manifest.json` 保留第4批不可变快照，供旧 A18 验收。端侧约定见 `end_side_input_contract.v1.json`。


> **本目录没有第五批部署备用模型。** `EMG_FLEX_WS` 目前只有接口/特征契约，没有权重；
> 无 IMU 的 `classify_rep` 也会明确返回 unavailable。历史 `L/LR` 绝不能当作部署备用模型。

## 目录

| 目录 / 文件 | 内容 | 数量 / 用途 |
|---|---|---:|
| `manifest.json` | 根清单，配置摘要与指纹、子清单指纹、部署备用不可用声明 | 1 |
| `auto_segment/1.0.0/manifest.json` | B/BP/SP 特征 spec、随机森林参数、每折训练元数据、每个权重的 SHA-256 | 1 |
| `auto_segment/1.0.0/loso/fold-SIMxx/{B,BP,SP}/` | 20 折留一人 B/BP/SP，用于历史自动段复核 | 60 模型 × (`model.joblib`,`card.json`) |
| `auto_segment/1.0.0/full/{B,BP,SP}/` | 20 人全量拟合**研究/接口候选，in-sample，未冻结部署** | 3 模型 ×2 |
| `given_segment/1.0.0/manifest.json` | 历史 L/LR 特征与 MDF 作用域、不可部署声明 | 1 |
| `given_segment/1.0.0/loso/fold-SIMxx/{L,LR}/` | 20 折留一人历史给定段基线 L(6 维)/LR(14 维) | 40 模型 ×2 |
| `given_segment/1.0.0/full/{L,LR}/` | 全量历史消融研究产物，不可部署 | 2 模型 ×2 |

共 **105** 个模型：自动段 63（60 LOSO + 3 全量候选）、给定段 42（40 LOSO + 2 全量历史）。`card.json` 有 `feature_spec` 的列序/单位、`classes` 列序、fold、seed/参数、`weights_sha256`、`applicable_path` 等；joblib 含 100 棵树。读取必须用 `smartmuscle.classification.load_classifier_model(card.json)`（校 SHA、exact spec、class 列序）。

## 兼容性要点

- 自动段 B=`1.0.0+imu-b`、BP=`1.0.0+imu-bp`、SP=`1.0.0+imu-sp`，特征作用域 `rep`，**无 MDF 依赖**（卡片 `mdf_profile:null`）。A01 `model_manifest` 的强制枚举没有 null，因此这些 IMU 卡片没有伪造 A01 manifest；A17 需接收 A10 自有卡片或待约定扩展。
- 历史给定段 L/LR=`1.0.0+history-bin256`，`mdf_profile=history_bin256`、`feature_scope=rep`；每张历史 L/LR 卡附带 A01-valid `a01_model_manifest`。它只能给历史给定段研究回放，**不是** `welch_v04` 整次 A07 特征部署模型；传入新 MDF 特征/模型会拒绝。
- `auto_segment/.../full` 是接口示例的便利权重，训练人=测试人，不具备泛化证据；历史成绩只看 `loso`。A11 若现在接线，须显式注明使用的是未冻结候选。
- 任何模型异常（缺权重、摘要不一致、列错序/缺列、scope/MDF/version 不符）都拒绝该路径并记录原因，不回退到历史模型或别的 profile。

模型与指标的完整复现：`docs/modules/A10.md`、`experiments/A10/README.md` 和 `reports/handoff/A10_交接报告.md`。

## 第五批新增产物（当前，2026-12-21）

| 路径 | 内容 | 说明 |
|---|---|---|
| `manifest.v2.json` | **当前根清单**（`a10.model_root_manifest.v2`，SHA `6b736bdd…93bd7`） | 126 模型 = 旧 105 + 新 21；三族；`deployment_backup.available=true`；配置/冻结/端侧约定引用 |
| `manifest.json` | 第4批根清单，原样保留 | 仍为 105 模型、备用不可用；旧 A18 批4 只读它，别把它当当前状态 |
| `FREEZE-B5-R1.json` | 冻结记录（SHA `b7f3396f…d998`） | `A10-FREEZE-B5-R1`；54 个关键文件 SHA/字节，含 21 新权重+21卡+清单/配置/证据 |
| `end_side_input_contract.v1.json` | 端侧输入契约（SHA `679a4be1…97b5`） | 14 维顺序/单位、原生 500 Hz EMG / 50 Hz FLEX、半开索引、Welch/MDF、拒绝码、类别 argmax；**A10 未实现 JS/端侧**，A17 后续移植 |
| `deployment_backup/2.0.0/manifest.json` | 新族清单，`FROZEN_BATCH5` | 20 `loso/fold-SIMxx/EMG_FLEX_WS/` + 1 `full/EMG_FLEX_WS/`；每 model 有 joblib+card；`model_version=2.0.0`，`feature_version=2.0.0+welch-v04`，`mdf_profile=welch_v04`，`feature_scope=whole_session` |
| `deployment_backup/2.0.0/loso/fold-SIMxx/EMG_FLEX_WS` | 20 个折模型，仅用于 LOSO 评估 | 训练：其余19人的训练侧 A08 OOF no-IMU EMG+FLEX 预测段；不把 held-out 人的段放入 fit |
| `deployment_backup/2.0.0/full/EMG_FLEX_WS` | 全量部署权重（id `a10_emg_flex_ws_full`，weights SHA `8ba92140…b75d`） | 用全部 20 人 3125 个训练侧 no-IMU OOF 预测段重训；用于 A11 默认无 IMU 路径；不是外部独立测试 |

新族 models 与第4批旧权重无哈希重合、旧权重全部保持原 byte；`classification.v2.json` 和 `manifest.v2.json` 已冻结；manifest 里记录了 A07 `whole_session_features` 的 `mdf_profile`/scope/version、训练 run、数据/cv 和覆盖、同折对照。读取仍必须用 `load_classifier_model(card_path)`；不得把历史 L/LR `history_bin256` 权重用于无 IMU 部署路径。
