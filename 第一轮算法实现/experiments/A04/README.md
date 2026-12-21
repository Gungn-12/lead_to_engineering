# experiments/A04 · 证据与复现（第 3 批，A04-B3-R1）

所有脚本从 E 执行，`PYTHONDONTWRITEBYTECODE=1 python3 -B ...`（禁写字节码），
不联网、不启动服务、不写 A04 授权路径之外的文件。

| 文件 | 作用 |
|---|---|
| `build_interface_samples.py` | 用真实实现生成 `samples/*.json`（10 份接口样例） |
| `verify_interface_samples.py` | 从 E 重放 10 份样例并逐字段对拍（之前先交样例） |
| `minimal_example.py` | 最小调用：calibrate → 三种 release decision |
| `historical_first5s.py` | **只读** 历史 SIM01/curl 前 5 s 统计，仅复现对照，不接入 calibrate |
| `historical_first5s_reproduction.json` | 上述只读结果（含源文件 sha256 与索引列不一致记录） |
| `samples/README.md` | 样例索引（先交的五类 + 释放判断三分） |
| `pytest_A04.log` / `junit_A04.xml` | A04 测试日志与 JUnit（由本轮实跑生成） |
| `minimal_example_output.txt` / `verify_samples_output.json` | 实跑输出 |
| `full_regression.log` | 全库回归（确认未破坏既有 A00/A01/A02/A03/A18 测试） |
| `scope_audit.txt` | 授权路径核查（所有 A04 文件都在允许前缀内） |
| `write_manifest.py` | 生成 `scope_audit.txt` 与 `file_manifest.sha256` |
| `file_manifest.sha256` | 本批交付文件 SHA-256 清单（不含自身与 `manifest_check.log`） |
| `manifest_check.log` | 从 E 执行 `shasum -a 256 -c experiments/A04/file_manifest.sha256` 的输出 |

复现命令：

```bash
cd "/Users/huangleran/Desktop/lead_to_engineering/第一轮算法实现"
PYTHONDONTWRITEBYTECODE=1 python3 -B -m pytest -p no:cacheprovider tests/unit/A04/ -q
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A04/verify_interface_samples.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A04/minimal_example.py
PYTHONDONTWRITEBYTECODE=1 python3 -B experiments/A04/historical_first5s.py
```

证据等级：全部 **合成**（synthetic/substitute）；`historical_first5s_*` 是
**只读历史描述性复现**，不是校准验证，也不进入任何预测路径。
未有：真实设备/真人独立实测、重训、端侧、因果回放（本模块不适用，见交接单）。
