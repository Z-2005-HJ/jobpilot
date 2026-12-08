# JobPilot 实施切片与状态

原则：一次只做一个薄切片 —— 实现 → 测试 → 证据 → 下一个。禁止跳阶段。

| 切片 | 交付 | 关键文件 | 状态 |
|---|---|---|---|
| S0-1 | 仓库骨架 + 配置三源 | `pyproject.toml` `jobpilot/config.py` | ✅ |
| S0-2 | SQLite + ORM + Alembic | `jobpilot/db/*` `alembic/*` | ✅ |
| S0-3 | LLM 网关 + PII + 记账 | `jobpilot/llm/*` | ✅ |
| S0-4 | trace / doctor / 死字段检查 | `jobpilot/ops/observability.py` `jobpilot/cli/main.py` | ✅ |
| S1-1 | 简历三格式解析 | `jobpilot/parse/resume.py` | ✅ |
| S1-2 | 事实台账确认拦截 | `jobpilot/domain/facts.py` | ✅ |
| S1-3 | 六槽位追问 | `jobpilot/domain/slots.py` | ✅ |
| S1-4 | 能力盘点 + 9 份 fixture | `jobpilot/parse/capability.py` `fixtures/build_fixtures.py` | ✅ |
| S2-1 | 模板 DSL + DOCX | `jobpilot/render/dsl.py` `docx_builder.py` | ✅ |
| S2-2 | PDF 三级导出 | `jobpilot/render/pdf_export.py` | ✅ |
| S2-3 | 五项校验 + ATS | `jobpilot/render/verify.py` | ✅ |
| S2-4 | 幂等渲染 + 预览 | `jobpilot/render/renderer.py` | ✅ |
| S3-1 | 五维评分 + 封顶 | `jobpilot/domain/scoring.py` | ✅ |
| S3-2 | 规则硬筛 | `jobpilot/domain/filtering.py` | ✅ |
| S3-3 | LangGraph 主图/评分子图 | `jobpilot/graph/*` | ✅ |
| S4-1 | 定制 + 禁增事实 | `jobpilot/llm/tasks.py` | ✅ |
| S4-2 | 逐句事实校验 | `jobpilot/domain/factcheck.py` | ✅ |
| S4-3 | 版本 / 区块改稿 / diff | `jobpilot/render/versions.py` | ✅ |
| S5-1 | CDP / 定位 / 风险 | `jobpilot/browser/*` | ✅ |
| S5-2 | 采集流水线 + 断点 | `jobpilot/collect/*` | ✅ |
| S6-1 | 四道闸门 + 队列 | `jobpilot/domain/gates.py` `send/queue.py` | ✅ |
| S6-2 | 十步发送 + 送达校验 | `jobpilot/send/sender.py` | ✅ |
| S6-3 | 招呼语九约束 | `jobpilot/send/greeting.py` | ✅ |
| S7-1 | 双校验匹配 + 分类 + 去重 | `jobpilot/send/monitor.py` | ✅ |
| S7-2 | 待确认迁移 + 时间线 | `jobpilot/domain/state_machine.py` | ✅ |
| S8-1 | 准备包 + 追问 + 评分 | `jobpilot/interview/*` | ✅ |
| S8-2 | 复盘 + 题库 + 多 Agent | `jobpilot/interview/*` | ✅ |
| S9-1 | 任务 / 漏斗 / 对账 / 周报 | `jobpilot/ops/*` | ✅ |
| S9-2 | 评测 8 组 + 门禁 | `jobpilot/eval/*` `evals/*` | ✅ |
| S9-3 | CLI + Web + 演示种子 | `jobpilot/cli` `jobpilot/web` `ops/seed.py` | ✅ |

## 验证命令

```powershell
python -m pytest -q
python -m mypy jobpilot
python -m ruff check .
python -m pytest --cov=jobpilot
jobpilot doctor
```
