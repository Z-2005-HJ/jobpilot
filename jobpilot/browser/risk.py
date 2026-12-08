"""风险检测：两次确认才命中；命中即停机加锁，禁止任何绕过。"""

from __future__ import annotations

from pydantic import BaseModel

from jobpilot.browser.cdp import PageSnapshot

RISK_KEYWORDS = {
    "captcha": ("验证码", "安全验证", "滑块", "captcha"),
    "login_wall": ("请登录", "登录后查看", "扫码登录"),
    "rate_limit": ("访问过于频繁", "操作频繁", "稍后再试", "请求过于频繁"),
    "unknown_structure": ("页面不存在",),
}


class RiskVerdict(BaseModel):
    hit: bool = False
    event_type: str = ""
    reason: str = ""
    confirmations: int = 0


class RiskDetector:
    """同一风险需连续两次确认，避免偶发误报直接停机。"""

    def __init__(self) -> None:
        self._pending: str = ""
        self._count = 0

    def reset(self) -> None:
        self._pending = ""
        self._count = 0

    def check(self, page: PageSnapshot) -> RiskVerdict:
        text = f"{page.title}\n{page.html}"
        for event_type, keywords in RISK_KEYWORDS.items():
            if any(keyword in text for keyword in keywords):
                if self._pending == event_type:
                    self._count += 1
                else:
                    self._pending = event_type
                    self._count = 1
                if self._count >= 2:
                    return RiskVerdict(
                        hit=True,
                        event_type=event_type,
                        reason=f"连续两次检测到 {event_type}",
                        confirmations=self._count,
                    )
                return RiskVerdict(hit=False, event_type=event_type, confirmations=self._count)
        self.reset()
        return RiskVerdict(hit=False)
