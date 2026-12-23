# A06 全库 pytest 早段 collection error 记录（已解决）

- 时间：2026-12-21 06:27（Asia/Shanghai）第一次全库 `pytest -q` 运行。
- 退出码 2，3 个 collection errors（均在 `tests/unit/A08/`）：
  `test_routing_records.py:24 from _helpers import FirstFeatureEstimator`、
  `test_state_machine.py:13 from _helpers import SequenceEstimator`、
  `test_state_streaming.py:20 from _helpers import make_bin_chunk, make_packet_chunk`。
  导入到的是并行新增的 `tests/unit/A07/_helpers.py`（与 A08 既有的 `_helpers` 模块重名）。
- 与 A06 的关系：A06 未改 A07/A08 的任何文件；A06 自己的 73 个测试始终 73 passed。
- 当时排除 `tests/unit/A07` 与 `tests/unit/A08` 后全库 714 → 715 → 719 passed（并行角色持续新增测试）。
- 并行角色随后修复了重名。最新重跑（2026-12-21）：
  `PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q --junitxml=experiments/A06/full_repo_pytest.xml`
  → exit 0，**843 passed in 31.46 s**，JUnit tests=843 failures=0 errors=0 skipped=0；
  日志 `full_repo_pytest.log` / `full_repo_pytest.xml` 已更新为这次绿色结果。
- 排除 A07/A08 的对照：`--ignore=tests/unit/A08 --ignore=tests/unit/A07` → 719 passed in 30.80 s
  （`full_repo_pytest_excl_A07_A08.log`）。
