"""A04 输入/状态错误。

约定：

* ``CalibrationError`` 是基类（继承 ``ValueError``）。
* 只有**调用方给错了形状**才抛 ``CalibrationInputError``：缺 binding 字段、
  时间列不合法、不是 Mapping 等。
* 数据质量 / 未标定 / 低信噪比 / 缺口 / 证据冲突**不抛异常**：用
  ``Calibration.status`` / ``RestReference.status`` / ``FlexEvidence.status``
  的 ``invalid`` / ``pending`` / ``unavailable`` 与 ``reason`` 表达，符合
  contract 1.0.0 的“缺测→null + 原因”。
"""

from __future__ import annotations

from typing import Iterable


class CalibrationError(ValueError):
    """A04 所有输入错误的基类。"""


class CalibrationInputError(CalibrationError):
    """Malformed calibration / flex input (shape, types, non-finite numbers)."""

    def __init__(self, code: str, message: str, *, details: Iterable[str] = ()) -> None:
        self.code = code
        self.details = tuple(details)
        suffix = f" ({'; '.join(self.details)})" if self.details else ""
        super().__init__(f"[{code}] {message}{suffix}")


class FlexInputError(CalibrationInputError):
    """Malformed FLEX sample/interval input."""


class CalibrationStateError(CalibrationError):
    """Invalid state transition (e.g. attach calibration for a different binding)."""
