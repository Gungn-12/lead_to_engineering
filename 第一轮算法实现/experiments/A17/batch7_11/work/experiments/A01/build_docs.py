"""Generate the machine-derived object dictionary from the committed schema."""

from __future__ import annotations

# ruff: noqa: E402
import sys
from pathlib import Path
from typing import Any


E = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(E))

from smartmuscle.core.schema import CONTRACT_VERSION, load_contract_schema, record_definition_name
from smartmuscle.core.validation import RECORD_TYPES


OWNERS: dict[str, tuple[str, str]] = {
    "exercise": ("业务计划/目录输入", "动作定义变更时新增修订；不影响历史观测。"),
    "variant": ("业务计划/目录输入", "变式定义变更时新增修订；不影响历史观测。"),
    "session": ("场次控制面登记（A00 只存引用）", "新场次用新 id；结束不得改写历史区间。"),
    "set": ("组控制面登记；计划来自输入", "新组用新 id；计划字段不代表观测结果。"),
    "user_goal": ("用户目标输入", "新目标用新 id 或新 revision；不覆盖观测/预测。"),
    "repetition": ("A09 独占重复与计数", "父段被替代后 countable=false；新 revision 或拆分叶子用新 id。"),
    "phase": ("A11", "换向/边界重算产生 pending 或新 revision；被替代段失效。"),
    "rest_interval": ("A09/A11 边界协同", "下一次启动前保持 pending；不得把间歇当 phase。"),
    "prediction": ("产生预测的模型角色（A10/A14/A16 等）", "新模型/特征重建新事件；不写回观测。"),
    "device": ("A02 设备目录", "换设备/换型号用新 id；历史记录保留。"),
    "binding_segment": ("A02 绑定登记；A04 提供 calibration 引用", "换人、换位、换朝向必须开新段；同设备活动区间不重叠。"),
    "clock_segment": ("A02 时钟与同步", "校时回退/重置必须新 clock_segment；旧段有效区间半开，不得重开。"),
    "signal_stream": ("A02", "新时钟段/新 binding/新通道另建流；stream 与其 clock/binding 一致。"),
    "signal_slice": ("引用方/证据产生者（A02 原始流只读）", "跨 clock/continuity 的拼接拒绝；新片段用新 id。"),
    "gap": ("A02", "确认缺口后切 new continuity；缺口不可被窗口填平。"),
    "calibration": ("A04", "新标定版本使用新 id/新 revision；binding 变更后旧 cal 不可沿用。"),
    "coverage_boundary": ("A02", "新 clock 或 continuity 重建水位；同一连续段右界只增不减。"),
    "watermark": ("A08 路径级选择（A02 提供分量）", "session/path 分键；同一签名不可倒退，新签名关闭旧签名。"),
    "capability": ("A00 能力路由投影；证据由相应模块", "设备/绑定的能力状态变化用新 revision；不可把 SUPPORTED 当已验证算法结果。"),
    "quality_flag": ("A05 及相应质量证据模块", "新质量问题或清除用新事件/revision；不修改历史质量结论。"),
    "candidate": ("检测路径 A08/A13/A09 产生者", "被 supersede 的候选 countable=false；确认不等于 A09 的最终计数。"),
    "evidence": ("产生该证据的模块", "只追加；重新计算产生新 revision；缺席要 status+reason。"),
    "metric": ("由 metric_key 对应的产生模块负责", "重算/模型版本变化产生新 revision；缺测保留 null+reason。"),
    "reference_snapshot": ("A16", "每个 as-of/revision 冻结；后续参考更新不得回写旧快照。"),
    "feedback": ("A16", "历史提示只追加；修订通过新事件；不得就地改写旧提示。"),
    "revision_event": ("产生修订的角色 + A00 审计登记", "只追加审计；同一目标 revision 单调。"),
    "measurement": ("A19 或独立测量模块", "独立测量无 rep_id；新测量新 id，不反推重复。"),
    "support_window": ("A19", "只读支撑窗；无秤时 unavailable+reason，不得填零。"),
    "bilateral_group": ("A15；A09 负责汇总不双计", "一个 group 绑定两个成员；成员边界保留，确认组只算 1 个事件单位。"),
    "model_manifest": ("A17 模型导出；A07/A10 定义特征", "权重/特征/作用域/配置变化用新 manifest id 或新版本；不兼容路径拒绝。"),
}


def _type_label(spec: dict[str, Any]) -> str:
    if "$ref" in spec:
        return spec["$ref"].rsplit("/", 1)[-1]
    if "const" in spec:
        return f"const {spec['const']!r}"
    if "enum" in spec:
        vals = ", ".join(str(v) for v in spec["enum"])
        return f"enum[{vals}]"
    value_type = spec.get("type")
    if isinstance(value_type, list):
        return " | ".join(value_type)
    if value_type == "array":
        return "array<" + _type_label(spec.get("items", {})) + ">"
    if value_type == "object":
        additional = spec.get("additionalProperties")
        if isinstance(additional, dict):
            return "map<string," + _type_label(additional) + ">"
        if additional is not False:
            return "object (自由扩展)"
        return "object"
    return str(value_type or "unknown")


