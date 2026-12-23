"""A02 数据接入与时钟同步的稳定错误类型。

所有错误都有 ``code``（供诊断/日志使用的稳定字符串）与中文可读消息。
异常只表达“这一条输入不可用”；不会偷偷改写调用方状态。
"""

from __future__ import annotations


class AcquisitionError(Exception):
    """A02 所有错误的基类。"""

    code = "acquisition_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class SMB1DecodeError(AcquisitionError):
    """一条 SMB1 文本行不是可用的 v1 块。"""

    code = "smb1_decode_error"

    def __init__(self, code: str, message: str, *, preview: str | None = None) -> None:
        super().__init__(message, code=code)
        self.preview = preview

    def to_dict(self) -> dict[str, object]:
        return {"code": self.code, "message": self.message, "preview": self.preview}


class _CodeFirstError(AcquisitionError):
    """子类统一的 ``(code, message)`` 构造方式。"""

    def __init__(self, code: str, message: str | None = None, **kwargs: object) -> None:
        if message is None:
            message = code
            code = self.__class__.code
        super().__init__(message, code=code)


class ClockFitError(_CodeFirstError):
    """校时拟合输入不足或退化。"""

    code = "clock_fit_error"


class SessionFormatError(_CodeFirstError):
    """输入清单 / CSV / replay JSON 的结构或数值不满足 A02 接入约定。"""

    code = "session_format_error"


class IngestContractError(AcquisitionError):
    """push_block 调用方传入的类型/状态不符合公开接口。"""

    code = "ingest_contract_error"


class IngestStateError(AcquisitionError):
    """状态机内部不变量被破坏（只应发生在实现缺陷）。"""

    code = "ingest_state_error"


__all__ = [
    "AcquisitionError",
    "ClockFitError",
    "IngestContractError",
    "IngestStateError",
    "SMB1DecodeError",
    "SessionFormatError",
]
