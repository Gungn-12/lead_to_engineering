# experiments/A13 — 视觉运动学与行程达标证据

版本 **A13-B5-R1** · 配置 **A13-CFG-B5-R1** · 契约 1.0.0 ·
证据等级 **确定性合成（无真实关键点/视频数据）**

| 文件 | 作用 |
|---|---|
| `synthetic_checks.json` | 28 条合成复核（A13-01/02/03 + 网关 + A09/A11 适配 + 状态机）实际输出 |
| `minimal_example.py` / `minimal_example_output.json` / `minimal_example.log` | 最小可执行调用与固定输出 |
| `reproduce_synthetic.py` | 生成 `synthetic_checks.json` 与 `minimal_failures.json` |
| `minimal_failures.json` | 开发期发现 `A13-DEV-001`（终止极值漏末次候选）与负控最小输入 |
| `acceptance_map.json` | 验收清单 → 测试节点映射 |
| `pytest_results.xml` / `pytest.log` | A13 单测 JUnit/日志（63 passed） |
| `full_repo_pytest.log` / `full_repo_pytest_excl_A06*.log` | 全库回归日志；当前含并行 A06/A07 在制测试时 collect 被 A07/A08 `_helpers` 同名冲突打断；排除 A06+A07 后 `full_repo_pytest_excl_A06_A07.log` 为 697 passed |
| `ruff.log` | `ruff check smartmuscle/vision tests/unit/A13 experiments/A13 configs/A13` |
| `file_manifest.sha256` | A13 全部交付文件 SHA-256 |
| `scope_audit.json` | 范围审计：A13 manifest 只在授权路径内 |
| `make_manifest.py` / `scope_audit.py` | 生成上述两份审计的脚本 |

## 复现（从 E 执行）

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A13/ -q
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A13/reproduce_synthetic.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A13/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B -m ruff check smartmuscle/vision tests/unit/A13 experiments/A13 configs/A13
```

**没有真实关键点/视频数据**：E 与只读 `R/`、`D/` 中未发现关键点或轨迹文件；
本目录所有数值来自确定性合成余弦肘角循环（`tests/unit/A13/a13_helpers.py`），
不填"实测""历史复现"栏。真实模型精度、阈值敏感性、跨人/跨设备泛化未运行。
