"""领域异常：所有边界错误的唯一声明处。"""

from __future__ import annotations


class JobPilotError(Exception):
    """所有领域错误的基类。"""


class UnconfirmedFactError(JobPilotError):
    """引用了未确认事实（INV-02）。"""


class FactNotFoundError(JobPilotError):
    """事实不存在。"""


class LLMContractError(JobPilotError):
    """LLM 输出不满足 Pydantic schema；携带原始输出与 trace。"""

    def __init__(self, message: str, *, raw_output: str, trace_id: str) -> None:
        super().__init__(message)
        self.raw_output = raw_output
        self.trace_id = trace_id


class GateBlockedError(JobPilotError):
    """闸门未通过。"""

    def __init__(self, gate: str, reason: str) -> None:
        super().__init__(f"gate blocked: {gate} ({reason})")
        self.gate = gate
        self.reason = reason


class RiskLockedError(JobPilotError):
    """风控锁生效（INV-11）。"""


class DuplicateDeliveryError(JobPilotError):
    """幂等键已存在 delivered 记录。"""


class SchemaValidationError(JobPilotError):
    """抽取/配置 schema 校验失败。"""
