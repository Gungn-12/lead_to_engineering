# experiments/A12 — 启动时差与同进度对齐证据

版本 **A12-B5-R1** · 配置 **A12-CFG-B5-R1** · 契约 1.0.0 ·
证据等级 **确定性合成 + A11 真实历史分相调用 + A07 保存合成样例特征**（离线 T4 形整合，
**不是真机独立实测、不是 T2 在线、不是端侧、不是论文 LCH 复现**）

## 文件

| 文件 | 作用 |
|---|---|
| `minimal_example.py` → `minimal_example_output.json` | 三入口最小可执行调用（EMG 104/–4=100，IMU 135/–5=130，差 +30±35 → uncertain；2 s/4 s 峰同为 12.5% 进度） |
| `required_checks.py`（名为 `verify_required_checks.py`）→ `required_checks.v1.json` | 任务书 §3 三条必交判定的输入/预期/实际/容差；C1/C2/C3 全 pass |
| `build_integration_sample.py` → `integration_sample.v1.json` | 三速度合成运动学 → **真实 A11** `turn_candidates/resolve_phases` → `fit_progress` → 用 **A07 保存样例** `experiments/A07/samples/a12_phase_feature_sample.v1.json` 做 `project_features`；验证 A11 turn 11200 对齐 A07 phase end、值未重算、谱窗进度 |
| `diagnostics_garch_noise_step.json` | GARCH 实验路径在高斯噪声阶跃下的已诊断限制（点式 z 无持续越阈；不是默认检测器） |
| `minimal_failures.json` | 开发期最小失败输入与首个偏差：GARCH α=0.05 上限 2.0<3、A11 turn +20 ms、A07 包络首点不是 phase 起点、两次重复拒绝等 |
| `logs/pytest.log` / `logs/pytest_results.xml` | A12 单测 86 passed（JUnit） |
| `logs/full_repo_pytest.log` / `logs/full_repo_pytest.xml` | 全库回归 **929 passed**（A12 86 在内） |
| `logs/minimal_example.log` | 最小例 stdout |
| `logs/ruff.log` | `ruff check --no-cache smartmuscle/alignment tests/unit/A12 experiments/A12` → All checks passed |
| `acceptance_map.json` | 任务书验收条目 → 测试节点/证据映射 |
| `file_manifest.sha256` | 本批 A12 全部交付文件 SHA-256 |
| `scope_audit.json` | 只写授权路径的审计（路径清单、计数、无越界声明） |
| `make_manifest.py` | 生成 manifest 与 scope_audit 的脚本 |

## 复现（从 E 执行）

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A12/ -q
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A12/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A12/verify_required_checks.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A12/build_integration_sample.py
ruff check --no-cache smartmuscle/alignment tests/unit/A12 experiments/A12
```

实测：A12 单测 `86 passed`；全库 `929 passed in 30.02s`；required checks `all_passed=true`
（C1/C2/C3）；integration checks 6/6 true；ruff exit 0。

## 限定

- 合成信号是确定性构造（种子/样本时间见脚本）；A07 样例是合成样例数据，A11 分相来自
  合成运动学但由**真实 A11 函数**输出（历史单换向路线，phases 为 `pending`）。
- 没有真机、独立标注集或四阶段独立真值；未测端侧/T1 性能。
- 阈值均为未冻结提案；`parameters_frozen=False`。没有参与 LCH 论文复现声明。
