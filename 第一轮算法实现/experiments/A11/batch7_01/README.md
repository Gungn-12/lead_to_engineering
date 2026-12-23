# A11 第七批返修第一轮 · P6 恢复真实回归

只处理 `reports/codex_review/batch7_01/返修指令.md` 的 A11 段与核验 P6；评审目录只读，
没有改上游或启动其他角色。原先 A11 集成测试两次硬编
`A09-B5-R1`，而实测 A09 已是 `A09-B6-R1`，唯一回归失败。

## 修复

仅改 `tests/unit/A11/test_a11_batch5_integration.py`：移除两个旧 patch pin，改为
A01 契约版本一致性、A09 公共能力 + 当前真实 `RepetitionEvent.to_record()` 的
`validate_record`、A10 五类词表与真实 `predicted_class` payload 能力、A13 公共
入口/`a11_elbow` 必需字段和现有路行为校验。保留原行为断言，没有 skip/xfail。

## 最终复测（本轮）

| 检查 | 结果 |
|---|---|
| P6 修复前单用例 | 1 failed in 0.84 s，旧 pin 与 A09-B6-R1 不符 |
| P6 修复后单用例 | 1 passed in 0.86 s |
| A11 整组 | **69 passed，0 failed，0 skipped，0.92 s** |
| Ruff（修改的测试文件） | All checks passed |
| 本轮全库 | 未运行（返修范围只要求 A11 整组） |

## 实测上游与复跑

contract 1.0.0；A11-B5-R1；**A09-B6-R1**；A10-B5-R1；A13-B5-R1。
`upstream_snapshot.json` 记录 A09/A10/A13 的 Python 源码树 SHA；本轮 A11 整组通过
对应 A09 tree `d01f8936...de4f4`。**本轮无需再复跑**；若 A09 后续返修改变该
tree SHA 或公开契约/能力面，必须先重跑 A11 整组再交 A00/A18。

## 证据

- `p6_before.log`：P6 失败原始日志；`p6_after.log`：首个失败用例修复后通过。
- `a11_group_after.log`、`pytest_results.xml`：A11 整组 69 passed。
- `versions_before.txt`、`versions_after.txt`、`upstream_snapshot.json`。
- `result_for_a00.json`：可直接转交 A00 的结构化结果。
- `scope_audit.json`：A11 本轮只写授权路径；A17 并行返修文件不归 A11。
- `file_manifest.sha256` / `manifest_check.log`：当前 A11 文件摘要。

未改 `smartmuscle/phase/` 业务实现；历史 batch5 证据和旧清单保持只读。
