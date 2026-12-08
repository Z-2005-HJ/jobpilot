# JobPilot · AI 求职全流程陪跑系统

单机、单人、数据不出本机的求职操作系统。覆盖「建档 → 评分 → 定制简历 → 采集 → 投递 → 回复监测 → 面试闭环 → 运营复盘」全流程。

- 技术栈：Python 3.10+（推荐 3.11）、SQLAlchemy 2 + SQLite、Pydantic v2、LangGraph、FastAPI + Jinja2 + HTMX、Typer、python-docx、ReportLab。
- 交互入口：CLI `jobpilot` + Web 工作台（默认 `http://127.0.0.1:8000`）。
- 默认离线：LLM 使用 `mock` 供应商，无需 API Key 即可完整跑通；配置 `llm.provider=openai_compatible` 后接真实模型。

## 快速开始（三步）

```powershell
pip install -e .[dev]
jobpilot demo
jobpilot web
```

打开 <http://127.0.0.1:8000> 查看今日工作台、岗位库、事实台账、投递队列、面试闭环与自由指令。

## 常用命令

```powershell
jobpilot doctor                 # 五项环境自检：Chrome 9222 / Office / 模型密钥 / 字体 / DB 可写
jobpilot db upgrade             # 建表（Alembic 兼容）
jobpilot llm ping               # 结构化输出 + 记账自检
jobpilot collect                # 从 fixtures/collect 离线采集 200 条，验证去重
jobpilot send                   # 对已确认岗位执行串行投递（沙盒页面）
jobpilot monitor                # 从 fixtures/chat 抽取回复、生成待确认迁移
jobpilot render --spec fixtures/render/spec-001.json --backend reportlab
jobpilot eval --k 3             # 跑 8 组评测集
jobpilot web --port 8000
```

## 分层与目录

```text
jobpilot/
  cli/         接入层：Typer
  web/         接入层：FastAPI + HTMX（无前端构建链）
  graph/       编排层：LangGraph 主图 / 评分子图 / 面试 loop / checkpoint
  domain/      纯领域：评分封顶、事实台账、状态机、闸门、槽位、薪资、记忆、质量
  llm/         能力层：统一网关、结构化输出、重试、PII、成本记账、Prompt 注册表
  parse/       能力层：简历 / JD / 能力盘点
  render/      能力层：模板 DSL、DOCX/PDF、五项几何校验、ATS、版本管理
  browser/     浏览器底座：CDP、选择器打分、风险两次确认
  collect/     能力层：串行采集、去重、断点续采
  send/        能力层：四道闸门、十步发送、送达校验、回复监测、风控锁
  interview/   能力层：准备包、模拟面试、评分、复盘、题库、多 Agent
  eval/        评测：8 组用例、pass^k、门禁
  ops/         运营：今日任务、看板对账、周报、可观测、版本表、演示种子
alembic/       数据库迁移
fixtures/      离线样本：9 份简历、200 条岗位卡片、聊天/风控 HTML、渲染 spec
evals/         8 组评测集（EVAL-PARSE…INTERVIEW）
specs/         各阶段规格（S0-S9）
plans/         实施切片与状态
docs/          ADR、runbook、技术债
tests/         REQ 对应的单元 / 集成 / 页面测试
```

## 核心约束（不可违背）

1. 所有对外产物只引用「已确认」事实；未确认引用抛 `UnconfirmedFactError`。
2. 模型只返回分项证据；总分由程序求和并施加封顶，模型自报总分被忽略。
3. 投递闸门顺序固定：风险锁 → 休息日 → 时间窗 → 日额度。
4. 发送幂等键 `send:{job_id}:{resume_version_id}`；已 delivered 绝不重发。
5. 风控命中立即停止、写风险事件、锁到次日 00:00；不做任何绕过。
6. PII 在进入模型 / 日志 / 长期记忆前脱敏，可逆映射只存内存。
7. 阻塞调用（Word COM、PDF 解析）一律进线程池。
8. history 只追加；状态变化必须同时写事件。

## 验证证据

```text
$ python -m pytest -q
76 passed

$ python -m mypy jobpilot
Success: no issues found in 83 source files

$ python -m ruff check .
All checks passed!

$ python -m pytest --cov=jobpilot
TOTAL 4345 statements  703 missed  84%
```

## 真实浏览器模式（可选）

1. 关闭已开的 Chrome，以调试端口启动并登录 BOSS：

```powershell
& "C:\Program Files\Google\Chrome\Application\chrome.exe" --remote-debugging-port=9222
```

2. 安装浏览器依赖：`pip install playwright && playwright install chromium`。
3. `jobpilot doctor` 中 `chrome_9222` 变为 PASS 后再运行真实采集/投递。
4. 遇到验证码 / 登录墙 / 频率限制：系统自动停止并加锁，需人工在 Web 或 `unlock_platform()` 解锁。

## 文档

- [全局规约 AGENTS.md](AGENTS.md)
- [阶段规格 specs/](specs/README.md)
- [实施切片 plans/overview.md](plans/overview.md)
- [架构决策 docs/adr/](docs/adr/0001-layered-architecture.md)
- [运行手册 docs/runbook.md](docs/runbook.md)
- [技术债 docs/tech-debt.md](docs/tech-debt.md)

## 许可

MIT，仅供个人求职使用。请遵守平台规则与当地法律法规。
