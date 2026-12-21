# A18 独立验收结果 · A18-B2-R1

- rule_version: `A18-RULES-B2-R1` · contract: `1.0.0`
- generated_at_utc: 2026-12-20T06:05:52+00:00
- root: `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`

## scope 结论

| scope | 状态 | 检查数 | 通过 | 失败 | 阻塞 | 未运行 | 不适用 |
|---|---|---:|---:|---:|---:|---:|---:|
| contracts | 通过 (`pass`) | 10 | 10 | 0 | 0 | 0 | 0 |
| baseline | 通过 (`pass`) | 12 | 12 | 0 | 0 | 0 | 0 |
| causal | 未运行 (`not_run`) | 11 | 0 | 0 | 0 | 11 | 0 |
| integration | 未运行 (`not_run`) | 14 | 0 | 0 | 0 | 14 | 0 |
| parity | 未运行 (`not_run`) | 7 | 0 | 0 | 0 | 7 | 0 |
| support | 未运行 (`not_run`) | 12 | 0 | 0 | 0 | 12 | 0 |

总计 66 项检查：pass=22 fail=0 blocked=0 not_run=44 not_applicable=0；exit_code=0。

## contracts · 冻结 contract v1：schema/样例/无效例/覆盖与水位/MDF 兼容 · 通过

