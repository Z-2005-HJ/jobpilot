# S0 · 工程地基

## 目标
建立可运行、可验证、可回滚的单机工程底座：配置、数据层、模型网关、观测与状态契约。

## 范围
- 仓库骨架、`pyproject.toml`、`AGENTS.md` / `CLAUDE.md`。
- 配置三源优先级：代码默认 < `config.yaml` < 环境变量（`JOBPILOT_*`）。
- SQLite + SQLAlchemy 2.0 ORM，Alembic 初始迁移，`upgrade → downgrade → upgrade` 往返。
- 统一 LLM 网关：供应商无关、结构化输出、schema 校验、指数退避（≤3）、token/成本记账。
- PII 中间件：手机号 / 邮箱 / 身份证 / 住址；可逆映射仅内存。
- structlog trace：`trace_id/job_id/stage/track/model_version/prompt_version/kb_version/agent_name`。
- LangGraph State 无死字段；`doctor` 五项自检。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S0-01 | 单语言 Python，无 Node/前端构建链 | 仓库无 package.json |
| REQ-S0-02 | 配置优先级正确 | `test_config_priority` |
| REQ-S0-03 | LLM 输出 schema 校验 + 重试 + 记账 | `test_gateway_retries_*` |
| REQ-S0-04 | Alembic 可升级/回滚 | `test_alembic_roundtrip` |
| REQ-S0-05 | PII 入口脱敏 | `test_pii_masked_*` |
| REQ-S0-06 | trace 串联事件与模型调用 | `test_trace_id_links_*` |
| REQ-S0-07 | State 字段必须有写入边 | `test_no_dead_state_fields` |
| REQ-S0-08 | Doctor 五项检查、失败非零退出 | `test_doctor_five_checks` |
| REQ-S0-09 | 冻结抽象变更需 ADR | `docs/adr/*` |

## 接口
- `Settings` / `get_settings()` / `reset_settings()`。
- `session_scope()` / `init_db()` / `configure()`。
- `Gateway.complete(...)` / `complete_sync(...)`。
- `record(job_id, action, detail, trace_id)`。
- `JobPilotState` / `InterviewState`。

## 数据
`jobs / facts / score_traces / resume_versions / deliveries / history / risk_events / safety_state / llm_calls` 为主干；其余阶段表见对应 spec。history 只追加。

## 风险
- 环境无 Python 3.11 时以 3.10 兼容运行（不使用 3.11 专有语法）。
- Word COM 缺失时 PDF 降级为 reportlab，并在报告中显式标注 `fidelity=degraded`。
