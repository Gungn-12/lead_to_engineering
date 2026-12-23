# SmartMuscle-Net｜P0 可复算实验包

**更新**　[第二轮验证报告](VALIDATION.md) 补充同容量七模态重训、3.2 弯举原表复算、提前预测 RPE 和应用端研究对照。下面保留第一轮实验范围，涉及历史表来源与应用接入的进展以更新为准。

本目录是在 SmartMuscle 3.2 研究资料之上新增的 **P0 算法对照实验**，不是新的 Android 版本，也没有修改 APP、APK 或原始训练数据。目标是先把“高级网络是否真的比基线好、在什么条件下好、证据能支持到哪一步”用可复算的代码和数字回答清楚。

主报告：[REPORT.md](REPORT.md)。所有数字以 `results/` 下的 CSV/JSON 为准。

## 做了什么

| 用户列出的 P0 | 本实验包的处理 |
|---|---|
| MS-TCN++ 多模态动作分段 | 实现了**因果化、课程重实现**的多阶段膨胀 TCN（深层监督 + 对偶膨胀精修），与 3.2 的 Tiny TCN、单阶段残差 TCN 在同一五折、同一 13 特征下实际训练比较。不是官方 MS-TCN++ 代码，也不声称离线非因果精度。 |
| 质量感知 Cross Attention 融合 | 实现轻量 `QualityAwareCrossModalNet`：三个独立因果编码器，每个 100 ms 时刻在三个模态 token 间做多头注意力，可靠性权重进入 attention logits/value。做了无质量门控、早融合+同分布增强、干净早融合、质量监督(QCA-sup)等消融，并做缺失/噪声压力测试。**结果：架构+增强的鲁棒性成立；学到的软质量门本身未见抗噪增益。** |
| 七组模态统一消融 | 现有七组检测在 `事件匹配明细.csv` 中重新统计，并补上按受试者配对的 Bootstrap 区间。没有重训旧七组检测器。 |
| Bootstrap 置信区间 | 对七组事件检测/双边界 F1/边界误差按 20 名受试者做配对重抽样；对疲劳 OOF 指标同样按受试者重抽样。 |
| RPE 疲劳预测基准 | 以 300 个组为独立样本（不是 36 万/7.2 万窗口），做 20 折 LOSO。包括 Dummy、Ridge、Random Forest、Extra Trees、HistGradientBoosting、XGBoost；另做轻量集合 TCN 与 PatchTST 风格小模型。组末 RPE 仍只是主观评分，不是独立疲劳金标准。 |

未在本轮完成、也不应伪装成完成的：独立逐帧人工标注验证、TS2Vec 自监督预训练、ST-GCN 视觉质量识别、ICC 重复测量、真实硬件多设备联调、把新网络部署进 APK。

## 数据口径

- 范围：20 个编号 × 5 个动作，共 100 场；每场 360 s；3,173 次原计划重复；300 组。
- 时间格：每场 3,600 个 100 ms 窗（25 ms 以上原始采样先汇入同一窗），所以五个动作共 **360,000 个窗**。此前“72,000 窗”只对应 20 场弯举。
- 标签：原资料的**计划**阶段。`start < t <= ecc_start` 为向心(1)，`ecc_start < t <= pause_start` 为离心(2)，其余（含底部间歇、组间休息）为休息(0)。不是独立逐帧标注。
- 输入：每窗只使用该窗或过去的采样。
  - EMG 500 Hz → 50 点/窗：log RMS、log MAV、符号变化比例。
  - IMU 100 Hz → 10 点/窗：三轴角速度均值、角速度向量模、角速度样本 RMS 范数、三轴加速度均值。
  - FLEX 50 Hz → 5 点/窗：窗均值、相对上一窗的差分。
- 标准化：每个外层折只用训练受试者统计量，再截断至 ±6。测试受试者从不参与标准化。
- 划分：按编号排序后 `编号索引 % 5`，同一受试者的五个动作永远在同一折；5 折合起来正好是 20 人的外层留出预测。统一划分与 3.2 的 `temporal.py` 相同。没有按折调超参数。

## 模型（`smnet/models.py`）

1. `TinyCausalTCN`：延续 3.2 的 4 层 16 通道因果膨胀卷积，输入换成 13 维全动作特征。它用于检验“小模型够不够”，不是旧 6 特征弯举结果的严格复现。
2. `ResidualTCN`：48 通道、6 个残差块，膨胀 1…32，dropout 0.2，约 84k 参数，是单阶段对照。
3. `CausalMSTCNPlusPlus`：3 个阶段、每阶段 6 块、48 通道。第 1 阶段用递增膨胀；后两阶段以“原始特征 + 上一阶段 softmax”为输入，使用递增/递减膨胀并行的对偶膨胀残差块。每阶段都有交叉熵深监督（权重 1:0.6:0.4）。所有卷积仅左侧补零。它是 MS-TCN/MS-TCN++ 思想的课程化因果实现，**不是论文官方模型**。
4. `QualityAwareCrossModalNet`：EMG/IMU/FLEX 各自 4 层因果残差编码器（48 维）；一个逐时刻的质量头根据标准化特征、幅值摘要、时间差分能量和可用掩码输出 q∈[0,1]。多头注意力在每一时刻的三个模态 token 间进行，`log(q_source)` 加到注意力分数上，编码器输出也乘 q。融合 token 过 4 层因果残差时序头输出 3 类。`use_quality=False` 时只使用硬可用掩码，作为“同增强、无学习门控”的消融。

