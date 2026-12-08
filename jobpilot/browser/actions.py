"""页面动作：参数必须来自数据库或页面抽取结果（血缘可查），禁止模型生成。"""

from __future__ import annotations

from typing import Any

from jobpilot.browser.cdp import FixturePage, PageSnapshot, PlaywrightPage, Selector
from jobpilot.browser.locator import locate


def act(page: Any, intent: str, args: dict[str, Any]) -> Any:
    """统一动作入口：真实页面走 JS，离线页面走 fixture 脚本。"""
    script = f"{intent}:{args.get('job_id', '')}"
    if isinstance(page, PlaywrightPage):
        return page.eval_json(_script_for(intent, args))
    if isinstance(page, FixturePage):
        return page.eval_json(script)
    raise TypeError(f"unsupported page type: {type(page)!r}")


def _script_for(intent: str, args: dict[str, Any]) -> str:
    job_id = args.get("job_id", "")
    if intent == "open_job":
        return f"document.querySelector('[data-job-id=\"{job_id}\"]')?.click(); 'opened'"
    if intent == "send_greeting":
        text = str(args.get("greeting", ""))
        return (
            "(() => { const box = document.querySelector('textarea');"
            f" if (!box) return {{ok:false}}; box.value = {text!r};"
            " const btn = document.querySelector('.send-btn'); if (!btn) return {ok:false};"
            " btn.click(); return {ok:true}; })()"
        )
    return "({ok:true})"


def find_chat_button(snapshot: PageSnapshot, candidates: list[Selector] | None = None) -> Any:
    candidates = candidates or [
        Selector(css=".btn-startchat", text="立即沟通", score=80),
        Selector(css=".op-btn-chat", text="沟通", score=60),
    ]
    return locate(candidates, snapshot.html, coordinate=(640, 480))
