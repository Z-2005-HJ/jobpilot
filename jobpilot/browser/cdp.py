"""浏览器底座：只连接用户已登录的 Chrome（CDP），不代管账号密码。"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

from pydantic import BaseModel, Field


class BrowserUnavailable(RuntimeError):
    pass


class PageSnapshot(BaseModel):
    url: str = ""
    title: str = ""
    html: str = ""
    texts: list[str] = Field(default_factory=list)


class Selector(BaseModel):
    css: str = ""
    text: str = ""
    score: float = 0.0


class Located(BaseModel):
    found: bool = False
    selector: str = ""
    method: str = "selector"
    score: float = 0.0
    coordinate: tuple[int, int] | None = None
    reason: str = ""


def port_open(host: str = "127.0.0.1", port: int = 9222, timeout: float = 0.5) -> bool:
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def connect(port: int = 9222) -> Any:
    """connect_over_cdp(127.0.0.1:9222)；未安装 Playwright 时显式失败。"""
    if not port_open(port=port):
        raise BrowserUnavailable(f"Chrome 调试端口 {port} 未开放，请先启动带 --remote-debugging-port={port} 的 Chrome")
    try:
        from playwright.sync_api import sync_playwright
    except Exception as exc:
        raise BrowserUnavailable("未安装 playwright，无法连接真实浏览器") from exc
    playwright = sync_playwright().start()
    browser = playwright.chromium.connect_over_cdp(f"http://127.0.0.1:{port}")
    return browser


class PlaywrightPage:
    """真实页面适配器：所有操作为「注入 JS → 返回 JSON」。"""

    def __init__(self, page: Any) -> None:
        self._page = page

    def snapshot(self) -> PageSnapshot:
        return PageSnapshot(
            url=self._page.url,
            title=self._page.title(),
            html=self._page.content(),
        )

    def eval_json(self, script: str) -> object:
        return self._page.evaluate(script)

    def screenshot(self, path: str | Path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        self._page.screenshot(path=str(target))
        return str(target)


class FixturePage:
    """离线 fixture 页面：实现同样的「脚本名 → JSON」契约，业务层不碰 DOM。"""

    def __init__(self, html: str, url: str = "", title: str = "", data: dict[str, Any] | None = None) -> None:
        self.html = html
        self.url = url
        self.title = title
        self.data = data or {}
        self.actions: list[str] = []

    def snapshot(self) -> PageSnapshot:
        return PageSnapshot(url=self.url, title=self.title, html=self.html)

    def eval_json(self, script: str) -> object:
        self.actions.append(script)
        return self.data.get(script, {})

    def screenshot(self, path: str | Path) -> str:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"fixture screenshot: {self.url}\n{self.html[:500]}", encoding="utf-8")
        return str(target)
