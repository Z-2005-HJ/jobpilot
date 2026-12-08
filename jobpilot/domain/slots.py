"""事实台账六槽位追问状态机（L10）。

idle → asking(slot) → answered → (补齐 | 跳过3次→pending_fill) → done
改口时回滚至 asking，不丢已填槽位。
"""

from __future__ import annotations

from jobpilot.domain.types import FactDraft, SlotQuestion

SLOTS: tuple[str, ...] = ("action", "object", "scale", "period", "result", "metric")

SLOT_QUESTIONS: dict[str, str] = {
    "action": "你具体做了什么动作？（例如：重构、搭建、优化）",
    "object": "动作作用在什么对象或系统上？",
    "scale": "规模有多大？（用户量、数据量、团队人数等）",
    "period": "持续了多长时间？",
    "result": "最终结果是什么？",
    "metric": "有没有可量化的数字？（百分比、金额、耗时等）",
}

SKIP_WORDS = {"没有", "不记得", "不清楚", "无", "忘了"}


def is_skip(answer: str) -> bool:
    return answer.strip() in SKIP_WORDS


class SlotSession:
    """单问单答；同一槽位连续 3 次未补齐则标记 pending_fill，但不阻塞流程。"""

    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.ask_counts: dict[str, int] = {slot: 0 for slot in SLOTS}
        self.pending_fill: set[str] = set()
        self.current: str | None = None
        self.state = "idle"

    def next_question(self) -> SlotQuestion | None:
        for slot in SLOTS:
            if slot in self.values or slot in self.pending_fill:
                continue
            if self.ask_counts[slot] >= 3:
                self.pending_fill.add(slot)
                continue
            self.current = slot
            self.state = "asking"
            return SlotQuestion(slot=slot, question=SLOT_QUESTIONS[slot])
        self.current = None
        self.state = "done"
        return None

    def answer(self, slot: str, answer: str) -> None:
        if slot not in SLOTS:
            raise ValueError(f"unknown slot: {slot}")
        self.ask_counts[slot] += 1
        if is_skip(answer):
            if self.ask_counts[slot] >= 3:
                self.pending_fill.add(slot)
                self.values.pop(slot, None)
            self.state = "answered"
            return
        self.values[slot] = answer.strip()
        self.state = "answered"

    def revise(self, slot: str, answer: str) -> None:
        """中途改口：回到该槽位重新回答，其他已填槽位保持不变。"""
        if slot not in SLOTS:
            raise ValueError(f"unknown slot: {slot}")
        self.values[slot] = answer.strip()
        self.pending_fill.discard(slot)
        self.state = "asking"
        self.current = slot

    def to_fact(self, module: str = "work") -> FactDraft:
        return FactDraft(
            module=module,
            action=self.values.get("action", ""),
            object=self.values.get("object", ""),
            scale=self.values.get("scale", ""),
            period=self.values.get("period", ""),
            result=self.values.get("result", ""),
            metric=self.values.get("metric", ""),
        )

    @property
    def complete(self) -> bool:
        return all(slot in self.values for slot in SLOTS)
