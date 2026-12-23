# A17 batch7_08（A17-B7C-REPAIR8-R1）· Standards 1

只修独立 seq 起点/u32 回绕/乱序；D2 未做。
`before/seq_before.json`==review seq.json; 16/36→after/seq_after.json 36/36。
before copied live verify: exit1, A17四个group false → after live verify failed=[] exit0。

- 修复：`detector_stream` 每通道以首见 `anchor=round(t0_us*fs/1e6)` 标定 `origin=u32(seq-anchor)`；
  `sourceOrderMs=u32(seq-origin)*1000/fs` 为共同源序；按源序 cohort 先旧段再 reset/warmup。
- after: 36组全等；delta0 flushed、非零 interrupted；full boxes/段/state/warmup边界同；
  cut51 EMG+50 −5 两边 [5000,5100) interrupted wm5295；availability box50 6100 vs6200 retained；
  repeat finalize idempotent；verify07/06/04/03 failed=[]；start45=45/45; clock30=30/30。
- Node117/117, pytest48, replay100 100/100; mode30,round3 18,round2 33,7a86,7b29,7c23,export16。
- `after/final_verification_batch7_08.json`; `file_manifest_batch7_08.sha256` 532项。
