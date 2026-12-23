# A17 batch7_11（A17-B7C-REPAIR11-R1）· Standards 1-3

- fix: interrupted candidate available = max(old last available, onset, event time, end, trigger evidence); no fixed offset.
- isolation: D/work full copy (source+tests+experiments except D and old work; scratch real copies); original 26 scratch files size/mtime_ns/sha unchanged.
- test19 variable arrival corrected to 844ms cycle; new test20 5 tests, pytest_a17_batch7_11 3.
- after: time72 invalid0 (all before_event/onset/end=0); gap30; verify11/10/09 passed; order36 seq36 start45 clock30;
  Node134/134 (work, 0 skip), pytest57; replay100 100/100 450000/360000/3165 0 err/write; CLI mode30 round3 18 round2 33 7a86 7b29 7c23 export16.
- evidence: after/final_verification_batch7_11.json; manifest file_manifest_batch7_11.sha256 (803).
