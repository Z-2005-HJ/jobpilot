"""薪资字体解码：静态映射 → 动态 cmap → 停止该轮（REQ-S5-02）。"""

from __future__ import annotations

import re
from dataclasses import dataclass

# BOSS 直聘常见的数字 PUA 映射（静态表，来自公开页面样本）
STATIC_MAP: dict[str, str] = {
    "\ue031": "0",
    "\ue032": "1",
    "\ue033": "2",
    "\ue034": "3",
    "\ue035": "4",
    "\ue036": "5",
    "\ue037": "6",
    "\ue038": "7",
    "\ue039": "8",
    "\ue03a": "9",
    "\ue03b": "K",
    "\ue03c": "-",
}

PUA_RE = re.compile(r"[\ue000-\uf8ff]")


@dataclass(frozen=True)
class SalaryDecodeResult:
    text: str
    ok: bool
    source: str

    @property
    def unknown(self) -> bool:
        return not self.ok


def decode_salary(text: str, dynamic_map: dict[str, str] | None = None) -> SalaryDecodeResult:
    """三层处理；解码失败不得判为「薪资不匹配」。"""
    if not PUA_RE.search(text):
        return SalaryDecodeResult(text=text, ok=True, source="plain")

    out = text
    used = "static"
    dynamic_map = dynamic_map or {}
    for char in set(PUA_RE.findall(text)):
        if char in STATIC_MAP:
            out = out.replace(char, STATIC_MAP[char])
        elif char in dynamic_map:
            out = out.replace(char, dynamic_map[char])
            used = "dynamic"
        else:
            return SalaryDecodeResult(text=text, ok=False, source="failed")

    if PUA_RE.search(out):
        return SalaryDecodeResult(text=text, ok=False, source="failed")
    return SalaryDecodeResult(text=out, ok=True, source=used)


def parse_salary_range(text: str) -> tuple[int | None, int | None]:
    match = re.search(r"(\d{1,3})\s*[-~]\s*(\d{1,3})\s*[kK]", text)
    if not match:
        return None, None
    return int(match.group(1)), int(match.group(2))
