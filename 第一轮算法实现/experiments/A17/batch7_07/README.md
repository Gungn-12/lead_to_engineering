# A17 batch7_07（A17-B7C-REPAIR7-R1）· Standards 1

只修首包单路缺失叠时钟跳变/乱序导致的源序原点错位；D2未做。
`before/start_before.json`==review `start.json`; 21/45→ after/start_after.json 45/45。
`before/regression_before_fix.log`:3 fail → after/regression_after_fix.log:3/3。

- 根因：首见 sample_index_start 从0起→用解码源 seq_start*1000/fs_hz 成 cohort，源序升序消费。
  cut52 omit emg −5/+1000 both 53/54箱 [5100,5200) interrupted；cut52 −100/归零、IMU对称 all equal。
- 45 ordered baseline unchanged; 30/30 clock; cut52 emg−5 box51 available 6200 vs6300 preserved; repeat finalize idempotent.
- verify07 after: A17两项+control全true；首次 after capture 7项其他角色失败，最终 capture failed=[]（并行已完成，recorded not fixed by A17）。verify06/04/03 failed=[]。
- Node112/112, pytest44, replay100 100/100; mode30/round3 18/round2 33/7a86/7b29/7c23/export16。
- `after/final_verification_batch7_07.json`; `file_manifest_batch7_07.sha256` 482项。
