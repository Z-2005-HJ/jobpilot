"""PII 脱敏：在进入日志 / 缓存 / 长期记忆之前完成（INV-10）。"""

from __future__ import annotations

import re
from typing import Any

PHONE_RE = re.compile(r"(?<!\d)(1[3-9]\d{9})(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
ID_RE = re.compile(r"(?<!\d)(\d{17}[\dXx])(?!\d)")
ADDRESS_RE = re.compile(r"[\u4e00-\u9fa5]{2,8}(?:省|市|区)[\u4e00-\u9fa5\d]{2,20}(?:路|街|号|小区|楼|室)")

TOKENS = {
    "phone": "[PHONE]",
    "email": "[EMAIL]",
    "id": "[ID]",
    "address": "[ADDRESS]",
}


def mask_text(text: str) -> str:
    """不可逆脱敏，用于日志与长期记忆。"""
    if not text:
        return text
    masked = PHONE_RE.sub(TOKENS["phone"], text)
    masked = EMAIL_RE.sub(TOKENS["email"], masked)
    masked = ID_RE.sub(TOKENS["id"], masked)
    masked = ADDRESS_RE.sub(TOKENS["address"], masked)
    return masked


def mask_obj(value: Any) -> Any:
    if isinstance(value, str):
        return mask_text(value)
    if isinstance(value, dict):
        return {k: mask_obj(v) for k, v in value.items()}
    if isinstance(value, list):
        return [mask_obj(v) for v in value]
    if isinstance(value, tuple):
        return tuple(mask_obj(v) for v in value)
    return value


def contains_pii(text: str) -> bool:
    return bool(PHONE_RE.search(text) or EMAIL_RE.search(text) or ID_RE.search(text) or ADDRESS_RE.search(text))


class PIIVault:
    """可逆映射只存内存，不落盘、不进日志。"""

    def __init__(self) -> None:
        self._reverse: dict[str, str] = {}
        self._counters: dict[str, int] = {}

    def mask(self, text: str) -> str:
        def repl(kind: str, raw: str) -> str:
            self._counters[kind] = self._counters.get(kind, 0) + 1
            token = f"[{kind.upper()}_{self._counters[kind]}]"
            self._reverse[token] = raw
            return token

        out = PHONE_RE.sub(lambda m: repl("phone", m.group(1)), text)
        out = EMAIL_RE.sub(lambda m: repl("email", m.group(0)), out)
        out = ID_RE.sub(lambda m: repl("id", m.group(1)), out)
        out = ADDRESS_RE.sub(lambda m: repl("address", m.group(0)), out)
        return out

    def reveal(self, text: str) -> str:
        out = text
        for token, raw in self._reverse.items():
            out = out.replace(token, raw)
        return out

    def tokens(self) -> dict[str, str]:
        return dict(self._reverse)
