# A17 batch7_10（A17-B7C-REPAIR10-R1）· Standards 1-2

只修 u32 回绕 pending release 与 interrupted 可见时刻；D2未做。

- before: gap_passed6/12; early ordered24/swapped0; check7 fail
  `before/wrap_before.json`、`before/visibility_before.json`、`before/verify_before.json`。
- 修复：ingest_state `_nearestPendingSeq`（u32 modular forward min） + `_releaseOnePending`；
  detector_stream `_softResetPath(reason,newStart,resetRest,evidenceAvailableAtMs)`，
  `_finishActiveInterrupted` 用触发证据的 max(availableAtMs)，不固定+100ms。
- after: wrap12/12、early0/0、check15/15; order36/seq36/start45/clock30全过；
  verify10/09/08 fail[]； 新测试5/5；Node129/129（D/work隔离副本）; pytest54;
  replay100:100场,450000包,360000箱,3165候选,0 err/write。
- `after/final_verification_batch7_10.json`; `file_manifest_batch7_10.sha256`.
