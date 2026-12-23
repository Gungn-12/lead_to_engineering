# A17 batch7_09（A17-B7C-REPAIR9-R1）· Standards 1

只修首包缺一路+initial跳变+delta乱序丢候选；D2未做。
before/order_before.json==review order.json; 28/36→after/order_after.json 36/36。
before verify exit1 (A17两项 + A11 other) → after verify exit0 failed=[]。

- Fix: IngestState adds shared source_block_id per pushBlock (pending preserves);
  DetectorState calibrates per-channel origin only from a source block containing all
  required channels (seq_start of that block, u32 relative), no t0 anchor. Multi-source
  uncalibrated batch throws source_order_unresolvable + diagnostic.
- after: 36/36 candidate equal; cut52 difficult swapped [5200,5300) interrupted wm5595;
  delta0 flushed; detailed boxes/segment/state/warmup/candidate/watermark equal; availability
  causal retained; missing IMU 18, wrap+missing36 extension pass; repeat finalize idempotent.
- Node124/124, pytest51, replay100 100/100 (450000/360000/3165, 0 err/write); mode30,round3 18,
  round2 33,7a86,7b29,7c23,export16. verify08 copied after failed=[]; start45 clock30 seq36 pass.
- final_verification_batch7_09.json；file_manifest_batch7_09.sha256 595项。
