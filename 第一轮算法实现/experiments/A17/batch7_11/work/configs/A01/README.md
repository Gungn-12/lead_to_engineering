# configs/A01

A01 只在这里维护**契约版本/路径元数据**，不保存任何算法阈值、模型权重或共享运行配置。
`contract.json` 是供 A00/下游读取的路标；实际合法值以 `contracts/v1/INTERFACES.md`、
JSON Schema 和 `smartmuscle/core` 为准。A00 拥有 `configs/runtime/` 且可读本目录。

`contract.json` 中的 `box_ms=100` 是任务书 100 ms 分箱协议的契约提醒，不是 A01
实现的检测器参数；A01 不选择检测阈值、不运行分箱/算法。

