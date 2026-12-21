# configs/A13 — A13 视觉运动学与行程达标参数

配置版本 **A13-CFG-B5-R1**（算法版本 A13-B5-R1，契约 1.0.0）。
`vision.v1.json` 由 `smartmuscle.vision.config.load_config()` 读取；
`VisionConfig()` 的默认值与 JSON `values` 完全一致（单测对拍）。

## 这些不是已冻结阈值

所有值 `validation_status` 为示例/未独立校准。没有任何历史视频关键点
可用于在本轮调参，因此不得把它们宣称为临床/部署冻结值。**没有**沿用原
`camera.js` 的 `145°`、`0.8 s` 或"前三次示范定义目标"规则：

| 参数 | 值 | 单位 | 来源 / 状态 |
|---|---:|---|---|
| `min_confidence` | 0.65 | 关键点置信度 [0,1] | 抄自只读原 `camera.js` 第 50 行可见度门槛；未校准 |
| `min_bone_px` | 1e-6 | px | 零/退化骨段保护（分母范数） |
| `max_gap_ms` | 250 | ms | 长间隙切段提案（30 fps 约 7.5 帧） |
| `edge_tolerance_ms` | 250 | ms | 确认 rep 窗两端须被轨迹帧覆盖的容差 |
| `hysteresis_deg` | 10 | ° | 转折/往返确认的回滞幅度（非 145° 门槛） |
| `hysteresis_wrist_ratio` | 0.10 | body_scale 单位 | 手腕高度信号的回滞幅度 |
| `min_visible_frames` | 3 | frame | 报极值所需最少可见样本 |
| `min_rom_coverage` | 1.0 | 比例 | 保守提案：窗内任一帧不可用 → 幅度不明 |
| `min_visible_excursion_deg` | 5 | ° | 可观测幅度下限 |
| `min_visible_excursion_ratio` | 0.05 | body_scale 单位 | 手腕高度可观测幅度下限 |
| `smoothing_samples` | 1 | frame | 默认不平滑（不平移极值） |

`action_contract` 是"已验证机位"白名单：弯举—矢状（侧拍）肘角；侧平举—额状
（正/背）上臂相对躯干；推肩—手腕相对肩高度（正/背或侧拍）；卧推/飞鸟本轮
**没有**已验证机位，一律 `action_view_unvalidated` → 幅度不明。

未获 A00/A01 统一接入前，不在 `configs/runtime/` 写任何内容。
