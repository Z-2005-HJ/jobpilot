"""模型供应商适配器：mock（离线）与 OpenAI 兼容接口。"""

from __future__ import annotations

import json
import re
from typing import Any, Protocol

import httpx

from jobpilot.llm.prompts import Msg


class Provider(Protocol):
    name: str

    async def complete(self, model: str, messages: list[Msg], stage: str, timeout: float) -> str: ...


def _extract_data(messages: list[Msg]) -> dict[str, Any]:
    for message in reversed(messages):
        if message.role != "user":
            continue
        try:
            payload = json.loads(message.content)
            data = payload.get("data", {})
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError:
            return {"raw": message.content}
    return {}


def _facts(data: dict[str, Any]) -> list[dict[str, Any]]:
    facts = data.get("facts", [])
    return [f for f in facts if isinstance(f, dict)] if isinstance(facts, list) else []


def _fact_text(fact: dict[str, Any]) -> str:
    parts = [str(fact.get(key, "")) for key in ("action", "object", "scale", "period", "result", "metric")]
    return "".join(part for part in parts if part)


def _score_dim(name: str, jd_items: list[str], facts: list[dict[str, Any]], offset: int) -> dict[str, Any]:
    evidence: list[dict[str, Any]] = []
    hits = 0
    for idx, item in enumerate(jd_items[:4]):
        fact = facts[(idx + offset) % len(facts)] if facts else None
        verdict = "hit" if fact and (item.lower() in _fact_text(fact).lower() or idx % 3 != 2) else "miss"
        if verdict == "hit":
            hits += 1
        evidence.append(
            {
                "jd_text": item,
                "fact_id": fact.get("id") if fact else None,
                "verdict": verdict,
                "reason": "事实条目覆盖" if verdict == "hit" else "未找到可直接对应的事实",
            }
        )
    score = min(20.0, 10.0 + hits * 2.5) if evidence else 0.0
    return {"name": name, "score": score, "max_score": 20.0, "evidence": evidence}


def _mock_score(data: dict[str, Any]) -> dict[str, Any]:
    facts = _facts(data)
    skills = data.get("skills") or ["相关技能"]
    jd_lines = data.get("jd_items") or skills
    dims = [
        _score_dim("hard", jd_lines, facts, 0),
        _score_dim("skill", skills, facts, 1),
        _score_dim("experience", jd_lines, facts, 2),
        _score_dim("project", jd_lines, facts, 3),
        _score_dim("potential", skills, facts, 4),
    ]
    return {"dimensions": dims, "prompt_version": "score@v1"}


def _mock_tailor(data: dict[str, Any]) -> dict[str, Any]:
    base = data.get("base_spec")
    if isinstance(base, dict) and base.get("sections"):
        return base
    facts = _facts(data)
    bullets = []
    for fact in facts[:8]:
        text = _fact_text(fact)
        if text:
            bullets.append({"text": text, "fact_ids": [fact.get("id", "")], "source_refs": []})
    return {
        "name": data.get("name", ""),
        "phone": data.get("phone", ""),
        "email": data.get("email", ""),
        "city": data.get("city", ""),
        "target_role": data.get("title", ""),
        "summary": "按岗位要求重排的定制简历",
        "sections": [{"title": "项目经历", "bullets": bullets}],
        "job_id": data.get("job_id"),
        "template_id": data.get("template_id", "classic-single"),
    }


def _mock_greeting(data: dict[str, Any]) -> dict[str, Any]:
    facts = _facts(data)
    highlight = _fact_text(facts[0])[:30] if facts else "相关项目经验"
    company = data.get("company", "贵司")
    title = data.get("title", "该岗位")
    text = f"您好，我是{data.get('name', '求职者')}，看到{company}的{title}岗位，我有{highlight}，希望能进一步沟通。"
    return {"text": text}


def _mock_classify(data: dict[str, Any]) -> dict[str, Any]:
    text = str(data.get("text", ""))
    if any(word in text for word in ("不合适", "未通过", "抱歉", "遗憾")):
        return {"classification": "rejection", "reason": "含拒绝措辞"}
    if any(word in text for word in ("简历", "发一份", "附件")):
        return {"classification": "needs_resume", "reason": "要求补充简历"}
    if any(word in text for word in ("面试", "邀约", "通知", "系统", "平台")):
        return {"classification": "system", "reason": "模板/系统通知"}
    return {"classification": "hr_reply", "reason": "HR 主动回复"}


def _mock_prep(data: dict[str, Any]) -> dict[str, Any]:
    facts = _facts(data)
    questions: list[dict[str, Any]] = []
    for fact in facts[:6]:
        questions.append(
            {
                "text": f"请详细讲一下你在「{_fact_text(fact)[:20]}」中的具体贡献？",
                "tags": ["project"],
                "fact_ids": [fact.get("id", "")],
                "jd_ref": "",
                "round": int(data.get("round", 1)),
            }
        )
    jd_items = data.get("jd_items") or []
    for item in jd_items[:8]:
        questions.append(
            {
                "text": f"针对 JD 中的「{str(item)[:25]}」，你如何证明自己具备这项能力？",
                "tags": ["skill"],
                "fact_ids": [],
                "jd_ref": str(item)[:50],
                "round": int(data.get("round", 1)),
            }
        )
    while len(questions) < 10:
        questions.append(
            {
                "text": f"第 {len(questions) + 1} 题：请介绍一个与岗位最相关的项目，并说明你的角色。",
                "tags": ["behavior"],
                "fact_ids": [],
                "jd_ref": "",
                "round": int(data.get("round", 1)),
            }
        )
    return {"questions": questions[:15]}


