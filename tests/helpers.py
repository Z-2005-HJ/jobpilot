"""测试辅助：构造岗位 / 事实 / 简历。"""

from __future__ import annotations

from jobpilot.db.base import session_scope
from jobpilot.db.models import Fact, Job, ResumeVersion
from jobpilot.domain.types import ResumeBullet, ResumeSection, ResumeSpec


def create_job(
    *,
    title: str = "高级 Python 工程师",
    company: str = "星海科技",
    city: str = "上海",
    status: str = "pending",
    track: str = "premium",
    score: int | None = 80,
    hr_name: str = "星海HR",
    jd_text: str = "岗位：高级 Python 工程师\n要求：本科，3 年经验，熟悉 Python、SQL、Redis。",
    batch_id: str | None = None,
) -> str:
    with session_scope() as session:
        job = Job(
            title=title,
            company=company,
            city=city,
            salary_raw="30-45K",
            salary_min=30,
            salary_max=45,
            status=status,
            track=track,
            score=score,
            hr_name=hr_name,
            hr_title="招聘经理",
            jd_text=jd_text,
            batch_id=batch_id,
        )
        session.add(job)
        session.flush()
        return job.id


def add_fact(confirmed: bool = True, **kwargs: object) -> str:
    payload = {
        "module": "project",
        "action": "主导",
        "object": "支付结算系统重构",
        "scale": "日均 200 万订单",
        "period": "6 个月",
        "result": "支付成功率提升 18%",
        "metric": "18%",
    }
    payload.update(kwargs)
    with session_scope() as session:
        fact = Fact(confirmed=confirmed, source_ref_json="{}", **payload)
        session.add(fact)
        session.flush()
        return fact.id


def make_spec(job_id: str = "", fact_id: str = "fact-1", sections: int = 2) -> ResumeSpec:
    bullets = [
        ResumeBullet(text="主导支付结算系统重构，日均处理 200 万订单，支付成功率提升 18%", fact_ids=[fact_id]),
    ]
    return ResumeSpec(
        name="林晓",
        phone="13800001111",
        email="linxiao@example.com",
        city="上海",
        target_role="Python 后端工程师",
        summary="3 年后端经验，擅长支付系统与数据平台。",
        job_id=job_id,
        sections=[
            ResumeSection(title="项目经历", bullets=bullets),
            ResumeSection(
                title="工作经历",
                bullets=[ResumeBullet(text="优化推荐服务缓存，P99 延迟下降 35%", fact_ids=[fact_id])],
            ),
        ][:sections],
    )


def add_version(job_id: str, spec: ResumeSpec, template_id: str = "classic-single") -> str:
    with session_scope() as session:
        row = ResumeVersion(job_id=job_id, template_id=template_id, spec_json=spec.model_dump_json())
        session.add(row)
        session.flush()
        return row.id
