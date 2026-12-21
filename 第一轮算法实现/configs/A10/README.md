# A10 版本化配置（第四批；v1 历史快照）

> **第五批增量（2026-12-21）**：当前配置为 `configs/A10/classification.v2.json`（`A10-CFG-B5-R1`，模块 `A10-B5-R1`）。下文为第4批 `classification.v1.json` 的不可变历史说明；其中“未冻结部署模型/无权重”已被第五批 `models/A10/deployment_backup/2.0.0/` 的冻结模型取代。第五批详情见下方“第五批配置增量”和 `docs/modules/A10.md` §6。


- 参数文件：`configs/A10/classification.v1.json`（`A10-CFG-B4-R1`，由 `experiments/A10/build_delivery_artifacts.py` 生成）。
- 适用模块：`smartmuscle.classification` / `A10-B4-R1`，contract `1.0.0`（A00-FREEZE-B1-R2）。
- 状态：**第四批研究/接口候选，未冻结部署模型**。这里的配置不是 runtime 组合配置，A00 的 `configs/runtime/` 未被修改。

## 口径与来源

| 项目 | 值 | 来源 / 验证状态 |
|---|---:|---|
| IMU 采样步长 | 10 ms | 原始 100 Hz 网格；任务书 §2 的 ceil 行号规则冻结 |
| EMG 采样步长 | 2 ms | 原始 500 Hz 网格 |
| FLEX 采样步长 | 20 ms | 原始 50 Hz 网格 |
| 20 ms 完整箱 / 每肌电箱 | 10 点 | 任务书 §2 冻结 |
| FLEX 静息基线 | 首 250 点中位数 | 任务书 §2 冻结 |
| 四等分 | `array_split(...,4)`，余数分给前段 | 任务书 §2–3 冻结；少于四点/bins 拒判 |
| R 的分母保护 | 整窗 `mean(|z|)+1e-8`；`<1e-8` 直接拒判 | 原 `复算信号特征增益.py` 数值口径；低幅拒判来自任务书 §2 |
| 历史随机森林 | 100 棵、`sqrt`、`min_samples_leaf=2`、`balanced_subsample`、seed `20261130`、`n_jobs=4` | 任务书 §2 冻结；`n_jobs` 只影响复算性能 |
| 历史 L/LR MDF 口径 | `history_bin256`，scope `rep` | `contracts/v1/mdf_profiles.json`；历史逐次表 RMS/MDF 直接读取 |
| 新部署 MDF 口径 | `welch_v04`，scope `whole_session` | A07 第五批注入；本轮**无权重、未验证**，不得与历史 14 维模型拼接 |
| 置信度输出 | `max predict_proba`，未校准 | 未给定 abstention 阈值；不臆造阈值、不做低置信拒判 |
| 峰时序 / 加载释放诊断 | 20 ms bin、10 个等宽 FLEX 水平箱 | 本批用于落实任务书要求的新增探索性口径；**示例值未冻结、不进入 14 维** |

## 模型族

- `B` 19 维：IMU 九轴均值 9、九轴总体标准差 9、角速度模长 °/s 的 P95 1 维。
- `P` 24 维：`array_split` 四段，每段前六轴（三轴加速度 + 有符号三轴角速度）均值。
- `BP` 43 = B + P；`S` 13 = 六轴均值/总体标准差 + 同一 gyro P95；`SP` 37 = S + P。
  六轴 S/SP 不使用磁场三轴，**不把缺失磁场填零**。
- 历史给定段 `L` 6 维 = 逐次表 RMS µV、MDF Hz、FLEX 去首 250 点中位数的 P10/P50/P90/P100 ADC。
  `R` 8 维 = EMG RMS 序列、相对 FLEX 序列各自四段均值 ÷ 整窗绝对值均值（+1e-8），先 EMG 后 FLEX。
  `LR` 14 维 = L + R。**全局相关特征 X 不在其中**；峰时序/加载释放诊断只在 `FeatureVector.diagnostics`，不增加维度。
- 历史表值口径与整次 A07 `welch_v04` 口径**不可互换**。`classify_rep` 无 IMU 时只接受另键 `EMG_FLEX_WS` 与 A07 provider；它不会挑选历史 `LR`。

## 路由

1. 有 IMU、9 轴、`mag_valid=true` 且有 `BP` 模型：`imu9_bp`（43 维）。
2. 有 IMU 且没有可用 `BP` 路径，有 `SP` 模型：`imu6_sp`（37 维；磁场伪迹/六轴即走此路）。
3. 无 IMU：进入保留的 `emg_flex_whole_session`。必须提供对齐 EMG+FLEX、`flex_calibrated=true`、`emg_artifact=false`、**未来** `EMG_FLEX_WS` 模型和 `a07_feature_provider`；本轮前三项通过也必然因缺模型/provider 明确返回 `unavailable`，绝不回退到历史 LR。
4. `review` 仅记录 A06 复判候选；本批 `applied=false`，不同类别打 `a06_review_conflict`，主判不被覆盖。

参数逐项来源与验证状态在 JSON 的 `parameter_registry`；特征列序/单位在该 JSON 的 `feature_specs` 和 `experiments/A10/feature_orders.json`。不要直接改本配置中的生成字段来代替版本变更；新口径应新增版本并重新核验模型清单。

## 第五批配置增量（当前）

- 当前路径：`configs/A10/classification.v2.json`，`config_version=A10-CFG-B5-R1`，`module_version=A10-B5-R1`；`classification.v1.json` 不改，保留第4批/旧 A18 审计。
- `deployment_backup`：`available=true`、`status=FROZEN_BATCH5`、`freeze_id=A10-FREEZE-B5-R1`、`model_version=2.0.0`、feature `2.0.0+welch-v04`、MDF `welch_v04`、scope `whole_session`；指向 `models/A10/deployment_backup/2.0.0/manifest.json`、当前根清单 `models/A10/manifest.v2.json`。
- `a07_whole_session_integration`：A07-B5-R1 的 `whole_session_features` 已成为 `classify_rep` 无 IMU 路径的默认 provider（仍可显式注入）；A07 的特征不是阶段 MDF 平均，历史 L/LR 权重不可复用。
- `a06_review_integration`：A10 读取 A06 `PoseReview` 的 `class_conflict/pose_class/override_enabled/...`；A06 真实历史 20 折正增益 0/20，A10 只标冲突 flag、**永不覆盖主判**（`review_applied=false`）；合成正增益测试策略也不得冒充独立批准。
- 新配置参数：`deployment_backup_model_version=2.0.0`、`deployment_backup_training_rows=3125`、`deployment_backup_training_seed=20261130`；随机森林其它冻结超参不变。原 v1 的 `future_a07_whole_session` 被真实的 `a07_whole_session_integration` 取代并记 `previous_config_version=A10-CFG-B4-R1`。
- **端侧输入约定**：`models/A10/end_side_input_contract.v1.json`（SHA256 `679a4be10aa0eddcd25cf84ee27662c9837bf87f12fe34cce0dc580a57cd97b5`）。只规定 A17 移植/导出所需的 14 维输入、窗/单位/拒绝/类别顺序，**不是端侧实现或端侧实测**。
- 冻结记录：`models/A10/FREEZE-B5-R1.json`（SHA256 `b7f3396feccb4d88b12abf002c9d1bf50660d73a9e86f68f037deac24b33d998`），覆盖 54 个关键 artifact（21 weights + 21 cards + 全量卡 + manifests + config + contract + metrics/audit）；任一变化应破坏冻结校验，需重审而不是静默覆盖。
