"""长期记忆：求职偏好 / 禁忌 / 黑名单，带冲突仲裁（L11）。

写入前必须经过 PII 脱敏；这里只接收已脱敏文本。
"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from jobpilot.domain.clock import now_shanghai
from jobpilot.domain.pii import mask_text


class MemoryEntry(BaseModel):
    kind: str  # preference | taboo | blacklist
    key: str
    value: str
    confidence: float = 0.8
    explicit: bool = False
    updated_at: datetime = Field(default_factory=now_shanghai)


class MemoryConflict(BaseModel):
    key: str
    values: list[str]


class MemoryStore:
    """内存版长期记忆：冲突时优先最新且显式声明的条目。"""

    def __init__(self) -> None:
        self.entries: list[MemoryEntry] = []

    def add(self, entry: MemoryEntry) -> None:
        safe = entry.model_copy(update={"value": mask_text(entry.value), "key": mask_text(entry.key)})
        self.entries.append(safe)

    def resolve(self, kind: str) -> tuple[dict[str, str], list[MemoryConflict]]:
        grouped: dict[str, list[MemoryEntry]] = {}
        for entry in self.entries:
            if entry.kind == kind:
                grouped.setdefault(entry.key, []).append(entry)
        resolved: dict[str, str] = {}
        conflicts: list[MemoryConflict] = []
        for key, items in grouped.items():
            ordered = sorted(items, key=lambda e: (e.explicit, e.confidence, e.updated_at))
            winner = ordered[-1]
            resolved[key] = winner.value
            distinct = {item.value for item in items}
            if len(distinct) > 1:
                conflicts.append(MemoryConflict(key=key, values=sorted(distinct)))
        return resolved, conflicts

    def blacklist(self) -> set[str]:
        values, _ = self.resolve("blacklist")
        return set(values.values())
