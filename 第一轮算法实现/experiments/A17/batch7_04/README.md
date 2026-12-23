# A17 batch7_04 · Standards 1–2（A17-B7C-REPAIR4-R1）

只修必需通道局部连续边界/实际时间分批，和可选 FLEX 回拨快照；D2 未做。
`before/stream_node_before.json` == review `mixed_stream.json`。
`before/regression_before_fix.log`: 5 fail/1 pass → `after/regression_after_fix.log`: 6/6。

- `after/stream_node_after.json`：emgGapOrdered==Reversed（wm1900，warmup 6/17/18，boxes相同，gaps1）；
  IMU 先断对称测试同；flexReset detector.flex=100=ingest.flex，emg/imu300，wm300，gaps0。
- `after/verify_after.json`: A17.required true, diagnostic true；failed 仅 A09 4 项（其他角色）。
  `after/verify_batch7_03_after.json`: failed[]。
- `after/node_test_after_fix.log` 105/105；`pytest_after_fix.log` 38；`replay100_after.json` 100/100；
  `after/{mode,round3,round2,7a,7b,7c,export_check}`。
- `after/final_verification_batch7_04.json`；`finalize_batch7_04.py`；`file_manifest_batch7_04.sha256` 402 项。

改动仅 `deployment/src/detector_stream.mjs` + 两个新测试/文档。旧证据保留；未开 takeover；
未改 App/A09/A16/A00；未做 A19/真机。
