"""真实面试复盘 → 训练任务（每天 1-2 个，可勾选完成）。"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

from jobpilot.db.base import session_scope
from jobpilot.db.models import InterviewReport, RetroReport, TrainingTask
from jobpilot.domain.clock import today_shanghai


def retro(session_id: str, record: dict[str, Any] | None = None) -> dict[str, Any]:
    """复盘必须产出可执行弱项清单并自动落成训练任务（REQ-S8-05）。"""
    weaknesses: list[str] = []
    with session_scope() as session:
        report_row = (
            session.query(InterviewReport)
            .filter(InterviewReport.session_id == session_id)
            .order_by(InterviewReport.created_at.desc())
            .first()
        )
        if report_row is not None:
            weaknesses = json.loads(report_row.report_json).get("weaknesses", [])
        if record and record.get("weaknesses"):
            weaknesses.extend(str(item) for item in record["weaknesses"])
        weaknesses = list(dict.fromkeys(weaknesses)) or ["回答缺少量化结果"]
        payload = {"session_id": session_id, "weaknesses": weaknesses}
        retro_row = RetroReport(
            session_id=session_id,
            report_json=json.dumps(payload, ensure_ascii=False),
        )
        session.add(retro_row)
        session.flush()
        retro_id = retro_row.id
        tasks = []
        for idx, weakness in enumerate(weaknesses[:2]):
            task = TrainingTask(
                retro_id=retro_id,
                title=f"训练：{weakness}",
                detail=f"针对「{weakness}」完成 2 次 STAR 结构练习，并补充量化数据",
                due_date=(today_shanghai() + timedelta(days=idx + 1)).isoformat(),
            )
            session.add(task)
            session.flush()
            tasks.append({"id": task.id, "title": task.title, "due_date": task.due_date})
    return {"retro_id": retro_id, "weaknesses": weaknesses, "tasks": tasks}


def toggle_task(task_id: str, done: bool = True) -> bool:
    with session_scope() as session:
        task = session.get(TrainingTask, task_id)
        if task is None:
            return False
        task.done = done
        return True


def list_tasks() -> list[dict[str, Any]]:
    with session_scope() as session:
        rows = session.query(TrainingTask).order_by(TrainingTask.created_at.asc()).all()
        return [
            {"id": row.id, "title": row.title, "detail": row.detail, "due_date": row.due_date, "done": row.done}
            for row in rows
        ]
