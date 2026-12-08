"""演示种子数据：新环境三步启动即可跑通，不依赖真实平台账号（REQ-S9-04）。"""

from __future__ import annotations

from datetime import timedelta

from jobpilot.db.base import init_db, session_scope
from jobpilot.db.models import (
    Delivery,
    Fact,
    InboundMessage,
    InterviewSession,
    InterviewTurn,
    Job,
    Profile,
    QuestionBankItem,
    ResumeVersion,
)
from jobpilot.domain.clock import now_shanghai
from jobpilot.domain.events import record
from jobpilot.domain.state_machine import apply_transition
from jobpilot.ops.versions import register_versions

DEMO_FACTS = [
    {
        "module": "work",
        "action": "重构",
        "object": "支付结算系统",
        "scale": "日均 200 万订单",
        "period": "6 个月",
        "result": "支付成功率提升 18%",
        "metric": "18%",
    },
    {
        "module": "project",
        "action": "搭建",
        "object": "实时数据看板",
        "scale": "30 个指标",
        "period": "3 个月",
        "result": "报表耗时从 10 分钟降至 40 秒",
        "metric": "40 秒",
    },
    {
        "module": "project",
        "action": "主导",
        "object": "用户增长实验平台",
        "scale": "支持 20 个实验并行",
        "period": "4 个月",
        "result": "转化率提升 12%",
        "metric": "12%",
    },
    {
        "module": "work",
        "action": "优化",
        "object": "推荐服务",
        "scale": "日均 500 万请求",
        "period": "5 个月",
        "result": "P99 延迟下降 35%",
        "metric": "35%",
    },
    {
        "module": "education",
        "action": "就读",
        "object": "计算机科学与技术",
        "scale": "",
        "period": "2018-2022",
        "result": "本科",
        "metric": "",
    },
]


def seed_demo(force: bool = False) -> dict[str, int]:
    init_db()
    with session_scope() as session:
        existing = session.query(Job).count()
    if existing and not force:
        return {"jobs": existing, "seeded": 0}

    counts = {"facts": 0, "jobs": 0, "deliveries": 0, "interviews": 0}
    now = now_shanghai()
    with session_scope() as session:
        if session.get(Profile, 1) is None:
            session.add(
                Profile(
                    id=1,
                    name="林晓",
                    phone="13800001111",
                    email="linxiao@example.com",
                    city="上海",
                    target_role="Python 后端工程师",
                    salary_expect="25-35K",
                    availability="随时到岗",
                    education="本科",
                )
            )
        fact_ids: list[str] = []
        for payload in DEMO_FACTS:
            fact = Fact(confirmed=True, source_ref_json="{}", **payload)
            session.add(fact)
            session.flush()
            fact_ids.append(fact.id)
            counts["facts"] += 1

        demo_jobs = [
            ("高级 Python 工程师", "星海科技", "上海", 30, 45, "premium", "offer"),
            ("后端开发工程师", "云帆网络", "上海", 25, 35, "premium", "interviewing"),
            ("数据平台工程师", "深蓝数据", "杭州", 28, 40, "volume", "replied"),
            ("Python 开发", "轻舟信息", "上海", 20, 30, "volume", "rejected"),
            ("服务端工程师", "北辰智能", "北京", 26, 36, "premium", "pending"),
        ]
        job_rows: dict[str, Job] = {}
        for title, company, city, low, high, track, status in demo_jobs:
            job = Job(
                title=title,
                company=company,
                city=city,
                salary_raw=f"{low}-{high}K",
                salary_min=low,
                salary_max=high,
                hr_name=f"{company[:2]}HR",
                hr_title="招聘经理",
                source="boss_collect" if track == "volume" else "manual",
                batch_id="demo-batch" if track == "volume" else None,
                track=track,
                status="pending",
                score=80,
                jd_text="岗位：后端开发\n要求：本科，3 年以上 Python 经验，熟悉 SQL、Redis、分布式系统。",
            )
            session.add(job)
            session.flush()
            job_rows[status + title] = job
            counts["jobs"] += 1

        # 已投递/回复/面试/Offer 的状态链与回执
        for title, company, _city, _low, _high, _track, status in demo_jobs:
            job = job_rows[status + title]
            if status == "pending":
                continue
            path = ["ready", "approved", "sending", "sent"]
            if status == "replied":
                path.append("replied")
            if status in ("interviewing", "offer"):
                path.extend(["replied", "interviewing"])
            if status == "offer":
                path.append("offer")
            if status == "rejected":
                path.append("rejected")
            for target in path:
                apply_transition(job.id, target, "seed", "demo_seed", session=session)
            resume = ResumeVersion(
                job_id=job.id,
                template_id="classic-single",
                style_json="{}",
                spec_json="{}",
                source_of_edit="ai",
            )
            session.add(resume)
            session.flush()
            delivery = Delivery(
                job_id=job.id,
                resume_version_id=resume.id,
                greeting_text=f"您好，我对{company}的{title}岗位很感兴趣。",
                status="delivered",
                idem_key=f"send:{job.id}:{resume.id}",
                sent_at=now - timedelta(days=3),
                delivered_evidence_json="{}",
            )
            session.add(delivery)
            session.flush()
            record(
                job.id,
                "delivery_receipt",
                {"idem_key": delivery.idem_key, "status": "delivered"},
                "seed",
                session=session,
            )
            counts["deliveries"] += 1
            session.add(
                InboundMessage(
                    conversation_id=f"conv-{job.id[:6]}",
                    company=company,
                    hr_name=job.hr_name,
                    text="你好，方便发一份简历吗？" if status == "replied" else "你好，想约个面试时间。",
                    classification="needs_resume" if status == "replied" else "hr_reply",
                    matched_job_id=job.id,
                    fingerprint=f"seed-{job.id}",
                    received_at=now - timedelta(days=1),
                )
            )

        interview = InterviewSession(
            job_id=job_rows["interviewing后端开发工程师"].id,
            round=1,
            difficulty="senior",
            interviewer_style="warm",
            status="active",
        )
        session.add(interview)
        session.flush()
        for idx, (question, answer) in enumerate(
            [
                ("介绍一下你最得意的项目", "我主导了支付系统重构，日均 200 万订单，成功率提升 18%。"),
                ("遇到最大的困难是什么", "当时老系统耦合严重，我用灰度方案分三步迁移，最终按时上线。"),
            ]
        ):
            session.add(
                InterviewTurn(
                    session_id=interview.id,
                    idx=idx,
                    question=question,
                    answer=answer,
                    analysis_json='{"star_missing": []}',
                )
            )
        counts["interviews"] += 1

        for question, tags in [
            ("请介绍一个你主导的项目", ["project"]),
            ("为什么想加入我们公司", ["hr"]),
            ("如何设计一个高并发系统", ["system"]),
        ]:
            session.add(
                QuestionBankItem(
                    company="星海科技",
                    role="Python 后端工程师",
                    round=1,
                    question=question,
                    tags_json=f'["{tags[0]}"]',
                )
            )

    register_versions(
        prompt_id="score",
        prompt_version="score@v1",
        model_id="gpt-4o",
        model_version="2026-11",
        kb_id="capability",
        kb_version="cap@v2",
        eval_run_id="seed",
    )
    counts["seeded"] = 1
    return counts
