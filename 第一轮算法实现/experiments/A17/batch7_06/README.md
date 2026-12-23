# A17 batch7_06 · Standards 1（A17-B7C-REPAIR6-R1）

只修时钟区间重叠、回拨、乱序（source-order cohort）；D2 未做。
`before/clock_before.json` == review `clock.json`；30组12等→ after `clock_after.json` 30/30等。
`before/regression_before_fix.log`: 3 fail /0 pass → `after/regression_after_fix.log`: 4/4。

- cut51 −5ms: ordered/reversed both 52 boxes + [5000,5100) interrupted, wm5295; baseline ordered unchanged.
- 18组负跳、cut7/51、缺EMG/IMU all equal; control 0/+1000 unchanged; real availability box50 6100 vs6200 kept.
- `after/verify06_after.json`: clock30/30, A17 true; final failed=[]（first after capture had A16 withdrawn/cancelled/other_session 4项，parallel fixed）。
- `after/verify04_after.json` / `verify03_after.json`: failed[].
- Node 109/109, pytest41, replay100 100/100; mode30/round3 18/round2 33/7a86/7b29/7c23/export16。
- `after/final_verification_batch7_06.json`；`finalize_batch7_06.py`；`file_manifest_batch7_06.sha256` 442项。
改动仅 `deployment/src/detector_stream.mjs` + 新测试/文档。旧证据保留；未改其他角色/App；未开 takeover。
