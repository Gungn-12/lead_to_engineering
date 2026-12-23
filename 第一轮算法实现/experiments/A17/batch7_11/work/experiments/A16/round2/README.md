# A16 第 6 批第 2 轮证据（真实 A14/A13/A15 适配 + 严格顺序）

从 E 执行：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A16/round2/build_round2_evidence.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider -q tests/unit/A16/
```

- `build_round2_evidence.py` 用**真实本地** `smartmuscle.performance`、
  `smartmuscle.vision`、`smartmuscle.coordination` 的 dataclass 结果驱动 A16
  新适配器与 `run_coaching_cycle`；输入为确定性合成固定向量，不是实测数据。
- `round2_integration_evidence.json`：A13 RomResult→rom_evidence、A14
  TempoAssessment→tempo_evidence、A13 Trajectory→compensation_evidence/review_rep_from_vision、
  A15 DelayDecomposition→bilateral_onset_evidence，以及严格顺序
  `get_reference → decide_feedback → update_reference` 与疑似合并跳过更新。
- `pytest.log`、`pytest_junit.xml`、`environment.txt`：本轮最终测试日志、
  JUnit 汇总与环境版本。
- `upstream_snapshot.sha256`：本轮读取/依赖的上游文件哈希快照。
- `file_manifest.sha256`：本轮结束时 A16 授权路径全部文件清单。
- 第 1 轮样例在 `../round1/`，保留当时 `A16-B6-R1` 版本串与其历史 manifest；
  不用它校验本轮当前代码。
