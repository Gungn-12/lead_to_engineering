# models/A08 · 多路径活动检测模型

版本 **A08-B3-R1**, contract **1.0.0**。两个 profile 的特征/模型/目录/清单**严格分开**：

* `offline_baseline/1.0.0/`：历史 `复算.py` 对齐（含 +2/+4 未来 400 ms 窗口），
  只用于离线对照；`streaming_eligible=false`。**禁止**载入 T1 状态机。
* `causal_streaming/1.0.0/`：只用 -8..0 箱后向特征、前 50 箱 warmup 的独立重训模型；
  `streaming_eligible=true`。

每 profile：`loso/<fold_id>/<mode>/{model.joblib,model_card.json}`（20 折×7 模式=140）
与 `deployment_full/<mode>/`（全 100 场拟合 7 个；不参与 LOSO 评估，**不是**折内
模型）。`manifest.json` 根与子清单记录 294 张卡的 SHA-256、阈值、维度、种子、
数据/特征版本、抽样表摘要、依赖版本、文件摘要；`specs/feature_spec.json` 是
列名/单位/偏移逐列规范。`manifest.sha256_validation.failed=0`（已核验）。

入口：`smartmuscle.detection.load_detector_model(dir, verify=True)`；模型卡里
`thresholds` 是因果版必须使用的 `enter/exit/confirm_frames`（每折从训练侧
inner holdout 选择）与训练元数据。`feature_names` 必须与
`smartmuscle.detection.feature_columns(profile, mode)` **逐列一致**，不可按名称重排。
`offline_baseline` 的 `model.joblib` 若被传给 `DetectorState` 会抛
`offline_model_not_streamable`。

复现/重训：见 `docs/modules/A08.md §8` 与 `experiments/A08/run_evaluation.py`。
复现种子 20261130；模型卡 `training.sampling` 记录 100×240 table/row sha256。
A17 用 `deployment_full` 作为可导出源；仍须保留 `profile=causal_streaming` 与
`warmup_bins=50` 的时间约束。完整 A17 导出/加载约束见
`models/A08/A17_model_spec.json` 与 `docs/modules/A08.md §10`。