训练增强（`early_aug`、`cross_aug`、`qca`、`qca_sup` 同一分布）：每个样本的每个模态以 0.12 概率整体置零并标为不可用，以 0.20 概率加入 σ∈[0.3,1.2] 个标准差的标准化特征空间高斯扰动。未对测试集或原始数据做增强。`qca_sup` 额外对质量头加 0.15×BCE 监督（clean=1，missing=0，noise=1/(1+σ²)），用于检验软质量门是否能被训练成降权噪声。

压力测试只在评估时使用：`missing_*`（该模态置零且可用掩码=0）、`only_*`（仅保留一个模态）、`noise_*`（给该模态的标准化特征加固定 σ=1.0 的确定性高斯噪声，可用掩码仍为1，和每个模型一致）。这些是**合成受控扰动**，不能替代真实掉线、运动伪迹和重戴实验。

## 快速复现

在有 Python 3.10+、Node 不需要的普通 Python 环境即可。CPU 可跑，CUDA 明显更快；本机实际使用 Python 3.10.11、PyTorch 2.6.0+cu124、NumPy 1.25.2、pandas 2.x、scikit-learn、scipy、xgboost 3.2.0。

```powershell
cd "06_算法研究与复算/SmartMuscle-Net"
$env:PYTHONPATH = (Get-Location).Path
python -m smnet.data                       # 15 s 左右；生成 cache/，不修改原始数据
python -m smnet.train_seg --run tiny --device cuda
python -m smnet.train_seg --run residual --device cuda
python -m smnet.train_seg --run mstcn --device cuda
python -m smnet.train_seg --run early_aug --device cuda
python -m smnet.train_seg --run cross_aug --device cuda
python -m smnet.train_seg --run qca --device cuda
python -m smnet.train_seg --run qca_sup --device cuda
python -m smnet.aggregate_seg
python -m smnet.bootstrap_boundaries
python -m smnet.fatigue
python -m smnet.fatigue_neural --device cuda   # 如无 xgboost 会跳过可选树模型
python -m unittest discover -s tests -v
```

`--device cuda` 可改成 `cpu`；不写默认自动选。`--folds 0` 可单折运行；每折结束后保存 `results/segmentation/folds/{run}_fold{k}.json` 和预测，`aggregate_seg.py` 汇总。训练超参数在 `smnet/train_seg.py` 的 `RUN_SPECS` 中固定。重新训练会覆盖同名折结果，如需保留对照请先复制结果目录。

## 文件导航

| 文件 | 作用 |
|---|---|
| `smnet/config.py` | 数据路径、特征名、折数、随机种子 |
| `smnet/data.py` | 原始 CSV → 100 ms 三模态张量缓存；标签定义；特征标准化 |
| `smnet/models.py` | Tiny/Residual/因果 MS-TCN++ 风格网络、质量门控跨模态注意力 |
| `smnet/train_seg.py` | 五折训练、深监督、增强、压力条件评估 |
| `smnet/aggregate_seg.py` | 外层折预测汇总、混淆矩阵、边界指标、受试者 Bootstrap |
| `smnet/metrics.py` | 帧级指标、类型感知边界匹配、边界 F1/MAE、簇 Bootstrap |
| `smnet/bootstrap_boundaries.py` | 旧七组事件匹配明细的配对受试者 Bootstrap 与假设检验 |
| `smnet/fatigue.py` | 300 组级 RPE 基准、嵌套组内选择 Ridge alpha、树模型、LOSO、簇 Bootstrap |
| `smnet/fatigue_neural.py` | 每组重复序列的轻量集合 TCN 与 PatchTST 风格小编码器 |
| `results/segmentation/` | 每个模型的汇总、每折、每个受试者、压力测试 CSV/JSON |
| `results/predictions/` | 每个模型的留出折预测与 OOF 标签数组（可用 NumPy 复算） |
| `results/bootstrap/` | 七组 Bootstrap 单组区间、两两差、主要假设结果 |
| `results/fatigue/` | 组表、RPE OOF 预测、指标、配对比较、Ridge alpha |
| `REPORT.md` | 实际结果、结论、证据边界和下一步 |

## 边界声明

所有结果是这份仓库提供的计划标签和信号上的**内部对照**。它没有独立人工逐帧标注、没有新受试者、没有不同负荷/重戴/缺电极/丢包真值，也没有把 RPE 校准成客观疲劳。质量门控的合成缺失/噪声结果只说明工程鲁棒性趋势。任何新模型在通过独立验证、跨设备验证和端侧延迟/内存/耗电测量前，不应进入 APP 直接给训练建议，更不能当作医疗诊断。