def _nullable(spec: dict[str, Any]) -> str:
    t = spec.get("type")
    return "是" if isinstance(t, list) and "null" in t else "否"


def _unit_label(key: str) -> str:
    if key.endswith("_ms"):
        return "会话时间 ms"
    if key.endswith("_us"):
        return "设备 µs 字符串"
    if key in {"band_hz", "sampling_rate_hz"}:
        return "Hz"
    if key in {"quality", "min_quality", "score", "confidence", "coverage"}:
        return "无量纲 [0,1]"
    if key == "rate":
        return "无量纲（>0）"
    if key in {"window_samples", "overlap_samples", "sample_count", "start_sample_index", "end_sample_index"}:
        return "samples"
    if key in {"sample_index", "sequence", "ordinal", "from_revision", "to_revision", "revision"}:
        return "计数"
    if key == "unit":
        return "Unit 枚举"
    return "—"


def _escape(text: Any) -> str:
    if text is None:
        return "—"
    return str(text).replace("|", "\\|").replace("\n", " ").strip() or "—"


def _table(definition: dict[str, Any]) -> str:
    required = set(definition.get("required", []))
    props = definition.get("properties", {})
    lines = ["| 字段 | JSON 类型 | 必填 | 可空 | 单位/坐标 | 说明 |", "|---|---|---:|---:|---|---|"]
    for key, spec in props.items():
        lines.append(
            "| `{}` | {} | {} | {} | {} | {} |".format(
                key,
                _escape(_type_label(spec)),
                "是" if key in required else "否",
                _nullable(spec),
                _escape(_unit_label(key)),
                _escape(spec.get("description")),
            )
        )
    return "\n".join(lines)


def main() -> None:
    schema = load_contract_schema()
    defs = schema["$defs"]
    out = [
        f"# SmartMuscle 契约 v{CONTRACT_VERSION} · 对象字典",
        "",
        "本文件由 `experiments/A01/build_docs.py` 从已提交的 `contracts/v1/schema/contract.schema.json` 生成；",
        "JSON Schema 是机器可读规范，`contracts/v1/INTERFACES.md` 是入口与语义规范。",
        "",
        "## 读法",
        "",
        "- 所有记录都含 `schema_version`, `record_type`, `id`, `revision`；`revision` 从 1 起，是记录粒度。",
        "- `_ms` 是会话时间轴上的半开区间/时刻，类型为 JSON number，范围 `[0, 2^53-1]`。",
        "- 所有 `*_us` 字段均为十进制字符串（如 `\"9007199254740993\"`），不可用 JS `Number` 存储；",
        "  用 BigInt 或 Python `int` 解析。它们是设备时间，不是会话时间。",
        "- `可空=是` 表示 JSON 值可以是 `null`；`必填=否` 表示键可省略。可空和可省略是两件事。",
        "- “事件记录”含 `source_ids`, `event_time_ms`, `available_at_ms`, `revision_time_ms` 四项；",
        "  三个时间相同时仍须分别写出（分别表示发生、可见、提交）。",
        "- 本表“约定所有者/失效边界”是 A01 冻结的对象语义；实际运行时可变状态的持有者见 INTERFACES.md。",
        "- 所有记录禁止未知字段（`additionalProperties:false`）；帮助类型不单独落盘，作为嵌套对象出现。",
        "",
        "## 记录类型、约定所有者与失效边界",
        "",
        "| record_type | 约定所有者 | 重置 / 失效 / 不重用边界 |",
        "|---|---|---|",
    ]
    for record_type in sorted(RECORD_TYPES):
        owner, lifecycle = OWNERS[record_type]
        out.append(f"| `{record_type}` | {owner} | {lifecycle} |")

    out.extend(["", "## 记录字段", ""])
    for record_type in RECORD_TYPES:
        def_name = record_definition_name(record_type)
        definition = defs[def_name]
        out.extend(
            [
                f"### `{record_type}`",
                "",
                definition.get("description", ""),
                "",
                _table(definition),
                "",
            ]
        )

    out.extend(["## 公共嵌入对象", ""])
    for name in ["Interval", "Uncertainty", "MetricScope", "FeatureSpec", "SnapshotEntry", "Plan"]:
        definition = defs[name]
        out.extend(
            [
                f"### `{name}`",
                "",
                definition.get("description", ""),
                "",
                _table(definition),
                "",
            ]
        )
    destination = E / "contracts" / "v1" / "OBJECT_DICTIONARY.md"
    destination.write_text("\n".join(out).rstrip() + "\n", encoding="utf-8")
    print(f"wrote {destination} ({len(out)} lines)")


if __name__ == "__main__":
    main()