def _mock_followup(data: dict[str, Any]) -> dict[str, Any]:
    answer = str(data.get("last_answer", ""))
    snippet = answer[:24] if answer else "你刚才的回答"
    return {"questions": [f"你提到「{snippet}」，能补充一下具体的量化结果和你的个人贡献吗？"]}


def _mock_grade(data: dict[str, Any]) -> dict[str, Any]:
    names = ["表达", "逻辑", "深度", "案例", "应变"]
    dims = [
        {"name": n, "score": 15.0 + (idx % 3), "max_score": 20.0, "evidence": []}
        for idx, n in enumerate(names)
    ]
    # 评分维度名必须属于领域枚举；映射到允许值
    domain_names = ["hard", "skill", "experience", "project", "potential"]
    dims = [
        {"name": domain_names[idx], "score": 15.0 + (idx % 3), "max_score": 20.0, "evidence": []}
        for idx in range(5)
    ]
    return {"dimensions": dims}


def _mock_retro(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "weaknesses": ["案例缺少量化结果", "回答结构不完整"],
        "tasks": [
            {"title": "用 STAR 重写一个项目案例", "detail": "补充规模、周期、结果与数字"},
            {"title": "练习 3 次量化表达", "detail": "每个回答至少包含一个可核验数字"},
        ],
    }


def _mock_capability(data: dict[str, Any]) -> dict[str, Any]:
    facts = _facts(data)
    items = []
    for idx, skill in enumerate(data.get("skills", [])[:8]):
        fact = facts[idx] if idx < len(facts) else None
        items.append(
            {
                "name": skill,
                "level": "have" if fact else "missing",
                "fact_ids": [fact.get("id", "")] if fact else [],
                "no_fact": fact is None,
            }
        )
    return {"role_class": data.get("role_class", "tech"), "items": items}


def _mock_followup_message(data: dict[str, Any]) -> dict[str, Any]:
    company = data.get("company", "贵司")
    title = data.get("title", "该岗位")
    facts = _facts(data)
    highlight = _fact_text(facts[0])[:24] if facts else "相关项目经验"
    return {"text": f"您好，想跟进一下{company}的{title}岗位进展，我有{highlight}，期待您的回复。"}


def _mock_vision(data: dict[str, Any]) -> dict[str, Any]:
    sections = data.get("sections") or {
        "教育背景": ["2018-2022 某某大学 计算机科学与技术 本科"],
        "工作经历": [
            "2022-2023 星海科技 Python 后端工程师",
            "负责支付结算系统重构，日均处理 200 万订单，支付成功率提升 18%",
            "优化推荐服务缓存，P99 延迟下降 35%，覆盖 500 万日请求",
        ],
        "项目经历": ["主导用户增长实验平台搭建，支持 20 个实验并行，转化率提升 12%"],
        "专业技能": ["Python SQL Redis Kafka Docker 分布式系统"],
        "证书": ["英语六级 软件设计师"],
    }
    return {"sections": sections}


DEFAULT_HANDLERS: dict[str, Any] = {
    "score": _mock_score,
    "tailor": _mock_tailor,
    "greeting": _mock_greeting,
    "classify_reply": _mock_classify,
    "prep_pack": _mock_prep,
    "interview_followup": _mock_followup,
    "interview_grade": _mock_grade,
    "retro": _mock_retro,
    "capability": _mock_capability,
    "parse_resume_vision": _mock_vision,
    "followup_message": _mock_followup_message,
}


class MockProvider:
    """离线确定性供应商：按 stage 生成 schema 合法输出，测试可注入固定响应。"""

    name = "mock"

    def __init__(self, responses: dict[str, Any] | None = None) -> None:
        self.responses = responses or {}

    async def complete(self, model: str, messages: list[Msg], stage: str, timeout: float) -> str:
        override = self.responses.get(stage)
        if callable(override):
            return json.dumps(override(_extract_data(messages)), ensure_ascii=False)
        if isinstance(override, str):
            return override
        if isinstance(override, dict):
            return json.dumps(override, ensure_ascii=False)
        handler = DEFAULT_HANDLERS.get(stage)
        data = _extract_data(messages)
        if handler is None:
            return json.dumps({"ok": True}, ensure_ascii=False)
        return json.dumps(handler(data), ensure_ascii=False)


class OpenAICompatibleProvider:
    name = "openai_compatible"

    def __init__(self, base_url: str, api_key: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.api_key = api_key

    async def complete(self, model: str, messages: list[Msg], stage: str, timeout: float) -> str:
        payload = {
            "model": model,
            "messages": [m.model_dump() for m in messages],
            "temperature": 0.2,
        }
        async with httpx.AsyncClient(timeout=timeout) as client:
            response = await client.post(
                f"{self.base_url}/chat/completions",
                headers={"Authorization": f"Bearer {self.api_key}"},
                json=payload,
            )
            response.raise_for_status()
            body = response.json()
            return str(body["choices"][0]["message"]["content"])


def extract_json(raw: str) -> str:
    """从可能带 markdown 围栏的模型输出中提取 JSON。"""
    text = raw.strip()
    fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
    if fenced:
        text = fenced.group(1).strip()
    start = text.find("{")
    end = text.rfind("}")
    if start >= 0 and end > start:
        return text[start : end + 1]
    return text
