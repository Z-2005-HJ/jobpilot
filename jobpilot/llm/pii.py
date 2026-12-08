"""PII 中间件：请求体在进入模型前脱敏，可逆映射只存内存。"""

from __future__ import annotations

import re

from jobpilot.domain.pii import PIIVault, mask_obj, mask_text
from jobpilot.llm.prompts import Msg

__all__ = ["PIIVault", "mask_text", "mask_obj", "mask_messages", "masked_preview"]

# 32 位十六进制是系统内部实体 ID，不是 PII；脱敏时原样保留，避免误伤事实/岗位 ID。
_HEX_ID_RE = re.compile(r"(?<![0-9a-fA-F])[0-9a-f]{32}(?![0-9a-fA-F])")


def _mask_with_ids(text: str, vault: PIIVault) -> str:
    holders: list[str] = []

    def keep(match: re.Match[str]) -> str:
        holders.append(match.group(0))
        return f"__JP_ID_{len(holders) - 1}__"

    protected = _HEX_ID_RE.sub(keep, text)
    masked = vault.mask(protected)
    for index, raw in enumerate(holders):
        masked = masked.replace(f"__JP_ID_{index}__", raw)
    return masked


def mask_messages(messages: list[Msg], vault: PIIVault) -> list[Msg]:
    return [Msg(role=m.role, content=_mask_with_ids(m.content, vault)) for m in messages]


def masked_preview(messages: list[Msg], limit: int = 200) -> str:
    text = " | ".join(f"{m.role}: {m.content}" for m in messages)
    return mask_text(text)[:limit]
