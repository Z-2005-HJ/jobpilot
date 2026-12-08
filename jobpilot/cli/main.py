"""CLI 接入层：jobpilot doctor / db / llm / collect / send / monitor / render / eval / demo / web。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import typer
from sqlalchemy import text

from jobpilot.browser.cdp import port_open
from jobpilot.config import get_settings
from jobpilot.db.base import get_engine, init_db, session_scope
from jobpilot.db.models import Job, ResumeVersion
from jobpilot.domain.types import ResumeSpec
from jobpilot.llm.gateway import Gateway
from jobpilot.llm.prompts import build_messages, prompt_version
from jobpilot.llm.schemas import GreetingDraft

app = typer.Typer(help="JobPilot · 个人求职全流程陪跑系统", no_args_is_help=True)
db_app = typer.Typer(help="数据库迁移")
llm_app = typer.Typer(help="模型网关")
app.add_typer(db_app, name="db")
app.add_typer(llm_app, name="llm")


def _check_chrome(port: int) -> tuple[bool, str]:
    return port_open(port=port), f"127.0.0.1:{port}"


def _check_office() -> tuple[bool, str]:
    try:
        import win32com.client  # noqa: F401

        return True, "Word COM 可用"
    except Exception:
        import shutil

        soffice = shutil.which("soffice") or shutil.which("soffice.exe")
        if soffice:
            return True, f"LibreOffice: {soffice}"
        return False, "未检测到 Word/LibreOffice"


def _check_llm() -> tuple[bool, str]:
    settings = get_settings().llm
    if settings.provider == "mock":
        return True, "mock provider（离线自检）"
    return bool(settings.api_key), f"provider={settings.provider}, key={'已配置' if settings.api_key else '缺失'}"


def _check_fonts() -> tuple[bool, str]:
    fonts = get_settings().render.font_whitelist
    return bool(fonts), ",".join(fonts)


def _check_db() -> tuple[bool, str]:
    try:
        with get_engine().begin() as conn:
            conn.execute(text("CREATE TABLE IF NOT EXISTS _doctor_check (id INTEGER)"))
            conn.execute(text("DROP TABLE _doctor_check"))
        return True, get_settings().db_url
    except Exception as exc:
        return False, str(exc)[:120]


@app.command()
def doctor() -> None:
    """五项环境自检；任一失败以非零码退出。"""
    settings = get_settings()
    checks = [
        ("chrome_9222", *_check_chrome(settings.chrome.port)),
        ("office", *_check_office()),
        ("llm_key", *_check_llm()),
        ("font_whitelist", *_check_fonts()),
        ("db_writable", *_check_db()),
    ]
    failed = 0
    for name, ok, detail in checks:
        status = "PASS" if ok else "FAIL"
        typer.echo(f"[{status}] {name}: {detail}")
        if not ok:
            failed += 1
    if failed:
        raise typer.Exit(code=1)
    typer.echo("doctor: all checks passed")


@db_app.command("upgrade")
def db_upgrade() -> None:
    init_db()
    typer.echo("database upgraded (create_all + alembic head 兼容)")


@db_app.command("downgrade")
def db_downgrade(revision: str = "-1") -> None:
    typer.echo(f"alembic downgrade {revision}")
    _run_alembic("downgrade", revision)


def _run_alembic(*args: str) -> None:
    result = subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        capture_output=True,
        text=True,
    )
    typer.echo(result.stdout)
    if result.returncode != 0:
        typer.echo(result.stderr, err=True)
        raise typer.Exit(code=result.returncode)


@llm_app.command("ping")
def llm_ping() -> None:
    init_db()
    gateway: Gateway = Gateway()
    result = gateway.complete_sync(
        tier="light",
        schema=GreetingDraft,
        messages=build_messages("greeting", {"name": "测试", "company": "测试公司", "title": "后端工程师", "facts": []}),
        trace_id="llm-ping",
        stage="S0",
        prompt_version=prompt_version("greeting"),
    )
    typer.echo(json.dumps({"text": result.value.text, "cost_cny": result.cost_cny, "latency_ms": result.latency_ms}, ensure_ascii=False))


@app.command()
def collect(
    fixture_dir: str = typer.Option("fixtures/collect", help="离线 HTML fixture 目录"),
    batch_id: str = typer.Option("cli-batch"),
    keyword: str = typer.Option("Python"),
    city: str = typer.Option("上海"),
    max_pages: int = typer.Option(3),
) -> None:
    init_db()
    from jobpilot.collect.pipeline import collect_batch, fixture_fetch

    pages = [path.read_text(encoding="utf-8") for path in sorted(Path(fixture_dir).glob("list-*.html"))]
    if not pages:
        typer.echo("没有 fixture 页面；请先运行 python fixtures/build_fixtures.py")
        raise typer.Exit(code=1)
    stats = collect_batch(fixture_fetch(pages), batch_id, keyword, city, max_pages=max_pages)
    typer.echo(stats.model_dump_json(indent=2))


@app.command()
def send(
    batch_id: str | None = typer.Option(None),
    limit: int = typer.Option(10),
) -> None:
    init_db()
    from jobpilot.send.page import SandboxSendPage
    from jobpilot.send.sender import approve_batch, send_batch

    approved = approve_batch(batch_id)
    typer.echo(f"approved: {approved}")
    jobs = {}
    versions: dict[str, str] = {}
    greetings: dict[str, str] = {}
    with session_scope() as session:
        rows = session.query(Job).filter(Job.status == "approved").all()
        for job in rows:
            version = (
                session.query(ResumeVersion)
                .filter(ResumeVersion.job_id == job.id)
                .order_by(ResumeVersion.created_at.desc())
                .first()
            )
            if version is None:
                continue
            jobs[job.id] = {
                "company": job.company,
                "title": job.title,
                "url": job.url,
                "hr_name": job.hr_name,
            }
            versions[job.id] = version.id
            greetings[job.id] = f"您好，我是林晓，看到{job.company}的{job.title}岗位，希望能进一步沟通。"
    if not jobs:
        typer.echo("没有可发送岗位（需已确认且有简历版本）")
        return
    page = SandboxSendPage(jobs)
    result = send_batch(
        page,
        batch_id=batch_id,
        resume_version_for=lambda job_id: versions[job_id],
        greeting_for=lambda job_id: greetings[job_id],
        cfg=get_settings().send,
        limit=limit,
        only_job_ids=set(jobs),
    )
    typer.echo(result.model_dump_json(indent=2))


@app.command()
def monitor(fixture: str = typer.Option("fixtures/chat/chat.html")) -> None:
    init_db()
    from jobpilot.browser.cdp import PageSnapshot
    from jobpilot.send.monitor import monitor_once

    path = Path(fixture)
    if not path.exists():
        typer.echo(f"fixture not found: {fixture}")
        raise typer.Exit(code=1)
    snapshot = PageSnapshot(url="fixture://chat", title="消息", html=path.read_text(encoding="utf-8"))
    results = monitor_once(snapshot, "cli-monitor")
    typer.echo(json.dumps(results, ensure_ascii=False, indent=2))


@app.command()
def render(
    spec: str = typer.Option(..., help="ResumeSpec JSON 文件"),
    template_id: str = typer.Option("classic-single"),
    backend: str = typer.Option("auto"),
) -> None:
    from jobpilot.render.renderer import render as render_resume

    init_db()
    spec_data = ResumeSpec.model_validate_json(Path(spec).read_text(encoding="utf-8"))
    report = render_resume(spec_data, template_id, pdf_backend=backend)
    typer.echo(report.model_dump_json(indent=2))


@app.command()
def eval(group: str = typer.Option("", help="评测组，留空跑全部"), k: int = typer.Option(1)) -> None:

    from jobpilot.eval.__main__ import main as eval_main

    argv = ["--k", str(k)]
    if group:
        argv.extend(["--group", group])
    old = sys.argv
    sys.argv = ["jobpilot-eval", *argv]
    try:
        code = eval_main()
    finally:
        sys.argv = old
    raise typer.Exit(code=code)


@app.command()
def demo() -> None:
    from jobpilot.ops.seed import seed_demo

    counts = seed_demo()
    typer.echo(json.dumps(counts, ensure_ascii=False, indent=2))
    typer.echo("demo 已就绪；运行 `jobpilot web` 打开工作台")


@app.command()
def web(host: str = "127.0.0.1", port: int = 8000) -> None:
    import uvicorn

    uvicorn.run("jobpilot.web.app:app", host=host, port=port, reload=False)


if __name__ == "__main__":
    app()
