# A18 第 5 批独立验收结果 · A18-B5-R1

- rule_version: `A18-RULES-B5-R1` · contract: `1.0.0`
- upstream: A06 `A06-B5-R1` · A07 `A07-B5-R1` · A12 `A12-B5-R1` · A13 `A13-B5-R1` · A09 `A09-B5-R1` · A10 `A10-B5-R1` · A11 `A11-B5-R1` · A00 `A00-B5-I1`
- root: `/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现`
- generated_at_utc: 2026-12-21T01:10:54+00:00

**第5批新编号 A06/A07/A12/A13：13 项，13 通过 / 0 失败 / 0 阻塞。**
**加上 A09-04 / A10-04 / A11-B5 / A11-03 回接：17 项，16 通过 / 0 失败 / 1 阻塞。**

## 按编号

| 编号 | 状态 | 结论 | 证据 |
|---|---|---|---|
| A06-01 | 通过 `pass` | A06-01 静止重力/零角速稳定；已知轴90°；q 与 -q 特征相同 | 4 paths |
| A06-02 | 通过 `pass` | A06-02 磁干扰/移除退六轴；零主轴 null；缺包不续置信度 | 4 paths |
| A06-03 | 通过 `pass` | A06-03 复判不读同人真值；class_conflict；最终类别由 A10 写入 | 4 paths |
| A07-01 | 通过 `pass` | A07-01 80Hz 正弦 MDF≈80、255/256/384→0/1/2 窗、三带和1 | 5 paths |
| A07-02 | 通过 `pass` | A07-02 200+200 点带缺口不为窗；伪迹只屏蔽本阶段；全零不造频率 | 5 paths |
| A07-03 | 通过 `pass` | A07-03 同能量前段爆发 vs 均匀的 Top-10%/重心；进度模板不改原生 MDF | 5 paths |
| A07-04 | 通过 `pass` | A07-04 同信号 history_bin256 / app_legacy / welch_v04 分开记录，profile/scope 可追溯 | 5 paths |
| A12-01 | 通过 `pass` | A12-01 EMG104/IMU135-延迟4/5 → 校正差+30ms，±35ms 跨零→不确定 | 4 paths |
| A12-02 | 通过 `pass` | A12-02 2s/4s 同形峰映射同进度；EMG 改动不改映射；逆映射回原时刻 | 4 paths |
| A12-03 | 通过 `pass` | A12-03 仅2有效重复不能建3次模板；污染/缺同步/非单调/未冻结参数可诊断 | 4 paths |
| A13-01 | 通过 `pass` | A13-01 反/正交=180/90°；分辨率与镜像不变；零向量不可用 | 4 paths |
| A13-02 | 通过 `pass` | A13-02 12次→9/11达标、11/12覆盖；失败尝试不改分母；全遮挡rate null；空集null | 4 paths |
| A13-03 | 通过 `pass` | A13-03 半程对自身目标可达标；同一段两来源只计一次；遮髋仍保留可信肘角 | 4 paths |
| A09-04 | 阻塞 `blocked` | A09-04 真实 A13 候选去重回接；真实 A15 配对回执仍属第六批 | 4 paths |
| A10-04 | 通过 `pass` | A10-04 旧14维LR拒新MDF；B5 A07整次特征新21权重/同折对照/覆盖率回接 | 7 paths |
| A11-B5 | 通过 `pass` | A11-B5 真实 A13→A09→A10保存curl→A11 回接（含遮挡/退化/break 边界） | 5 paths |
| A11-03 | 通过 `pass` | A11-03 B5 重放 3106 双边界换向 MAE；与第4批相同；完整四阶段未验证 | 3 paths |

## 关键实测

