"""模拟面试：追问必须基于回答内容，禁止「答完即下一题」。"""

from __future__ import annotations

import re

from jobpilot.domain.types import InterviewReportView, NamedScore, TurnAnalysis

METRIC_RE = re.compile(r"\d+(?:\.\d+)?(?:%|万|人|倍|天|个月|年|次|k|K)")


def analyze_answer(answer: str) -> TurnAnalysis:
    text = answer.strip()
    star_missing: list[str] = []
    if not any(word in text for word in ("当时", "背景", "项目", "在", "负责", "目标")):
        star_missing.append("situation")
    if not any(word in text for word in ("我", "主导", "负责", "做法", "行动", "方案")):
        star_missing.append("action")
    if not any(word in text for word in ("结果", "最终", "提升", "下降", "达成", "上线")):
        star_missing.append("result")
    has_metrics = bool(METRIC_RE.search(text))
    if not has_metrics:
        star_missing.append("metric")
    return TurnAnalysis(
        star_missing=star_missing,
        has_metrics=has_metrics,
        logic_gap=len(star_missing) >= 3,
        followup_needed=bool(star_missing),
    )


def next_question(last_question: str, last_answer: str, turn_index: int) -> str:
    """追问引用上一轮回答的具体片段；缺失要素优先追问。"""
    answer = last_answer.strip()
    if not answer:
        return f"我们继续上一个问题：{last_question}"
    snippet = answer[:24]
    analysis = analyze_answer(answer)
    if "metric" in analysis.star_missing:
        return f"你提到「{snippet}」，能补充一下可量化的结果吗？比如百分比、金额或人数。"
    if "result" in analysis.star_missing:
        return f"关于「{snippet}」，最终的结果如何？对团队或业务产生了什么影响？"
    if "action" in analysis.star_missing:
        return f"你提到「{snippet}」，具体采取了哪些行动？你个人负责哪一部分？"
    if "situation" in analysis.star_missing:
        return f"「{snippet}」是在什么背景下发生的？目标是什么？"
    return f"你提到「{snippet}」，如果重做一次，你会如何改进？"


def rule_report(turns: list[dict[str, object]], session_id: str = "") -> InterviewReportView:
    """五维评分由程序汇总，模型只提供分项证据（REQ-S8-04）。"""
    count = max(1, len(turns))
    metrics = sum(1 for turn in turns if METRIC_RE.search(str(turn.get("answer", ""))))
    star_complete = sum(1 for turn in turns if not turn.get("star_missing"))
    avg_len = sum(len(str(turn.get("answer", ""))) for turn in turns) / count
    dims = [
        NamedScore(name="表达", score=min(20.0, 10 + avg_len / 20)),
        NamedScore(name="逻辑", score=min(20.0, 8 + star_complete * 3)),
        NamedScore(name="深度", score=min(20.0, 9 + metrics * 3)),
        NamedScore(name="案例", score=min(20.0, 8 + (metrics + star_complete) * 2)),
        NamedScore(name="应变", score=min(20.0, 10 + len(turns))),
    ]
    weaknesses: list[str] = []
    if metrics < count:
        weaknesses.append("案例缺少量化结果")
    if star_complete < count:
        weaknesses.append("回答结构不完整（STAR 缺失）")
    if avg_len < 30:
        weaknesses.append("回答过短，信息量不足")
    total = int(round(sum(dim.score for dim in dims)))
    return InterviewReportView(
        session_id=session_id,
        dimensions=dims,
        total=total,
        per_question=[f"第 {idx + 1} 题：{turn.get('question', '')}" for idx, turn in enumerate(turns)],
        weaknesses=weaknesses,
    )
