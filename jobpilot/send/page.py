"""发送页面适配器：沙盒页面用于测试/演示；真实页面只做 CDP 注入。"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from jobpilot.browser.cdp import PageSnapshot


class SandboxSendPage:
    """模拟 BOSS 会话：可注入失败、风险、送达缺失，用于沙盒演练与单测。"""

    def __init__(
        self,
        jobs: dict[str, dict[str, str]],
        *,
        fail_job_ids: set[str] | None = None,
        missing_job_ids: set[str] | None = None,
        risk_html: str = "",
    ) -> None:
        self.jobs = jobs
        self.fail_job_ids = fail_job_ids or set()
        self.missing_job_ids = missing_job_ids or set()
        self.risk_html = risk_html
        self.current_job: str | None = None
        self.messages: list[dict[str, str]] = []
        self.actions: list[str] = []

    def open_job(self, job_id: str, url: str = "") -> PageSnapshot:
        self.actions.append(f"open:{job_id}")
        self.current_job = job_id
        job = self.jobs.get(job_id, {})
        if self.risk_html:
            return PageSnapshot(url=job.get("url", ""), title="安全验证", html=self.risk_html)
        return PageSnapshot(
            url=job.get("url", ""),
            title=job.get("title", ""),
            html=f"<div class='job-detail'>{job.get('title', '')} {job.get('company', '')}</div>",
        )

    def send_greeting(self, text: str) -> dict[str, Any]:
        self.actions.append("send")
        if self.current_job in self.fail_job_ids:
            return {"ok": False, "reason": "send_failed"}
        if self.current_job in self.missing_job_ids:
            return {"ok": True, "missing": True}
        job = self.jobs.get(self.current_job or "", {})
        self.messages.append(
            {
                "company": job.get("company", ""),
                "hr": job.get("hr_name", ""),
                "text": text,
            }
        )
        return {"ok": True, "message_id": f"m{len(self.messages)}"}

    def conversation_list(self) -> PageSnapshot:
        items = "".join(
            f"<div class='chat-item' data-conversation='c{i}' data-company='{m['company']}' "
            f"data-hr='{m['hr']}' data-text='{m['text']}' data-direction='out'>{m['text']}</div>"
            for i, m in enumerate(self.messages)
        )
        return PageSnapshot(url="https://www.zhipin.com/web/geek/chat", title="消息", html=items)

    def screenshot(self, path: str | Path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"sandbox screenshot: {self.current_job}", encoding="utf-8")
        return str(target)


class PlaywrightBossPage:
    """真实页面：打开岗位 → 点沟通 → 填招呼语 → 发送；全部为 JS 注入。"""

    def __init__(self, page: Any) -> None:
        self._page = page

    def open_job(self, job_id: str, url: str = "") -> PageSnapshot:
        if url:
            self._page.goto(url)
        return PageSnapshot(url=self._page.url, title=self._page.title(), html=self._page.content())

    def send_greeting(self, text: str) -> dict[str, Any]:
        self._page.evaluate(
            """(text) => {
                const box = document.querySelector('textarea');
                if (!box) return {ok:false};
                box.value = text;
                box.dispatchEvent(new Event('input', {bubbles:true}));
                const btn = document.querySelector('.send-btn');
                if (!btn) return {ok:false};
                btn.click();
                return {ok:true};
            }""",
            text,
        )
        return {"ok": True}

    def conversation_list(self) -> PageSnapshot:
        return PageSnapshot(url=self._page.url, title=self._page.title(), html=self._page.content())

    def screenshot(self, path: str | Path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self._page.screenshot(path=str(target))
        return str(target)