| 检查 | 状态 | 说明 | actual 摘要 |
|---|---|---|---|
| CT-01 | 通过 | 冻结契约身份：contract 1.0.0、30 个 oneOf record_type 分支 | {"all_unique": true, "contract_version": "1.0.0", "oneof_branches": 30, "record_type_count": 30, "schema_id": "urn:smartmuscle:contract:v1:record", "types_match_a01_record_types":… |
| CT-02 | 通过 | 冻结摘要与 A01 manifest 完整性（12 + 64 条 sha256） | {"a01_manifest_entries": 64, "a01_manifest_mismatches": 0, "freeze_entries": 12, "freeze_id_present": true, "freeze_mismatches": 0} |
| CT-03 | 通过 | 58 条 valid 记录通过原始 JSON Schema，30/30 类型有样例；A01 validator 同判 | {"a01_invalid_records": 0, "jsonschema_error_records": 0, "record_types_covered": 30, "records": 58, "types_missing": []} |
| CT-04 | 通过 | 11 个无效例全部被独立 oracle 拒绝且 code 一致（2 schema + 1 strict JSON + 8 语义）；A01 同判 | {"a01_code_matches": 11, "a01_rejected": 11, "by_detector": {"json_schema": 2, "semantic": 8, "strict_json": 1}, "cases": 11, "details": [{"a01_codes": ["INVALID_INTERVAL"], "a01_… |
| CT-05 | 通过 | runtime envelope v1.0.0：2 条合法、缺 envelope_version 拒绝、available_at_ms<event_time_ms 拒绝 | {"a01_valid": true, "early_available_rejected": true, "envelopes": 2, "jsonschema_error_records": 0, "missing_envelope_version_rejected": true} |
| CT-06 | 通过 | 覆盖右界 = map_time(grid + N 周期)，不是末样本时间；含 BigInt µs 与 rate 非 1 的独立精确算术 | {"a01_mismatches": 0, "cases": 4, "details": [{"a01_abs_error_ms": 0.0, "a01_right_ms": 500.0, "abs_error_ms": 0.0, "expected_last_sample_ms": 498.0, "expected_right_ms": 500.0, "… |
| CT-07 | 通过 | 100 ms 箱闭合谓词：水位≥e、所需样本完整、available 在 as_of 可见 | {"a01_mismatches": 0, "cases": 6, "details": [{"a01": true, "expected": true, "id": "BOX-01-exact-end", "independent": true}, {"a01": false, "expected": false, "id": "BOX-02-below… |
| CT-08 | 通过 | watermark ledger：duplicate/unchanged 不推进，rewound 拒绝，新连续段可降，旧签名 replay 拒绝，跨 session 隔离 | {"session_isolation": true, "step_mismatches": 0, "steps": [{"accepted": true, "effective_watermark_ms": 500.0, "label": "initial", "state_changed": true, "status": "initial"}, {"… |
| CT-09 | 通过 | 三套 MDF profile 不可互换：history_bin256 / app_legacy / welch_v04 字段与频带 | {"contract_version": "1.0.0", "history_discrete_rule": "first_discrete_bin_at_or_above_half_cumulative_power", "interchangeable": false, "profile_matches": {"app_legacy": true, "h… |
| CT-10 | 通过 | MDF 兼容性门：profile/scope/feature_version 不符或缺失即拒绝该路径，不取最新；清单含全兼容字段 | {"manifest_feature_scope": "whole_session", "manifest_mdf_profile": "welch_v04", "match_compatible": true, "mismatch_codes": {"feature_version": ["MODEL_FIELD_MISMATCH"], "profile… |

## baseline · A03 保存预测独立重算：3173→3079→3139、3106、3052 与按折差异 · 通过

| 检查 | 状态 | 说明 | actual 摘要 |
|---|---|---|---|
| BL-00 | 通过 | 6 个只读输入文件 sha256 与固定 golden 指纹一致 | {"auto_predictions": "484ed7ed344183de08b62cbf1b128fdb18c021ada08ebc9231990550c74f9e01", "given_metrics": "e3066bc25eb16105b2400b3c7576d821e39fd0076a92b515c1193a30f55c62cb", "give… |
| BL-01 | 通过 | 参考事件表 3173 行/100 场/20 人/57 flag/无重复；终点=pause_start_ms，不是 end_ms | {"duplicate_keys": 0, "flagged": 57, "pause_before_raw_end": 3173, "pause_gt_start": 3173, "positive_duration": 3173, "rows": 3173, "sessions": 100, "sorted_within_session": true,… |
| BL-02 | 通过 | 自动分段预测段数：三路 3079 / FLEX 3092 / 三路加FLEX拆分 3139 | {"FLEX": 3092, "三路": 3079, "三路加FLEX拆分": 3139} |
| BL-03 | 通过 | 主目标 detector=三路加FLEX拆分, code=BP：3173、3139、起点配对 3139、双边界 3106、tail 33、联合 3052 | {"double_boundary_tp": 3106, "joint_tp": 3052, "n_pred": 3139, "n_ref": 3173, "start_matched": 3139, "tail": 33} |
| BL-04 | 通过 | 主目标 F1 精确分子/分母：start 6278/6312、double 6212/6312、joint 6104/6312 | {"double_boundary": {"denominator": 6312, "numerator": 6212, "value": 0.9841571609632446}, "joint": {"denominator": 6312, "numerator": 6104, "value": 0.9670468948035488}, "start":… |
| BL-05 | 通过 | 全部 9 个 detector×code 与 R/自动分段与分类对照.csv 一致（预测数/双边界/联合/类错/F1 6dp） | {"first": [], "mismatches": 0, "rows_compared": 9} |
| BL-06 | 通过 | 9310 条保存 boundary_ok 与 A18 独立重配逐条一致，无 missing | {"checked": 9310, "mismatches": 0, "missing": 0} |
| BL-07 | 通过 | 按 sessions.csv 原行号独立推导 LOSO：20 折×5 场，fold0 行号 [2,22,42,62,82]，与 A03 loso 文件逐折一致 | {"a03_mismatches": [], "fold0_test_rows": [2, 22, 42, 62, 82], "fold_count": 20, "test_count_each": 5} |
| BL-08 | 通过 | 按折输出 main(三路加FLEX拆分 BP) 与 三路 BP 的 n_ref/n_pred/双边界/联合/差值；20 折求和还原总体 | {"conservation_ok": true, "folds": 20, "joint_tp_delta_sum": 109, "mismatches": 0} |
| BL-09 | 通过 | 给定段保存预测（随机森林逐次预测.csv，7 模态×3173）独立 accuracy/macro-F1 与 D/评估/七组模态指标.csv 一致 | {"first": [], "mismatches": 0, "modes_compared": 7} |
| BL-10 | 通过 | A03 已发布 audit 的 9 组自动指标与 7 模态数值逐项与 A18 独立重算一致（仅对照，不作期望来源） | {"a03_boundary_agreement": {"checked_predictions": 9310, "first_mismatches": [], "mismatches": 0, "missing_in_recompute": 0}, "a03_ok": true, "auto_results_a03": 9, "auto_results_… |
| BL-11 | 通过 | A03 交付 manifest 50 条 sha256 全部一致（只读 provenance 校验） | {"bad": [], "entries": 50, "mismatches": 0} |

## causal · 因果流水线、泄漏防护与 T1–T4 时间语义（A08/A09/A16 等） · 未运行

| 检查 | 状态 | 说明 | actual 摘要 |
|---|---|---|---|
| CS-01 | 未运行 | T1 未来样本篡改不变性：as_of 后样本任意改动，已发 T1 消息/主计数/提示逐字段不变 | A08 push_samples / A09 主计数 / A16 提示仲裁本批未交付；不能以离线 A03 保存预测冒充因果 |
| CS-02 | 未运行 | 打乱预测输入中的目录信息与标签：同上输入、无身份泄漏、预测逐项不变 | A08/A10/A11/A16 未交付；A03 的 InferenceView 隔离只有离线清单层证据，不覆盖因果推理 |
| CS-03 | 未运行 | 交换设备接入顺序：同一事件 ID、次数、已发消息不变 | A08/A09 与多设备组合尚未交付 |
| CS-04 | 未运行 | 复制同源数据流：同一原生来源只算一份证据，不重复加权/计次 | A09 统一计次 / A15 双侧配对未交付 |
| CS-05 | 未运行 | 短动作、顶端停顿、快速连做：候选不删（<20°、<800 ms、半程）；合并段 T2 冻结、T3 拆分重算 | A08/A09/A11 未交付 |
| CS-06 | 未运行 | 末端缺包、迟到补传、修订重复：不跨缺口闭合正常箱，不改写历史 T1 提示，重包不推进 | A08 状态机 / A09 修订 / A02 水位未接入 A18 全链 |
| CS-07 | 未运行 | 磁场异常/遮挡：受影响模态 unavailable+pending 原因，不补零，不删次；独立指标保留 | A05/A06/A13 未交付 |
| CS-08 | 未运行 | 反馈冻结与参考泄漏：疑似合并时冻结单次提示/参考更新；参考只用 as-of 可见证据 | A16 参考与反馈仲裁、A09 拆分未交付 |
| CS-09 | 未运行 | 逐样本重放/孤立时间戳/flush：可靠网格才按 N×周期推进；无连续性证据须等后续样本或可信覆盖结束；flush 不补样 | A08 逐样本状态机未交付；本批只独立验证了契约算术 CT-06/07/08 |
| CS-10 | 未运行 | 有状态入口：重复消息、切换场次、断流重置、乱序到达 | 有状态算法入口 A08/A09/A16 未交付 |
| CS-11 | 未运行 | 100 ms 分箱/路径水位/available_at_ms/A09 确认：全程按同时间语义，箱闭合不能替代拆分确认 | A08 路径水位、A09 拆分确认与 A17 加载校验未交付；契约算术已由 CT-06/07/08 独立验证 |

缺失上游：A08 多路径活动检测与因果状态机（push_samples/flush）；A08 活动状态机；A09 统一计次；A09 连做拆分与统一计次；A16 个人参考与反馈仲裁；A16 参考与反馈

## integration · 场景 A/B 单因素消融与跨模块集成（A04–A17） · 未运行

| 检查 | 状态 | 说明 | actual 摘要 |
|---|---|---|---|
| IN-01 | 未运行 | 固定输入单因素消融：10 原规则 vs 新增保护（每次只动一个因素） | A08/A09/A16 未交付 |
| IN-02 | 未运行 | 09 肌电保护 vs 联合：单独计分并报告覆盖率、拒判率、样本来源 | A09/A16 与 A08 的多路径候选用例未交付 |
| IN-03 | 未运行 | 04 B vs BP：固定输入只换复判/类别来源，报告分母差异 | A04/A10/A11 未交付 |
| IN-04 | 未运行 | 11 纯主轴 vs 联合：固定输入对照四阶段边界/阶段误差 | A11 未交付 |
| IN-05 | 未运行 | 02 复判：固定输入比较初判与复判的混淆/差异 | A06/A10 未交付 |
| IN-06 | 未运行 | 12 备用：固定输入比较主路径与无 IMU 备用路径，不得重复计次 | A12/A10 未交付 |
| IN-07 | 未运行 | 场景 A 单臂环+固定标定侧拍：单因素消融/真值缺口只做合成性质检查 | 场景 A 所需 A04–A16 模块未交付 |
| IN-08 | 未运行 | 场景 B 三同步节点/双侧相机：多设备与 15/18 配对、支撑衔接 | 多节点/双侧/相机与 A19 尚未交付（A19 只在第 8 批） |
| IN-09 | 未运行 | 跨组合回归：无关设备/接入顺序不变、同侧→双侧、组间换位、断连重连、时钟回退、迟到补传 | A04–A17 未交付；当前只有 A00 替身控制面测试 |
| IN-10 | 未运行 | 配置/模型来源、跨批回接、MDF 数值（A07）与同输入逐项比对 | A07 频谱、A10 模型、A17 bundle 未交付；本批只验证静态 MDF 契约（CT-09/10） |
| IN-11 | 未运行 | T1/T2/T3/T4 时间尺度隔离与历史提示只追加：T1 只发已到达；T2 初判；T3 拆分确认；T4 组后重算不改历史 | A00 控制面已冻结但 T1–T4 真实算法未接入；不能以控制面替身测试当集成通过 |
| IN-12 | 未运行 | A08 全局抽样行序：sessions.csv 原 100 行顺序、seed=20261130、每场 240 样本、100×240 索引；单折复用整表不跳 RNG | A08 未交付；全局抽样行序对照待 A08 真实入口/索引产物 |
| IN-13 | 未运行 | A05 峰窗切片：t=a+20i+100 ms；acc 20 点/FLEX 10 点，两端整除、右端不含；负索引不回绕；缺样跨缺口禁用 | A05 未交付；A18 只能把切片规则作为期望，不能以 A03 给定段结果代替 |
| IN-14 | 未运行 | A11 右端夹紧：IMU 网格 ceil(a/10) 到 ceil(b/10) 前；FLEX 末索引 b//20 线性插值、右侧超界夹紧；相位窗/平滑按给定口径 | A11 未交付；右端夹紧的真实边界样例待 A11 传输入口后测 |

缺失上游：A04 佩戴校准与柔性形变；A05 肌电质量与接触伪迹；A06 IMU 姿态与重力轨迹；A07 分阶段肌电频谱；A08 多路径活动检测与因果状态机；A08 活动检测状态机；A09 统一计次；A10 五动作分类与备用；A11 换向点与四阶段分相；A12 启动时差与对齐；A13 视觉运动学；A14 速度损失与力矩；A15 同侧协同与双侧配对；A16 参考与反馈；A17 App 独立适配

## parity · A17 Node/Python 模型导出加载与分步推理一致性 · 未运行

| 检查 | 状态 | 说明 | actual 摘要 |
|---|---|---|---|
| PA-01 | 未运行 | A17 export_model → models/bundles/ 后 Node loadModel 与 Python 清单/摘要/版本一致 | A17 JS 适配与 models/bundles 未交付 |
| PA-02 | 未运行 | Node processBlock 分步推理与 Python 参考逐项同输入比对（不预设误差方向/固定偏移） | A17 未交付；无冻结模型/权重 |
| PA-03 | 未运行 | Node finalizeSet 与 Python 参考一致：分母、拒判、版本、pending | A17 finalizeSet 未交付 |
| PA-04 | 未运行 | 加载时校验 mdf_profile/作用域/feature_version；缺失或不符拒绝该路径并记录原因（无 fallback） | A17 loadModel 未交付；静态契约门 CT-10 已通过 |
| PA-05 | 未运行 | Node BigInt 读取 *_us 与 Python 时间映射一致（>2^53 设备微秒不失真） | A17 JS 未交付 |
| PA-06 | 未运行 | 证据分层：固定树/冻结模型/注入中间量/全链回放分别报告；缺正式权重时明确夹具结果 | 无 A10 正式模型与 A17 bundle；不能宣称部署结果 |
| PA-07 | 未运行 | 7A/7B/7C 分轮重测与 node --test deployment/tests/*.test.mjs；缺环境路径不得计入通过 | deployment/tests 与 A17 未交付，未运行 node --test |

缺失上游：A17 模型导出与 App 独立适配（models/bundles/、deployment/tests/*.test.mjs）

## support · A19 体重秤与平衡支撑：第 8 批扩展与无秤主线冻结后只读关联 · 未运行

| 检查 | 状态 | 说明 | actual 摘要 |
|---|---|---|---|
| SU-01 | 未运行 | 锁定体重 70 kg 仅给一条锁定测量：0 重复、无 CoP、无方向/左右脚比例 | A19 未交付；支撑扩展只在第 8 批测 |
| SU-02 | 未运行 | 四角共板 100/200/100/200 N、x=±200 mm → 600 N、+66.67 mm、前后偏移 0；不得给右脚比例 | A19 compute_support 未交付；期望值已由 reference_math 独立复算于 support_golden |
| SU-03 | 未运行 | 独立分脚 330/270 N → 左脚占比 55%、左右差值 +10 个百分点 | A19 未交付 |
| SU-04 | 未运行 | 四角缺一/断连：禁止三角求总力、禁止零补齐；输出 unavailable+reason | A19 未交付 |
| SU-05 | 未运行 | 单板断开：立即暂停双侧比例，另一板本地有效量保留（不补零、不双计） | A19 未交付 |
| SU-06 | 未运行 | CoP 路径速度 (0,0),(3,4),(6,8) mm @0,1,2 s → 5 mm/s；中间缺口禁止跨缺口累加 | A19 未交付 |
| SU-07 | 未运行 | 阶段 [100,600) ms、两端误差 20/30 ms、接触有效交 [150,590) → [150,570) ms，覆盖 84%；误差吃空则降级 | A19 未交付 |
| SU-08 | 未运行 | 交换设备顺序、拔掉秤前后主动作/提示/计次完全一致（只读关联、不得反向触发） | A19 未交付；无秤主线尚未冻结 |
| SU-09 | 未运行 | 同源去重：固件 CoP 与四角反算 CoP 只能交叉核查，不增加独立证据数；多副本不重复加权 | A19 未交付 |
| SU-10 | 未运行 | 支撑有状态入口：重复消息、切场、断流重置、乱序到达 | A19 未交付 |
| SU-11 | 未运行 | 只在第 8 批且无秤主线冻结后测试支撑扩展；锁定体重不可输出轨迹/CoP 推断 | 第 8 批未到；无秤主线尚未冻结 |
| SU-12 | 未运行 | 动态支撑/真实设备/同步与负载承载未验证时保持关闭或降级，不拿静态测试开放动态分析 | 无真实秤/同步/负载实测数据，未运行 |

缺失上游：A19 体重秤与平衡支撑分析（A19 入口未交付；须在无秤主线冻结后才接入）

## 缺陷单

本批已执行的 contracts/baseline 未发现上游缺陷（defects=[]）。