- A06: 静止 q 恒等、90°→axis (0,1,0)/end tilt 90；q/-q 特征同；磁突跳→rejected_disturbance→4×reacquiring→used，移除→missing 六轴，零主轴 null，缺包 status=pending/quality=0/drop15；真值污染不改结果；A10 冲突仅 flag、0 覆盖。
- A07: 768 点 80Hz 正弦 welch MDF 79.986515758 Hz（容差 ±0.05，分辨率 1.953125Hz）三带和误差 0；255/256/384→0/1/2 窗；200+200 带缺口不形成窗；伪迹只屏蔽该相位；同能量 burst Top10=1.0 CoG=0 对 uniform .1/47.5；三种 profile 768 点 history/app=80.078125、welch=79.986515758；8×3×22 固定字段=528 比较 0 差异；历史 3173 行全匹配。
- A12: EMG obs104 delay4→100，IMU obs135 delay5→130，差30 不确定35，区间[-5,65] 跨零→uncertain；2s/4s 峰同 12.5%，逆映射回原时刻；EMG 污染不改 mapping_digest；仅2有效重复→unavailable；污染/sync/非单调/19 个未冻结参数均进入诊断。
- A13: 反/正交 180/90°，缩放/镜像角度差 0，零骨段 None/confidence0；12次 9达标2偏短1遮挡→9/11 达标、11/12 覆盖；+2 failed_attempt 不改分母，dup 合1，全遮挡 coverage0/rate null，空集两者 null；半程对自身 target achieved 60°，遮髋仍测肘角 120°。
- 三种 MDF / 时间轴 / ROM：见 `special_checks.json`；样本经 process_emg→phase_features 逐字段复现，86 envelope 点 10325..11175 保留，Welch 窗 10300/10556 不动，只加 progress [0,50] 与窗 progress；A13 37 帧原生 0..1200 逐值不变。
- A10-04: 旧 14D LR 拒新 welch MDF；B5 2.0.0 新 21 权重（20 LOSO+1 full），与旧105无 SHA 交集、旧权全部仍 match；3125 无IMU段 LOSO 错1037/acc .66816/macro-F1 .662298；同折 A07-plan control 错855/acc .730539 vs 旧 .733375；覆盖 plan/noIMU/split=100%，start 3125/3173、double 3077/3173；nested_a08_retraining=false。
- A11-B5: 真 A13 37帧→1候选→A09 event_unit1 sources arm-ring+video-cam-1→A10 保存 curl→A11 零轴 axis_degenerate 用 vision turn600/quality .95→[0,600)/[600,1200) pending，A01 records valid；`a11_elbow` 无 break metadata 的限制保留；A11-03 B5 3106 段数值与 B4 相同（SHA 一致）。
- **A18-B4-D01 已关闭**：A09-B5 修 to_a00_notice；affected_ids/reason/revision_time_ms/set_revision 全存在；RevisionLedger 和 build_pipeline 两次 applied，活跃叶仍 rep-m；旧13项仍 11 pass/2 blocked，H01–H07 仍 7/7。

## 阻塞 / 未完成 / 限制

| 编号 | 子项 | 状态 | 原因 | 缺口上游 |
|---|---|---|---|---|
| A09-04 | A09_04_real_A15_bilateral_receipt | blocked | A15 配对回执仍未交付（第六批）；本轮只完成真实 A13 候选去重，不冒充 A15 同步训练/回执重放 | A15 真实双侧配对回执; 同步训练汇总事件真实输出 |
- **no-real-video-keypoints**：E/R/D 无真实视频/关键点/真实摄像头；A13 37 帧等为确定性合成，A11/A09 回接仅模块接口证据；不能报真实视觉或四阶段性能。（A13/A11/A06/A07/A12）
- **vqf-not-installed**：官方 vqf 未安装；A06 gravity_reference 可用，四元数/偏航/动态姿态未由真 VQF 运行；状态机测试用的是测试替身 IntegratingTestBackend，不得混为 VQF。（A06）
- **A11-four-stage-unvalidated**：完整四阶段没有独立标签，A11-03 仅核对 3106 单点换向 MAE；A13 视觉只给 pending 粗二分，未跑到四阶段验收。（A11/A13）
- **A09-15-bilateral-not-delivered**：A15 真实双侧配对回执/同步训练仍属第6批，A09-04 只有 A13 候选去重回接通过；A09 未注册 runtime，无在线因果。（A15）
- **A10-nested-a08-limit**：B5 部署备用 LOSO 使用了 A08 subject-OOF 保存边界，nested_a08_retraining=false；分类器每折未见 held-out 人，但边界未在 A10 折内嵌套重训，可能乐观。（A10/A08）
- **real-device-t1-and-thresholds**：真实设备/阈值/同步误差标注/T1 实时性能/端侧 JS/A17 导出均未验证；A06 VQF 缺包；A12 A13 阈值/质量启发式未校准；A10 端侧侧未运行。（A12/A13/A07/A06/A00/A17）
- **A16-A14-and-runtime**：A16 目标/参考真实消费者、A14 后续、A15/A06/A07/A12/A13/A09/A10/A11 的 A00 runtime ModuleBinding 与 A01 冻结接口/模型清单扩展未完成。A14/A16 本批未运行。（A16/A14/A00/A01）
- **A06-review-negative-gain**：A06 同折同段复判 0/20 折正增益（基 1184 正确/55 错，428 conflict flag），不启用覆盖；A10 主判保留；不作为正增益建议。（A06/A10）

## 最小失败样例

本轮 **0 个 fail 子项**，`minimal_failure_examples=[]`（没有发现需最小复现的失败）。唯一未完成编号 A09-04 为 blocked（A15 未交付），不是 fail；A18-B4-D01 旧缺陷已在 batch4_regression 中关闭。

## 证据与重跑

- 逐项 expected/actual/tolerance/first_deviation/evidence path+sha：`results_by_id.json`；完整：`batch5_result.json`。
- 三种 MDF/时间轴/ROM：`special_checks.json`；阻塞与限制：`blockers.json`；证据：`evidence_index.json`。
- 复现：`PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A18/batch5/run_batch5_acceptance.py`
- 第4批评测更新：`experiments/A18/batch4/run_batch4_acceptance.py` 已刷新，旧缺陷关闭、`batch4_regression` 在 `batch5_result.json`。
- 上游重跑：A06 73 / A07 73 / A12 86 / A13 63 / A09 90 / A10 71 / A11 68 / 全库 971 passed；A18 batch5 新 11 passed。
