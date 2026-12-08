"""工作台自由指令路由：语义路由 + CLARIFY 自环（L09）。"""

from __future__ import annotations

from pydantic import BaseModel, Field

ROUTES: dict[str, tuple[str, ...]] = {
    "set_premium": ("精投", "重点", "优先", "dream"),
    "send": ("投递", "发送", "打招呼", "沟通"),
    "tailor": ("改简历", "定制", "重写"),
    "monitor": ("回复", "监测", "消息"),
    "prep": ("面试", "准备包", "复盘"),
    "followup": ("跟进", "已读不回"),
}


class IntentDecision(BaseModel):
    action: str = "unknown"
    confidence: float = 0.0
    matched_keywords: list[str] = Field(default_factory=list)
    clarify_question: str = ""
    requires_approval: bool = False


def route_intent(text: str) -> IntentDecision:
    lowered = text.strip()
    best: IntentDecision | None = None
    for action, keywords in ROUTES.items():
        matched = [keyword for keyword in keywords if keyword in lowered]
        if matched:
            confidence = min(1.0, 0.5 + 0.2 * len(matched))
            decision = IntentDecision(
                action=action,
                confidence=confidence,
                matched_keywords=matched,
                requires_approval=action in ("send", "set_premium"),
            )
            if best is None or decision.confidence > best.confidence:
                best = decision
    if best is not None:
        return best
    return IntentDecision(
        action="clarify",
        confidence=0.0,
        clarify_question="你是想改简历、投递、监测回复，还是准备面试？请再说具体一点。",
    )
