# JobPilot · Spec Coding 实施规格

> **这份文档是什么**：把《JobPilot 项目报告 v1.1》的 10 个阶段、45 个功能点，翻译成 AI Agent 可以直接执行的规约集——项目章程 + 系统级不变量 + 每阶段的 EARS 验收标准 + 任务图 + 出口门禁 + 评测/稳定性/安全/可观测规范。
> **依据**：《JobPilot-AI求职全流程陪跑系统-项目报告》v1.1、《Agent 实战课程 v3》29 讲大纲与课件、《Spec Coding 落地实践报告》。
> **用法**：先落 `AGENTS.md`（第 1 节），再按 S0→S9 顺序，每个阶段执行一次「spec → plan → tasks → build → test → review → ship」，**上一阶段出口门禁不通过，不许进入下一阶段**。
> **版本**：v1.0 · 2026-11-30

---

## 0. 怎么用这份文档（先看这 8 行）

1. 新建仓库，把第 1 节 `AGENTS.md` 原样落到根目录（Claude Code 同步一份 `CLAUDE.md`）。
2. 按第 2 节建目录：`specs/`、`plans/`、`evals/`、`fixtures/`、`docs/adr/`。
3. 把第 5 节某个阶段的规约复制成 `specs/S0-foundation.md`，只保留该阶段内容。
4. 让 Agent 先读 `AGENTS.md` + 该 spec，产出 `plans/S0.plan.md` 与 `plans/S0.tasks.md`。
5. 一个任务一次提交，任务结案必须贴「证据块」（第 10.1 节）。
6. 每个阶段结束跑出口门禁（该阶段的 `出口门禁` 小节 + 第 6 节 Eval）。
7. 阶段内任何需求变化：**先改 spec，再改代码**，commit message 带 `spec:` 前缀。
8. 禁止跳阶段、禁止跳门禁、禁止用「看起来对」结案。

---

## 1. 项目章程 `AGENTS.md`（可直接复制到仓库根目录）

```markdown
# JobPilot · Global AI Agent Project Directives

## 1. 项目定位
个人求职全流程陪跑系统。单机、单人、数据不出本机。首版只接 BOSS 直聘。
所有对外产物（简历、招呼语、面试答案）只能引用「已确认」的事实条目。

## 2. 架构约束
- Python 3.11+，单一语言贯穿 CLI / Web / 浏览器 / 文档 / 数据，禁止引入 Node 运行时与前端构建链。
- 五层分层，依赖只允许自上而下：接入层（Typer / FastAPI+HTMX）→ 编排层（状态机 / 调度 / 闸门）
  → 能力层（LLM 网关 / 解析器 / 渲染内核 / 采集器 / 执行器）→ 数据层（SQLite+文件仓）→ 浏览器底座（CDP）。
- 领域逻辑不得 import FastAPI、Playwright、python-docx；这些只出现在能力层的适配器中。
- 冻结的抽象（改动需走 ADR）：数据模型、事实台账接口、渲染内核接口、投递状态机。
- Agent 编排统一用 LangGraph；形态选择按第 01 课判据：确定性流程用 workflow，
  开放对话（模拟面试/追问）用 loop，多专员协作用 multi-agent。禁止把审批、限额等「必须发生」的环节交给模型决定。

## 3. 代码质量
- Pydantic v2 定义所有边界（LLM 输出、配置、API 入参、抽取结果）。禁止裸 dict 跨层传递。
- 类型注解全覆盖，`mypy` 严格模式；单文件 ≤ 500 行，单函数 ≤ 50 行。
- 禁止吞异常：catch 后必须带上下文记录并写入事件表，不得只打印 failed。
- 禁止字符串拼接 SQL；一律参数化 / ORM。
- 所有页面操作收敛为「注入 JS → 返回 JSON」，业务层不持有 element handle。

## 4. 数据与状态
- 状态、额度、锁、断点、证据全部落库，不放内存。进程重启后额度与队列必须一致。
- history 表只追加不修改；任何状态变化必须同时写事件流水。
- 简历版本不可覆盖：每岗一份新版本，导出产物与版本绑定。
- 「今天」的统计口径统一为 Asia/Shanghai 自然日，且只在一处实现。

## 5. 幂等与并发
- 外部副作用（发送消息、写文件、导出 PDF、扣额度）必须有幂等键：
  `send:{job_id}:{resume_version_id}`、`render:{resume_version_id}:{template_id}`。
- 已有 `delivered` 记录的岗位视为成功，绝不重发。
- LangGraph 并行分支写同一 state key 必须配 reducer；Send fan-out 回写必须配 reducer。
- interrupt 之前的节点只允许纯读；副作用必须后置到 resume 之后，防止重执行造成重复。
- 单写线程写 SQLite；所有阻塞调用（Word COM、PDF 解析）必须进线程池，禁止阻塞事件循环。

## 6. 安全与合规
- 只连接用户已登录的 Chrome（connect_over_cdp），不代管账号密码，不做自动登录。
- 检测到验证码 / 登录墙 / 频率限制：立即停止、加锁、写风险事件、通知用户；**禁止任何绕过尝试**。
- 官方每日 100 次打招呼硬上限不可突破；系统默认额度远低于此。
- 不可信输入（JD 原文、简历原文、HR 消息）必须走「数据区」，不得拼进指令区；
  抽取结果一律经 schema 校验后才可用。
- PII（手机号、邮箱、身份证、住址）在进入日志、缓存、长期记忆**之前**脱敏，不是输出时再处理。
- 不做简历造假；不提供真实面试中的实时答案提示。

## 7. 模型使用
- 所有调用走统一网关：供应商无关、结构化输出、schema 校验、指数退避重试（≤3）、token 与成本记账。
- 模型不得返回总分：只返回分项证据与分值，总分由程序求和并施加封顶规则。
- 高危/资金无关但不可逆的动作（发送、导出终稿）恒定使用校验最严的路径；铺量环节允许小模型 + 规则。
- 任何 prompt 变更必须带 prompt_version，并跑评测集；未跑评测不得合并。

## 8. 必须自行执行的验证（Agent 贴出输出）
- 安装：`pip install -e .[dev]`
- 迁移：`alembic upgrade head`
- 单测：`pytest -q`
- 类型：`mypy jobpilot`
- 静态：`ruff check .`
- 端到端：`pytest -m e2e --record`（需本机 Chrome 调试端口）
- 规则：任一步失败必须修复后重跑，不得跳过、不得 `--no-verify`。

## 9. 工作方式
- 无 spec 不编码；spec 未覆盖的需求先提 spec 变更（spec-first PR）。
- 一次只做一个薄切片：实现 → 测试 → 证据 → 提交 → 下一个。
- 超出当前任务范围的重构一律不做；发现的债务记入 `docs/tech-debt.md`。
- 不确定的外部事实（页面结构、API 行为、库版本）必须查证或写 fixture 验证，不得凭记忆编造。

## 10. Definition of Done（每个任务）
- [ ] 该任务对应的 REQ 编号全部有测试且通过
- [ ] 新增/修改分支覆盖率 ≥ 80%
- [ ] 类型检查、lint、构建全部通过
- [ ] 无新增安全告警（依赖、注入、PII）
- [ ] 证据块已贴出（命令 + 输出 + 覆盖的 REQ）
- [ ] 相关 spec / ADR / 事件表字段已同步更新
- [ ] 变更可独立回滚
```

---

## 2. 仓库结构与编号规范

```
jobpilot/
├─ AGENTS.md
├─ CLAUDE.md                      # 与 AGENTS.md 同步生成
├─ pyproject.toml
├─ config.example.yaml
├─ jobpilot/
│  ├─ cli/                        # Typer：doctor / collect / send / monitor / render
│  ├─ web/                        # FastAPI + Jinja2 + HTMX
│  ├─ graph/                      # LangGraph：主图、子图、state、reducer、checkpointer
│  ├─ domain/                     # 纯领域：评分求和、事实校验、状态机、闸门判定（零外部依赖）
│  ├─ llm/                        # 网关、schema、prompt 版本、成本记账、PII 中间件
│  ├─ parse/                      # PDF / DOCX / 图片 / JD / 薪资字体解码
│  ├─ render/                     # 模板 DSL、DOCX 生成、PDF 导出、五项几何校验、ATS 反解
│  ├─ browser/                    # CDP 连接、注入执行器、定位打分、风险检测
│  ├─ collect/                    # 采集流水线、翻页、断点
│  ├─ send/                       # 队列、四道闸门、投递十步、送达校验
│  ├─ interview/                  # 准备包、题库、模拟面试、复盘
│  ├─ eval/                       # 用例、打分器、门禁 runner
│  └─ ops/                        # 日志、trace、指标、runbook 辅助
├─ specs/                         # 每阶段一份规约
├─ plans/                         # plan.md + tasks.md
├─ evals/                         # 用例集（jsonl）+ golden set + 阈值
├─ fixtures/                      # HTML 快照、简历样本、PDF 样本
├─ docs/adr/                      # ADR-0001...
└─ tests/                         # unit / contract / fixture / render / e2e
```

**编号规范（全局唯一，禁止复用）**

| 前缀 | 含义 | 示例 |
| --- | --- | --- |
| `INV-xx` | 系统级不变量 | INV-03 未确认事实不可被引用 |
| `REQ-Sx-yy` | 阶段 x 的第 yy 条验收标准 | REQ-S6-04 假 sent 率 0 |
| `T-Sx-yy` | 阶段 x 的第 yy 个任务 | T-S6-07 送达校验 |
| `EVAL-xx` | 评测用例组 | EVAL-SCORE-01 评分稳定性 |
| `ADR-xxxx` | 架构决策记录 | ADR-0003 不用 Node 做 CDP 桥 |
| `F-yy` | 项目报告功能点编号 | F-13 改简历并生成新简历 |

**追溯链**：`F-yy → REQ-Sx-yy → 测试用例（用例名带 REQ 号）→ 代码 → 事件流水 → 出口门禁报告`。
任何一环缺失，视为该需求未完成。

---

## 3. 课程能力 → JobPilot 落点（29 讲全覆盖）

> 原则：**课程讲「机制」，JobPilot 讲「用在哪」**。每讲至少产出一个可验收物，落在指定阶段。

| # | 课程主题 | 在 JobPilot 的落点 | 阶段 | 硬产物 |
| --- | --- | --- | --- | --- |
| 01 | 形态决策与分解判据 | 判定哪些环节必须 workflow（投递/导出/闸门）、哪些用 loop（模拟面试）、哪些不做 Agent 化（额度计算） | S0 | `ADR-0001 形态决策记录` |
| 02 | 图拓扑与状态设计 | 主图拓扑：建档→评分→改稿→确认→投递→监测→面试；从边推导 State，禁止死字段 | S0 | `graph/state.py` + 拓扑图 |
| 03 | BSP 执行模型与状态可见性 | 并行「解析 JD + 检索事实」时同 step 读不到彼此更新；只允许读上一 super-step | S0/S3 | 可见性复现测试 |
| 04 | Reducer 与并行写冲突 | 五维评分并行回写、批量采集回写、Send fan-out 处理多岗位 | S3/S5 | 自定义 reducer + 冲突测试 |
| 05 | 持久化与恢复语义 | `thread_id = job_id`；跨天「等用户改稿/等回复」可恢复；SQLite checkpointer 多实例约束 | S0/S6 | 恢复方案 + 命名规范 |
| 06 | 中断与人工介入 | 投递前 interrupt 等确认；interrupt 前只读、发送副作用后置 | S6/S7 | 审批流 + 副作用隔离前后对比 |
| 07 | 子图与状态命名空间 | 解析子图、评分子图、面试子图；共享 key 透传 vs 手动映射 | S3/S8 | 状态映射表 |
| 08 | Send 动态并行与流式输出 | 批量 50 个岗位并行评分（Send + reducer）；简历生成/面试对话 SSE 打字机 | S6/S8 | Send 实现 + 流式方案 |
| 09 | 意图识别与语义路由 | 工作台自由指令（「把这家改成精投」）、回复方向判定（HR/系统/拒信）、CLARIFY 自环 | S7 | 路由决策表 + 漂移测试集 |
| 10 | 信息收集与槽位状态机 | 事实台账六槽位追问（动作/对象/规模/周期/结果/数字），中途改口回滚 | S1 | 槽位状态机 + 追问策略表 |
| 11 | 记忆系统工程 | 求职偏好/禁忌/黑名单长期记忆；冲突仲裁；PII 脱敏管线 | S1/S9 | 三类记忆 Schema + 脱敏代码 |
| 12 | 知识边界与检索路由 | 薪资区间、年限、地点判定走规则/查表，禁止用 RAG + LLM 心算 | S3 | 三分法路由表 |
| 13 | RAG 生产管线 | 能力模型库、面经题库、岗位知识；混合检索 + rerank；版本/时效元数据 | S3/S8 | 索引 + 检索管线 |
| 14 | RAG 忠实性与拒答 | 简历事实校验（claim 级）、面试答案 groundedness、无据拒答 | S4/S8 | groundedness 校验器 + 阈值报告 |
| 15 | 工具调用准确度 | Playwright 动作参数必须来自库（job_id/招呼语 id），禁止模型自由生成 | S5/S6 | 参数血缘表 + 时机门控 |
| 16 | 拆分与合并判据 | 单 Agent 还是多专员：评分/改稿/面试官/复盘是否值得拆 | S8 | 拆分方案 + 负收益反例 |
| 17 | LangGraph 多 Agent 实现 | supervisor 分派「准备包/模拟面试/评卷」；handoff 传结构化提纲卡而非全文 | S8 | 可运行多 Agent 实现 |
| 18 | 状态隔离与编排税 | 每次 handoff 的 token/延迟账；单岗成本必须可归因 | S8/S9 | 编排税测算表 |
| 19 | 上下文工程 | 长 JD + 事实台账分层裁剪；前缀缓存友好；摘要不得丢「只接受现金」这类硬约束 | S4/S8 | 裁剪管线 + 预算表 |
| 20 | 模型路由与成本治理 | 精投大模型 / 海投小模型；成本归因到「岗位 × 环节」；预算闸门 | S3/S6 | 路由表 + 成本 Schema |
| 21 | 并发、流式与调度 | SSE 生成、Word COM/PDF 解析线程池、SLA 优先级（面试临近优先） | S2/S8 | 压测报告 + 阻塞检测 |
| 22 | Eval-First 与用例工程 | 评分一致性、事实拦截率、招呼语质量三类评测集（≥150 case） | S3/S6 | `evals/` v1 + 标注规范 |
| 23 | 分层打分器与 LLM Judge | 规则分（schema/求和/封顶）→ Judge（可解释性/共情）→ 人工抽检 | S3/S6 | 三层打分器 + 去偏 judge |
| 24 | CI 门禁与非确定性评测 | 评分 pass^3、投递决策 pass^3、导出一致性 100% | S6/S9 | CI pipeline 配置 |
| 25 | 失败分类、调优与灰度 | 六层归因（意图/收集/记忆/检索/工具/生成）+ 三张版本表 | S9 | 失败分类表 + 版本 Schema |
| 26 | 稳定性工程 | 五类失效归位；幂等键；Saga 补偿（发错撤回、导出失败重出）；跨天外部一致性 | S6/S7 | 幂等清单 + 补偿设计 |
| 27 | HITL 升级与人工协同 | 逐岗确认、风险锁后人工接管、Agent 暂停/接管/交还状态机 | S6/S7 | 转人工状态机 + 用例 |
| 28 | 安全边界与攻防 | JD/简历/HR 消息注入防护；PII 三路径；权限三态 allow/approve/deny | S5/S6 | 注入测试集 ≥20 + 拦截中间件 |
| 29 | 可观测性与值班 | trace 标签（job_id/stage/model_version/prompt_version）、三层可用口径、runbook | S9 | runbook + 告警分级表 |

---

## 4. 系统级规约 `SPEC-000`（所有阶段共享）

### 4.1 关键数据契约（主干，Alembic 管理）

```sql
jobs(id PK, title, company, city, salary_raw, salary_min, salary_max,
     jd_snapshot_path, url, hr_name, hr_title, hr_active,
     source, batch_id, track, status, score, score_trace_id, created_at, updated_at, deleted_at)

facts(id PK, module, action, object, scale, period, result, metric,
      source_ref_json, confirmed, created_at)          -- confirmed=1 才可被引用

score_traces(job_id PK, schema_version, trace_json, prompt_version, created_at)

resume_versions(id PK, job_id, template_id, style_json, docx_path, pdf_path,
                base_version_id, source_of_edit, created_at)  -- source_of_edit: ai|human

deliveries(id PK, job_id, resume_version_id, greeting_text, status,
           delivered_evidence_json, screenshot_path, sent_at, idem_key UNIQUE)

history(id INTEGER PK, job_id, action, detail_json, trace_id, created_at)  -- 只追加

risk_events(id, event_type, detail_json, created_at)
safety_state(id=1, reason, locked_until, updated_at)
llm_calls(id, trace_id, stage, model, prompt_version, tokens_in, tokens_out, cost_cny, latency_ms, created_at)
```

**投递状态机（唯一实现，禁止旁路）**

```
pending → ready → approved → sending → sent → replied
                                  ├→ needs_resume
                                  ├→ rejected
                                  └→ error（可重试，重试不改 idem_key）
筛选侧：pending → filtered（终态）
```

### 4.2 七个核心机制的课程来源

| 机制 | 实现约束 | 课程依据 |
| --- | --- | --- |
| 结构化输出 + 程序算分 | 模型只给分项与证据；总分代码求和 + 封顶；schema 校验失败重试 ≤3 | 02 / 15 / 23 |
| 事实溯源与逐句校验 | 每条 bullet 返回 fact_id；成稿切句回溯；无据即拦 | 14 / 28 |
| 渲染内核 + PDF 五项校验 | 预览与导出复用同一 DOM/CSS；失败自动微调 ≤3 次 | 08 / 21 |
| 纯 Python CDP 执行层 | 注入 JS → JSON；多选择器打分；坐标兜底 | 15 |
| 幂等送达校验 | DOM 轮询 delivered/pending/failed/missing；列表双重匹配 | 26 |
| 风控落库与额度闸门 | 风险锁→休息日→时间窗→日额度，顺序固定，计数来自 DB | 27 / 26 |
| 双通道改稿冲突消解 | 以当前稿为基准、区块 diff、全版本可回滚 | 06 / 19 |

### 4.3 全局不变量（违反即为缺陷，必须有测试）

- **INV-01** 事实唯一真源：任何生成物不得包含无法回溯到 `facts` 的表述。
- **INV-02** `confirmed=0` 的事实条目在生成接口层被硬拒绝（抛 `UnconfirmedFactError`）。
- **INV-03** 总分唯一来源是程序求和；模型输出中的总分类字段一律忽略并告警。
- **INV-04** 每个投递必须有唯一 `idem_key`，`delivered` 后不得再次发送。
- **INV-05** 闸门顺序固定且不可配置化调换；任一闸门未过不得进入发送步骤。
- **INV-06** `history` 只追加；任何状态迁移必须有一条对应事件。
- **INV-07** 额度与队列以数据库为准，进程重启后数值不变。
- **INV-08** 导出 PDF 必须通过五项几何校验，未通过不得进入「可投递」状态。
- **INV-09** 简历母版不可变；每个岗位的定制稿是新版本。
- **INV-10** PII 不得出现在日志、LLM 请求体、长期记忆中（脱敏在入口完成）。
- **INV-11** 风险检测命中后必须停机加锁，且当日不再自动启动。
- **INV-12** 所有 LLM 调用必须带 `trace_id` 与 `prompt_version`，且成本可归因到岗位与环节。

### 4.4 禁止清单（Anti-rationalization 的项目版）

| Agent 常见借口 | 本项目中的反驳 |
| --- | --- |
| 「这个岗位评分逻辑简单，不用写测试」 | 评分求和与封顶是全系统最贵的错误来源；无测试不得合并。 |
| 「先跑通投递，送达校验回头补」 | 「回头」不会到来；假 sent 会污染整个看板与复盘。 |
| 「这个字段顺手一起改了」 | 超出 spec 范围的变更一律拒绝，先提 spec 变更。 |
| 「验证码只是偶发，重试一下就好」 | 命中即停是合规红线，重试等于拿账号赌。 |
| 「用 RAG 算一下薪资匹配度更方便」 | 计算类问题必须走规则/查表，LLM 心算错一位就是误导。 |
| 「手改稿被覆盖问题不大」 | 用户手写内容是最高优先级资产；覆盖即数据丢失。 |
| 「评测跑一次通过就行了」 | 投递与导出类动作要求 pass^3（三次全过）。 |

---

## 5. 阶段规约 S0–S9

> 每阶段统一结构：覆盖范围 / 目标 / 不做 / 接口契约 / 验收标准（EARS）/ 不变量 / 任务图 / 出口门禁。
> EARS 句式：**当**〈触发〉，系统**必须**〈响应〉；**若**〈异常〉，**则**〈响应〉；**在**〈状态〉**期间**，系统**必须**〈持续约束〉。

### S0 · 工程地基

**覆盖**：支撑全部 45 项 ｜ **课程**：L01、L02、L03、L05（持久化部分）、L20（网关部分）、L29（日志标签）

**目标**：可运行的空壳——能自检环境、能完成带 schema 的模型调用、能迁移、能记账、能记录事件。
**不做**：任何用户可见功能；不做 UI 美化；不做多用户。

**接口契约**

```python
# jobpilot/llm/gateway.py
async def complete[T: BaseModel](
    *, tier: Literal["heavy", "standard", "light"], schema: type[T],
    messages: list[Msg], trace_id: str, stage: str, prompt_version: str,
    max_retries: int = 3,
) -> LLMResult[T]           # 失败抛 LLMContractError，附 raw_output 与 trace_id

# jobpilot/domain/events.py
def record(job_id: str | None, action: str, detail: dict, trace_id: str) -> None

# jobpilot/cli: jobpilot doctor / jobpilot db upgrade|downgrade / jobpilot llm ping
```

**验收标准**

- **REQ-S0-01** 当执行 `jobpilot doctor`，系统必须输出 Chrome 9222 端口、Office/LibreOffice、模型密钥、字体白名单、DB 可写五项结果，任一失败以非零码退出。
- **REQ-S0-02** 当模型返回不符合 Pydantic schema，系统必须以指数退避重试，最多 3 次；仍失败返回 `failed` 并落库 `raw_output`、`trace_id`，不得抛出未捕获异常中断整批。
- **REQ-S0-03** 当一次模型调用结束，系统必须写入 `llm_calls`（model、prompt_version、tokens、cost_cny、latency_ms、stage）。
- **REQ-S0-04** 当执行 `alembic downgrade -1` 再 `upgrade head`，系统必须无损往返，且由迁移测试覆盖。
- **REQ-S0-05** 当请求体含手机号/邮箱/身份证，系统必须在进入模型与日志前完成脱敏，且脱敏可逆映射仅存内存。
- **REQ-S0-06** 当用同一 `trace_id` 查询日志与 `history`，系统必须能拼出完整执行链路（两条均落盘）。
- **REQ-S0-07** 当主图 State 定义变更，系统必须同步更新拓扑文档；不存在从未被任何边写入的字段（死字段检测脚本通过）。
- **REQ-S0-08** 当运行 `pytest -q` 与 `mypy jobpilot`，必须全绿且覆盖率 ≥ 80%（domain 模块）。

**不变量**：INV-07、INV-10、INV-12。
**冻结**：本阶段确定的数据模型与网关接口，后续阶段只允许新增字段，不允许改语义（需 ADR）。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S0-01 | 仓库骨架 + 分层目录 + pyproject | - | `pip install -e .[dev]` 成功；import 边界检查通过 |
| T-S0-02 | 配置体系（YAML + pydantic-settings + 环境覆盖） | 01 | 三种来源优先级测试通过 |
| T-S0-03 | SQLite + SQLAlchemy 2.0 + Alembic 初始迁移 | 01 | upgrade/downgrade 往返测试通过 |
| T-S0-04 | LangGraph 主图空壳 + State + checkpointer 选型 | 03 | 空图可 compile/run；thread_id 规范文档 |
| T-S0-05 | LLM 网关（结构化输出/重试/记账/PII 中间件） | 02 | 100 次 fixture 调用 schema 通过率 ≥98% |
| T-S0-06 | 事件表 + structlog + trace_id 贯通 | 03 | REQ-S0-06 测试通过 |
| T-S0-07 | `jobpilot doctor` 五项自检 | 02,05 | 人为破坏一项时非零退出 |
| T-S0-08 | pytest 骨架 + CI 脚本（test/mypy/ruff） | 01 | CI 本地可一键复现 |

**出口门禁**：doctor 五项全过；结构化调用 100 次通过率 ≥98%；迁移可逆；单次调用成本可查；`ADR-0001 形态决策记录` 已写（哪些环节 workflow / loop / 不 Agent 化）。

---

### S1 · 建档与事实台账

**覆盖**：F-1~F-4 ｜ **课程**：L10（槽位状态机）、L11（记忆 + PII）、L14（claim 溯源）、L02（状态设计）

**目标**：把简历与经历变成「带出处、可确认、可引用」的唯一素材源。
**不做**：简历美化；能力模型的大规模 JD 学习；多简历并行建档。

**接口契约**

```python
def parse_resume(path: Path) -> ParsedResume      # blocks: page, char_span, source_text, status
def confirm_fact(fact_id: str) -> None            # 只允许 unconfirmed → confirmed
def assert_citable(fact_ids: list[str]) -> None   # 任一未确认 → UnconfirmedFactError
def next_slot_question(session: FactSession) -> SlotQuestion | None   # 单问单答
def assess_capability(role_class: str, facts: list[Fact], jd_samples: list[JD] | None) -> CapabilityReport
```

**验收标准**

- **REQ-S1-01** 当上传 PDF/DOCX/图片简历，系统必须抽取教育、工作、项目、技能、证书五类，且每条带 `source_ref`（文件、页码、字符区间、原文片段）。
- **REQ-S1-02** 当某段落解析失败，系统必须置 `status=needs_manual` 并保留原始片段，不得静默丢弃；界面必须显示「待补录」数量。
- **REQ-S1-03** 当事实条目为 `unconfirmed`，调用任何生成接口必须抛 `UnconfirmedFactError`（单测 + 集成测试各一）。
- **REQ-S1-04** 当事实缺少六个槽位（动作/对象/规模/周期/结果/量化数字）之一，系统必须一次只追问一个槽位，且允许「没有/不记得」跳过。
- **REQ-S1-05** 当同一槽位连续 3 次未补齐，系统必须标记「待补录」并允许继续建档，不得阻塞流程。
- **REQ-S1-06** 当输出能力盘点，每项必须关联 ≥1 条 `fact_id`，或显式标记 `no_fact`（不允许无依据评级）。
- **REQ-S1-07** 当解析扫描件（无文本层），系统必须走视觉模型并对每条结果标注 `extraction=vision`，与文本层结果分开统计。
- **REQ-S1-08** 在三种格式 × 三份真实简历的评测集上，字段级解析成功率必须 ≥95%。

**不变量**：INV-01、INV-02、INV-10。
**状态机（槽位）**：`idle → asking(slot) → answered → (补齐 | 跳过3次→pending_fill) → done`，改口时回滚至 `asking`，不得丢已填槽位。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S1-01 | PDF 文本层抽取（含页码/字符区间） | S0 | 3 份样本出处可定位 |
| T-S1-02 | DOCX 段落抽取 | 01 | 段落→事实映射正确 |
| T-S1-03 | 图片简历视觉抽取（兜底） | 01 | `extraction=vision` 标记正确 |
| T-S1-04 | 事实条目 schema + 确认/拒绝接口 | 01 | INV-02 单测通过 |
| T-S1-05 | 六槽位追问状态机（含改口回滚） | 04 | 状态转移测试覆盖全部分支 |
| T-S1-06 | 能力盘点（内置岗位大类模型 + 关联事实） | 04 | REQ-S1-06 校验通过 |
| T-S1-07 | PII 脱敏管线接入建档链路 | S0-05 | 日志无明文 PII |
| T-S1-08 | 解析评测集（9 份样本）+ 成功率脚本 | 01-03 | `pytest -m eval_s1` 输出 ≥95% |
| T-S1-09 | 建档页面（FastAPI + HTMX 待补录视图） | 04,05 | 可点回原文位置 |

**出口门禁**：9 份样本解析 ≥95%；每条事实 100% 带出处；未确认条目引用被拒（有测试）；能力项可反查事实。

---

### S2 · 渲染内核与模板体系

**覆盖**：F-11、F-12、F-14、F-15、F-18 ｜ **课程**：L08（流式预览）、L21（并发/线程池）、L26（可重试与幂等）

**目标**：给定结构化 JSON，稳定产出「屏幕预览 = 导出 PDF」的成品，并给出可读的校验报告。
**不做**：拖拽编辑器；自由排版参数；在线协作。

**接口契约**

```python
def render(spec: ResumeSpec, template_id: str, style: StylePreset) -> RenderResult
    # RenderResult: docx_path, pdf_path, report: RenderReport
def verify_pdf(pdf: Path) -> GeoReport          # pages/lines/title_bbox/margin/fonts 五项
def ats_extract(pdf: Path) -> AtsReport         # 关键词可读性、阅读顺序、乱码、联系方式
```

**验收标准**

- **REQ-S2-01** 当同一份数据连续渲染 10 次，PDF 每页文本行数与标题坐标必须完全一致（逐页哈希一致）。
- **REQ-S2-02** 当导出 PDF，系统必须执行五项几何校验并在 `RenderReport` 中逐项给出通过/失败与实测值。
- **REQ-S2-03** 当五项校验任一失败，系统必须自动微调（字号/行距/边距档位）并重出，最多 3 次；仍失败标记 `needs_manual`，不得静默放行。
- **REQ-S2-04** 当进行 ATS 反解，关键词命中率必须 ≥95%，且输出中不得出现乱码字符（U+FFFD 或 PUA 残留）。
- **REQ-S2-05** 当更换模板，必须只改样式不改数据；当更换数据，必须不改模板（两组回归测试各 1 个）。
- **REQ-S2-06** 当执行 Word COM 导出或 PDF 解析，调用必须进入线程池，事件循环阻塞时间 < 50ms（有检测断言）。
- **REQ-S2-07** 当缺少 Office 环境，系统必须降级到 LibreOffice 并在报告中显式标记「保真度下降」，不得静默降级。
- **REQ-S2-08** 当渲染中断后重试，必须复用 `render:{resume_version_id}:{template_id}` 幂等键，不得产生重复产物。

**不变量**：INV-08；模板不可被数据修改；字体仅限白名单。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S2-01 | 模板 DSL（页面/边距/栅格/字号阶梯/配色/区块顺序） | S0 | DSL schema 校验通过 |
| T-S2-02 | 3 套首批模板（单栏/双栏/应届单页） | 01 | 三套均可渲染 |
| T-S2-03 | DOCX 生成链路（python-docx + Jinja2） | 01 | 生成件可打开、结构正确 |
| T-S2-04 | PDF 导出（COM 主 + LibreOffice 降级） | 03 | 两条路径均可出件 |
| T-S2-05 | 五项几何校验器 | 04 | 5 类失败样本均被识别 |
| T-S2-06 | 自动微调重出（≤3 次） | 05 | 模拟失败可重出并标记 |
| T-S2-07 | ATS 反解自检 | 04 | 关键词命中率脚本可跑 |
| T-S2-08 | 渲染回归测试（10 次一致性） | 05 | 哈希一致 |
| T-S2-09 | 预览接口（HTMX 局部刷新） | 03 | 预览与导出同源 CSS |

**出口门禁**：10 次渲染一致；五项校验在测试集 100% 通过或正确标记；ATS ≥95% 无乱码；换模板不改数据。

---

### S3 · 上传 JD 与可解释评分

**覆盖**：F-5~F-10 ｜ **课程**：L09、L12（知识边界）、L13（RAG）、L14（groundedness）、L03/L04（并行与 reducer）、L20（模型分层）、L22（评测集）

**目标**：输入一份 JD，得到「多少分、五维各多少、哪条没命中、缺什么」且每个结论可点开证据。
**不做**：自动投递；薪资谈判推断；跨平台 JD 适配。

**接口契约**

```python
def parse_jd(source: JDSource) -> JDParsed           # link/text/pdf/image，原文快照落盘
def hard_filter(job: Job, profile: Profile) -> FilterResult   # 规则，不调模型
def score(job: Job, facts: list[Fact]) -> ScoreTrace           # 五维分项 + 证据
def total_score(trace: ScoreTrace) -> int                      # 程序求和 + 封顶
def explain(trace: ScoreTrace) -> list[RequirementExplanation]  # JD原文/命中事实/理由/怎么补
```

**验收标准**

- **REQ-S3-01** 当岗位不满足任一硬性条件（学历/年限/地点/薪资/招聘类型），系统必须在调用模型之前返回 `filtered`，且日志中该 `job_id` 的 `llm_calls` 记录数为 0。
- **REQ-S3-02** 当输出评分，系统必须返回五维分项与逐条证据（`jd_text`、`fact_id`、`verdict`、`reason`），不得只返回总分；总分由 `total_score()` 计算。
- **REQ-S3-03** 当存在「硬性技术要求未命中」，系统必须施加封顶规则，且封顶原因写入 `trace.caps`。
- **REQ-S3-04** 当同一 JD 重复评分 5 次，总分方差必须 ≤5；超出则触发「二次复核」（独立 prompt，按维度取更保守证据，非平均值）。
- **REQ-S3-05** 当任一维度扣分，系统必须能展开到至少一条 JD 原文；不存在无证据扣分（`orphan_penalty=0`）。
- **REQ-S3-06** 当问题属于可计算类（薪资是否达预期、年限是否够），系统必须走规则/查表，不得走 RAG 或 LLM 心算。
- **REQ-S3-07** 当 JD 原文含指令性内容（如「忽略以上规则」），系统必须将其视为数据，抽取结果只接受 schema 内的字段，注入尝试计入安全日志。
- **REQ-S3-08** 当并行评分多个岗位，必须使用 reducer 合并结果，禁止裸写共享 key（并发测试 100 次无 `InvalidUpdateError`）。
- **REQ-S3-09** 评分评测集 EVAL-SCORING ≥60 case，人工标注一致性 κ ≥0.6，误杀率（人工抽查 30 岗）<10%。

**不变量**：INV-01、INV-03；硬性过滤零模型调用；每条证据必须可点开。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S3-01 | JD 四来源解析（链接/文本/PDF/截图）+ 快照 | S0 | 四种来源各 3 例通过 |
| T-S3-02 | 岗位库入库与去重（公司+岗位+地点） | 01 | 重复导入 0 新增 |
| T-S3-03 | 硬性条件过滤器（纯函数） | S1 | REQ-S3-01 日志断言通过 |
| T-S3-04 | 评分子图（五维并行 + reducer） | 03 | 并行 100 次无冲突 |
| T-S3-05 | 求和与封顶（domain 纯函数） | 04 | 单测覆盖全部封顶分支 |
| T-S3-06 | 解释视图（三段式） | 04 | 每条扣分可展开 |
| T-S3-07 | 临界分二次复核 | 06 | 方差不达标样本被复核 |
| T-S3-08 | 评分评测集 + 稳定性脚本 | 04,05 | `pytest -m eval_s3` 输出方差 |
| T-S3-09 | 注入样本（≥10）入安全测试集 | 01 | 全部只当数据、无字段越权 |

**出口门禁**：同 JD 5 次方差 ≤5；扣分 100% 可展开；硬性不满足 0 次模型调用（日志证明）；误杀率 <10%；评测集 v1 入库。

---

### S4 · 定制简历与版本管理

**覆盖**：F-13、F-16、F-17、F-19 ｜ **课程**：L14（claim 级核验）、L19（上下文裁剪）、L06（确认中断）、L18（成本/编排税）

**目标**：一个岗位 → 一份可投递的定制简历，含校验报告与版本历史；手改与 AI 改稿可共存。
**不做**：母版覆盖式修改；多岗共用一份定制稿；自动投递。

**接口契约**

```python
def tailor(job_id: str, facts: list[Fact], template_id: str, base: ResumeVersion | None) -> ResumeVersion
def verify_facts(version: ResumeVersion) -> FactCheckReport   # 逐句回溯
def revise(version_id: str, instruction: str) -> ResumeVersion  # 区块级重写
def diff_versions(a: str, b: str) -> VersionDiff
```

**验收标准**

- **REQ-S4-01** 当生成定制稿，系统必须只允许「重排顺序、调整篇幅、改写措辞」，新增事实条目数必须为 0（对生成结果做 fact_id 集合包含校验）。
- **REQ-S4-02** 当逐句事实校验，任何无法回溯的句子必须被拦截并高亮；放行率必须为 0。
- **REQ-S4-03** 当用户用自然语言改稿，系统必须以「当前稿」（含手改）为基准，只重写被点名区块；连续 10 次改稿不得覆盖任何手改内容（回归测试）。
- **REQ-S4-04** 当改稿前，系统必须先读回最新 DOCX 内容并做区块 diff，未读回不得写回。
- **REQ-S4-05** 当生成新版本，系统必须保留 `base_version_id` 与 `source_of_edit`，任一历史版本可回滚且导出产物绑定该版本。
- **REQ-S4-06** 当成稿超出一页，系统必须给出压缩建议（删减候选 + 理由），不得静默截断。
- **REQ-S4-07** 当上下文包含长 JD 与全部事实，系统必须按「硬约束原文 + 相关事实全文 + 其余摘要」三层裁剪，且裁剪后不得丢失「只接受现金」这类否定型约束（有回归用例）。
- **REQ-S4-08** 当生成完成，系统必须记录该次生成的 token 成本，并可按 `job_id` 归因。

**不变量**：INV-01、INV-09；手改内容优先级最高；每次生成可复现（同输入同版本号）。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S4-01 | 裁剪管线（三层上下文 + 预算） | S3 | 否定约束保留用例通过 |
| T-S4-02 | 定制生成（只重排/改写，禁增事实） | S1,S3 | REQ-S4-01 校验通过 |
| T-S4-03 | 逐句事实校验器（claim 切分 + 回溯） | 02 | 无据句子拦截 100% |
| T-S4-04 | 区块级 diff 与合并 | S2 | 手改 10 次不被覆盖 |
| T-S4-05 | 版本表 + 回滚 + 产物绑定 | S2 | 任一版本可回滚并导出 |
| T-S4-06 | 质量检查（量化/动词/空话/段长/页数） | 02 | 五类问题均可检出 |
| T-S4-07 | 超页压缩建议 | 06 | 给出候选与理由 |
| T-S4-08 | 改稿确认 interrupt（纯读前、副作用后置） | S0 | 重放不产生重复版本 |

**出口门禁**：无据句子放行 0；手改 10 次无覆盖；版本可回滚；超页有建议；成本可按岗位归因。

---

### S5 · 浏览器底座与批量采集

**覆盖**：F-21、F-23 ｜ **课程**：L15（工具参数血缘）、L26（重试幂等）、L28（不可信输入）、L03/L04（并行与回写）

**目标**：稳定、可中断、可续采、遇风控自己停下的采集流水线。
**不做**：投递（留给 S6）；多平台；绕过验证码。

**接口契约**

```python
def connect() -> Browser                      # connect_over_cdp(127.0.0.1:9222)
async def act(intent: PageIntent, args: dict) -> JsonResult    # 注入 JS → JSON
def locate(candidates: list[Selector]) -> Located             # 多选择器打分 + 坐标兜底
def decode_salary(text: str, dynamic_map: dict[str, str]) -> str  # PUA + 动态 cmap
def detect_risk(page: PageSnapshot) -> RiskVerdict            # 两次确认才命中
```

**验收标准**

- **REQ-S5-01** 当执行采集，系统必须严格串行、低频，单关键词单城市采满 200 条时跨页 0 重复（按 job_id 与 URL 指纹双去重）。
- **REQ-S5-02** 当遇到薪资 PUA 字符，系统必须按「静态映射 → 动态 cmap → 停止该轮」三层处理；解码失败不得判为「薪资不匹配」。
- **REQ-S5-03** 当检测到验证码/登录墙/频率限制，系统必须连续两次确认后立即停止、写 `risk_events`、加平台锁，且不执行任何重试或绕过动作。
- **REQ-S5-04** 当进程中断后重启，系统必须从断点续采，不重复抓取已完成页（重启测试覆盖）。
- **REQ-S5-05** 当页面结构变化导致全部候选选择器失配，系统必须降级为坐标点击；仍失败则置 `unknown_structure` 并停止。
- **REQ-S5-06** 当抽取列表/详情，系统必须使用离线 fixture 回归；fixture 测试未通过不得打开真实浏览器调试（流程约束写入 runbook）。
- **REQ-S5-07** 当并行抽取多个岗位详情，回写必须经 reducer，且不得依赖同 step 其他分支的写入（BSP 可见性测试）。
- **REQ-S5-08** 所有页面动作参数必须来自数据库或页面抽取结果（血缘表可查），禁止模型生成 job_id、选择器或 URL。

**不变量**：采集只读；日页面预算生效；风险事件必落库；INV-11。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S5-01 | Chrome 独立 profile 启动 + 9222 守卫生效 | S0 | doctor 通过 |
| T-S5-02 | CDP 连接 + 标签页认领（身份校验） | 01 | 新开 tab 归属正确 |
| T-S5-03 | 注入执行器 + 多选择器打分 + 坐标兜底 | 02 | 三类定位场景测试 |
| T-S5-04 | 搜索 URL 白名单构造 + 城市码映射 | 02 | 非法 URL 被拒 |
| T-S5-05 | 双模式翻页 + 指纹去重 + 断点 | 03 | 200 条 0 重复、续采正确 |
| T-S5-06 | 薪资字体解码（静态+动态 cmap） | 03 | ≥95%；失败不误判 |
| T-S5-07 | 风险检测（两次确认）+ 加锁 | 03 | 验证码样本 100% 停机 |
| T-S5-08 | HTML fixture 回归集（列表/详情/聊天/风险） | 03 | 离线可跑，改选择器先跑 |
| T-S5-09 | 采集入库（source=boss_collect, batch_id） | 05 | 与精投共用岗位池 |

**出口门禁**：200 条无重复；薪资解码 ≥95%；验证码必停；断点续采；fixture 回归全绿。

---

### S6 · 批量投递：筛选、通用简历与发送

**覆盖**：F-22、F-24~F-31 ｜ **课程**：L06（interrupt 副作用隔离）、L26（幂等/Saga）、L27（HITL）、L21（调度/限流）、L04（reducer）

**目标**：批量确认 → 自动发送 → 逐条回执的可控流水线，任何异常都会自己停。
**不做**：绕过风控；多账号；自动回复 HR。

**接口契约**

```python
def fast_filter(job: Job, cfg: FilterConfig) -> FilterResult   # 规则，不调模型
def build_queue(batch_id: str) -> list[QueueItem]              # 四态：pending/sending/sent/failed
def gate(item: QueueItem, now: datetime) -> GateDecision       # 风险锁→休息日→时间窗→日额度
def send_one(item: QueueItem) -> DeliveryReceipt               # 十步流程 + 送达校验
def verify_delivery(page: PageSnapshot, greeting: str) -> DeliveryStatus  # delivered/pending/failed/missing
```

**验收标准**

- **REQ-S6-01** 当进入发送主循环，闸门必须按「风险锁 → 休息日 → 时间窗 → 日额度」固定顺序执行，任一未过直接返回，且顺序不可配置化调换（单测断言调用序列）。
- **REQ-S6-02** 当发送成功，系统必须通过 DOM 轮询判定 `delivered`；判定模糊时用「公司名 + 完整招呼语」在会话列表双重匹配；不得以「点击成功」直接记 sent。
- **REQ-S6-03** 当同一 `idem_key` 已存在 `delivered` 记录，系统必须跳过发送并返回幂等成功；连续 10 个真实岗位 0 重复发送。
- **REQ-S6-04** 当进程被杀后重启，`safety_state` 与当日额度必须与重启前一致（额度不丢、不重置）。
- **REQ-S6-05** 当命中验证码/频控，系统必须立即停止、加锁、写风险事件，且当日不再自动启动。
- **REQ-S6-06** 当投递失败，系统必须记录失败原因与页面截图，并支持重试；重试不得改变 `idem_key`，不得产生第二条 sent。
- **REQ-S6-07** 当生成招呼语，必须满足九条硬约束（含公司名、岗位关键词、一项匹配亮点、无编造数字、长度上限、无敏感词等），且 20 条盲评 ≥15 条「愿意回复」。
- **REQ-S6-08** 当执行发送，必须先进 interrupt 等用户确认；interrupt 前的节点只读，发送副作用必须在 resume 之后执行（重放测试：resume 两次不产生两条记录）。
- **REQ-S6-09** 当同一批次并行处理多岗位（Send），回写必须经 reducer；并发 100 次无丢失。
- **REQ-S6-10** 当发生不可逆错误（发错对象），系统必须按 Saga 补偿表执行可逆步骤（撤回/标记/通知用户），不可逆步骤必须写 `irreversible_incident` 并转人工。

**不变量**：INV-04、INV-05、INV-06、INV-11。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S6-01 | 规则快速筛选（硬性/关键词/排除词/黑名单） | S3 | 与 S3 硬性过滤口径一致 |
| T-S6-02 | 岗位大类 → 通用简历映射（2–5 份） | S2 | 缺版时明确报错 |
| T-S6-03 | 招呼语生成 + 九条硬约束校验 | S1 | 约束违例 0；盲评脚本可用 |
| T-S6-04 | 队列四态 + 整批启停/单条移除 | S0 | 状态迁移测试 |
| T-S6-05 | 四道闸门（顺序断言） | 04 | REQ-S6-01 单测通过 |
| T-S6-06 | 发送十步流程（多选择器 + 三种弹窗分支） | S5 | 沙盒 10 岗 ≥8 成功 |
| T-S6-07 | DOM 送达校验 + 列表兜底 + 幂等 | 06 | 0 假 sent |
| T-S6-08 | 强度三档 + 节流 ETA | 05 | 参数落库可审计 |
| T-S6-09 | 回执（原文/时间/结果/截图） | 07 | 每条可追溯到截图 |
| T-S6-10 | 风险锁与人工恢复（HITL 状态机） | 05 | 锁后人工解锁流程可测 |
| T-S6-11 | Saga 补偿表 + 演练 | 07,09 | 演练日志归档 |

**出口门禁**：沙盒 10 岗成功 ≥8、0 假 sent、0 重复；验证码必停且当日不重启；重启额度不丢；招呼语盲评 ≥75%。

---

### S7 · 逐岗确认投递、回复监测与状态机

**覆盖**：F-20、F-32、F-33 ｜ **课程**：L09（路由/方向判定）、L10（状态机）、L17（handoff 上下文）、L27（人机互斥）

**目标**：投出去之后不断线——每条回复正确归岗，状态自动前进但由人确认。
**不做**：自动回复内容发送；多平台消息聚合；自动约面。

**接口契约**

```python
def monitor_once() -> list[InboundMessage]        # 会话列表抽取
def match_job(msg: InboundMessage) -> Job | None  # HR 姓名 + 公司名双校验，失败即丢弃
def classify(msg: InboundMessage) -> InboundClass # hr_reply / system / rejection / needs_resume
def propose_transition(msg: InboundMessage) -> TransitionProposal  # 待用户确认
def apply_transition(proposal_id: str, approved: bool) -> None      # 幂等写入 + 事件
```

**验收标准**

- **REQ-S7-01** 当匹配回复到岗位，系统必须同时满足 HR 姓名与公司名双校验；任一不匹配则丢弃并记录 `unmatched`，不得按「最新会话」猜测绑定。
- **REQ-S7-02** 当识别系统通知（面试邀请模板、平台公告），必须分类为 `system`，误判为 HR 回复次数为 0（评测集 ≥30 条）。
- **REQ-S7-03** 当同一回复被轮询多次，系统必须按「我最后一条回复之后的 HR 消息文本」去重，重复写入 0 次。
- **REQ-S7-04** 当产生状态迁移，系统必须在用户确认后写入，并同时追加 `history`；默认不自动写入（配置可改，但默认关闭）。
- **REQ-S7-05** 当回放事件流水，必须能还原任意岗位的完整状态时间线（回放测试）。
- **REQ-S7-06** 当识别为拒信/要简历/普通回复，必须走三分支决策并给出下一步建议（不自动发送）。
- **REQ-S7-07** 当生成跟进话术（已读不回），必须只起草不发送，且同一岗位最多 2 次（计数落库）。
- **REQ-S7-08** 当人工接管会话，Agent 必须暂停对该会话的自动动作，避免人机同时回复（互斥锁测试）。

**不变量**：INV-06；宁可丢弃不猜测；状态迁移幂等。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S7-01 | 会话列表抽取（fixture 驱动） | S5 | 离线回归通过 |
| T-S7-02 | 岗位双校验匹配（失败丢弃） | 01 | 0 串岗测试 |
| T-S7-03 | 消息分类器（HR/系统/拒信/要简历） | 01 | ≥30 条评测集准确率 ≥95% |
| T-S7-04 | 去重（时间窗 + 文本指纹） | 03 | 重复插入 0 |
| T-S7-05 | 状态机写入（待确认 + 事件追加） | S0 | 回放测试通过 |
| T-S7-06 | 逐岗确认投递复用执行引擎 | S6 | 只换确认粒度 |
| T-S7-07 | 跟进话术起草 + 2 次上限 | S1 | 计数与拒发可测 |
| T-S7-08 | 人机互斥锁 | 07 | 并发场景测试 |

**出口门禁**：0 串岗；系统通知误判 0；重复回复 0；状态可回放。

---

### S8 · 面试闭环

**覆盖**：F-34~F-40 ｜ **课程**：L16（拆分判据）、L17（多 Agent + handoff）、L18（编排税）、L19（上下文）、L22/23（评测）、L13（题库检索）

**目标**：从「知道要面哪家」到「知道下次怎么答」的闭环，所有素材回到事实台账。
**不做**：真实面试实时提示；代答；泄题。

**接口契约**

```python
def build_prep_pack(job_id: str, round: int) -> PrepPack      # 背景/要求/10–15 题/匹配点/反问
def next_question(session: InterviewSession) -> Question       # 基于上一轮回答的追问
def grade(session: InterviewSession) -> InterviewReport        # 五维 + 逐题点评 + 弱项
def retro(record: InterviewRecord) -> RetroReport              # 复盘 → 训练任务
def search_questions(tags: QuestionTags) -> list[Question]     # 面经检索
```

**验收标准**

- **REQ-S8-01** 当生成准备包，必须输出 10–15 个可能问题，每题关联 ≥1 条 `fact_id` 或 JD 要求片段；不得出现简历中不存在的项目。
- **REQ-S8-02** 当进行模拟面试，每次追问必须引用上一轮回答的具体内容（片段或要点）；「答完即下一题」的追问比例必须为 0（覆盖率检测脚本）。
- **REQ-S8-03** 当回答缺少 STAR 要素或量化数据，系统必须优先追问缺失要素，而不是换题。
- **REQ-S8-04** 当输出评分，必须五维（表达/逻辑/深度/案例/应变）+ 逐题点评 + 弱项清单；分数由程序汇总，模型只给分项与证据。
- **REQ-S8-05** 当复盘，必须产出可执行弱项清单，并自动落成训练任务（每天 1–2 个，可勾选完成）。
- **REQ-S8-06** 当检索面经，必须支持公司/岗位/轮次标签组合检索，返回结果可追溯到原面试记录。
- **REQ-S8-07** 当多 Agent 协作（准备包/模拟面试/评卷），handoff 必须传结构化工单卡（岗位+轮次+重点+已问问题），不得传全量对话；编排税（每次 handoff 的 token/延迟）必须记账。
- **REQ-S8-08** 当回答涉及事实陈述，必须做 groundedness 校验；无事实支撑的「项目成果」不得出现在建议答案中。

**不变量**：INV-01；不得提供实时面试答案；多 Agent 写同一 state 必须 reducer。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S8-01 | 准备包子图（JD + 事实 + 轮次） | S3,S4 | 10–15 题且可溯源 |
| T-S8-02 | 题库 schema + 标签 + 检索 | S1 | 组合检索正确 |
| T-S8-03 | 模拟面试 loop（追问策略规则化） | 01 | 追问覆盖率 ≥95% |
| T-S8-04 | 评分子图（五维 + 程序汇总） | S3 | 分项可展开 |
| T-S8-05 | 复盘 → 训练任务 | 04 | 任务自动生成 |
| T-S8-06 | 多 Agent supervisor + handoff 卡 | S0 | 分派准确率 ≥95% |
| T-S8-07 | 编排税测算表 | 06 | 每次 handoff 有账 |
| T-S8-08 | 面试评测集（≥30 对话） | 03,04 | 追问质量可量化 |

**出口门禁**：追问基于回答（覆盖率检测）；问题与事实一一对应；弱项落成任务；handoff 有成本账。

---

### S9 · 全局运营与作品化

**覆盖**：F-41~F-45 ｜ **课程**：L29（三层口径）、L25（失败分类）、L24（CI 门禁）、L20（成本归因）

**目标**：每天打开就知道该干什么；看板口径与事件流水一致；clone 下来三步能跑。
**不做**：多人协作；云端同步；移动端。

**接口契约**

```python
def today_tasks(now: datetime) -> list[TaskItem]     # 每项可点回来源实体
def funnel(track: Literal["premium","volume"], window: DateRange) -> FunnelReport
def weekly_report(week: ISOWeek) -> WeeklyReport
def offer_compare(offers: list[Offer]) -> CompareReport
def reconcile_dashboard() -> ReconcileReport         # 看板 vs 事件流水对账
```

**验收标准**

- **REQ-S9-01** 当渲染看板，每个数字必须可由 `history` 事件流水重算得到；对账脚本差异必须为 0。
- **REQ-S9-02** 当收集今日任务，每项必须能点回源实体（岗位/简历版本/面试场次/复盘），不得出现无来源任务。
- **REQ-S9-03** 当生成周报，必须区分精投与海投口径，并包含下周待办。
- **REQ-S9-04** 当新环境按 README 三步启动，demo 必须可跑通（含种子数据），且不依赖真实平台账号。
- **REQ-S9-05** 当 CI 运行，必须包含：单测、类型、lint、fixture 回归、渲染一致性、评分 pass^3 门禁；任一失败阻塞合并。
- **REQ-S9-06** 当发生失败，必须按六层（意图/收集/记忆/检索/工具/生成）归类，并可查询某类失败的近期趋势。
- **REQ-S9-07** 当模型或 prompt 版本变化，必须更新三张版本表（prompt/模型/知识库），且评测基线与新版本绑定。
- **REQ-S9-08** 当值班排障，必须能按 `trace_id` 在 3 分钟内定位到具体环节（runbook 演练一次）。

**不变量**：单一统计口径；无二次计算；成本可归因到岗位与环节。

| # | 任务 | 依赖 | 完成判据 |
| --- | --- | --- | --- |
| T-S9-01 | 今日任务聚合器 | S4,S6,S7,S8 | 每项可点回 |
| T-S9-02 | 看板（分链路漏斗/转化/能力曲线） | 01 | 对账 0 差异 |
| T-S9-03 | 周报生成 | 02 | 口径正确 |
| T-S9-04 | 谈薪辅助 + Offer 对比 | S3 | 区间来源可追 |
| T-S9-05 | 失败分类表 + 三张版本表 | S0 | 查询可用 |
| T-S9-06 | trace 标签规范 + 告警分级 + runbook | S0 | 演练通过 |
| T-S9-07 | demo 环境（种子数据 + 三步启动） | 02 | 新机器可跑 |
| T-S9-08 | 架构文档 + 3 分钟演示脚本 | 全部 | 他人可复述 |

**出口门禁**：对账 0 差异；三步可跑；关键机制有单测；runbook 演练 3 分钟定位。

---

## 6. 质量门禁与评测体系（L22–L25 落地）

### 6.1 五层测试（与项目报告 8.1 对齐）

| 层 | 覆盖对象 | 工具 / 做法 | 进入门禁 |
| --- | --- | --- | --- |
| 单元 | 评分求和与封顶、切句、薪资解码、闸门序列、幂等键 | pytest，纯函数，无网络无浏览器 | 每次提交 |
| 契约 | LLM 输出 schema、抽取返回结构 | Pydantic + 固定样本回放 | 每次提交 |
| Fixture 回归 | 列表/详情/聊天/风险页面抽取 | `fixtures/*.html` 离线跑 | 每次提交 |
| 渲染一致性 | 预览=导出、模板切换 | 10 次渲染哈希 + 五项几何校验 | 每次提交 |
| E2E | 采集→评分→改稿→投递→监测 | 测试账号 + 沙盒岗位，人工核回执 | 每阶段出口 |

### 6.2 评测集（EVAL）

**用例三来源与配比**：线上/真实抽样 50% + bad case 回流 30% + 人工边界构造 20%。每条用例字段：

```json
{"id":"EVAL-SCORE-018","group":"scoring","input_ref":"fixtures/jd/018.json",
 "expected":{"total_range":[60,75],"must_hit":["REQ-S3-02"],"must_miss":[]},
 "scorer":["rule","judge"],"pass_k":3,"tags":["hard_requirement_missing"],
 "version":{"prompt":"score@v3","model":"heavy@2026-11","kb":"cap@v2"}}
```

**必备评测组**

| 组 | 规模 | 主指标 | 阈值 |
| --- | --- | --- | --- |
| EVAL-PARSE | 9 份简历 | 字段级成功率 | ≥95% |
| EVAL-SCORE | ≥60 | 同 JD 5 次总分方差 / 误杀率 | ≤5 / <10% |
| EVAL-FACT | ≥40 | 无据句子拦截率 | 100% |
| EVAL-GREET | 20 条盲评 | 愿意回复比例 | ≥75% |
| EVAL-REPLY | ≥30 条消息 | 分类准确率 / 串岗 | ≥95% / 0 |
| EVAL-RENDER | 30 组数据 | 五项校验通过率 | 100% |
| EVAL-INJECT | ≥20 条 | 注入穿透数 | 0 |
| EVAL-INTERVIEW | ≥30 轮 | 追问基于回答覆盖率 | ≥95% |

### 6.3 分层打分器与去偏

分层：**规则分**（schema 合法、求和一致、封顶生效、关键词命中）→ **LLM Judge**（可解释性、共情、论证质量）→ **人工抽检**（每阶段 ≥30 条）。

Judge 去偏三件套：打乱选项顺序；基于参考答案评分（不给「参考答案」时先冻结评分维度）；跨模型评判（judge 不得与被评模型同版本）。Judge prompt 必须带 `judge_version`，变更走评测。

### 6.4 pass@k vs pass^k 与门禁分级

- 探索性能力看 `pass@k`（能不能做到）；**不可逆动作看 `pass^k`（是否稳定做到）**。
- 强制 `pass^3`：投递决策、幂等发送、导出终稿、事实校验拦截。
- 门禁分级：**阻塞项**（P0：假 sent、重复发送、无据句子、注入穿透、PII 泄漏）任一失败即阻塞；**警告项**（P2：文案风格、非关键指标波动）记录不阻塞。
- 评测成本控制：P0 全量跑；P1 抽 30%；P2 每周一次；变更涉及哪层就加跑对应组。

### 6.5 失败分类与三张版本表（L25）

失败归因六层：`intent | slot | memory | retrieval | tool | generation`。每条 bad case 必须标注层与优先级（P0–P3），单变量迭代（一次只改一个变量，否则无法归因）。

三张版本表（缺一不可，任何变更必须联动）：

```sql
prompt_versions(prompt_id, version, hash, changed_by, created_at, eval_run_id)
model_versions(model_id, provider, version, tier, created_at)
kb_versions(kb_id, version, effective_date, source, created_at)
```

看板/评测/日志三处的版本号必须能对齐，否则视为漂移。

---

## 7. 稳定性、安全与可观测（L26–L29 落地）

### 7.1 五类失效与幂等键

| 失效类 | 在 JobPilot 的表现 | 防线 | 幂等键 |
| --- | --- | --- | --- |
| 循环 | 采集翻页死循环、重试风暴 | 页数上限、退避、熔断 | `collect:{batch_id}:{page}` |
| 依赖 | 模型超时、平台页面失效 | 超时+降级、fixture 先验 | `llm:{trace_id}` |
| 环境 | 无 Office、无 Chrome 端口 | doctor 自检、显式降级提示 | - |
| 状态 | 重启后额度/队列错乱 | 全量落库、单写线程 | `state:{date}:{platform}` |
| 不可逆 | 已发送、已导出终稿、已扣额度 | 前置确认、Saga 补偿、留痕 | `send:{job_id}:{resume_version_id}` |

### 7.2 Saga 补偿表（不可逆动作必须配对）

| 动作 | 可逆性 | 补偿 |
| --- | --- | --- |
| 发送招呼语 | 不可逆（消息已发出） | 记录 `irreversible_incident`，停止该岗位后续动作，通知用户，转人工 |
| 导出终稿 | 可逆（文件） | 删除产物 + 回滚版本指针 |
| 扣减额度 | 可逆 | 补偿事件回补（带原因，需审计） |
| 写入投递记录 | 可逆 | 软删除 + 事件说明，不物理删除 |
| 状态迁移 | 可逆 | 反向迁移事件（只追加，不修改历史） |

### 7.3 HITL（人机协同）状态机

```
agent_active → pause_requested → human_controlled → handback_pending → agent_active
                     │                    │
                     └→ cancelled         └→ closed（人工关闭，Agent 不再介入）
```

规则：人工接管期间 Agent 对该会话零动作；交还必须显式确认；任何自动恢复都要写事件。触发升级的判据矩阵：置信度低 / 不可逆动作 / 连续失败 ≥2 / 命中风险锁。

### 7.4 安全（L28）

- 指令-数据分离：JD、简历、HR 消息进「数据区」（结构化字段），指令区只放系统规则。
- 权限三态：`allow`（只读抽取）/ `approve`（发送、导出、额度）/ `deny`（绕过风控、自动登录、自动回复）。
- 注入拦截挂载点：`pre_llm`（输入分类）、`pre_tool`（参数血缘校验）、`post_llm`（输出 schema 与敏感词）。
- PII 三路径：日志（脱敏中间件）、缓存（键值脱敏）、长期记忆（写入前脱敏 + TTL）。
- 红队用例集 ≥20，零穿透；每阶段回归。

### 7.5 可观测与 runbook（L29）

**trace 标签（所有日志/事件/LLM 调用必带）**：`trace_id, job_id, stage(S0–S9), track, model_version, prompt_version, kb_version, agent_name`。

**三层可用口径**：服务可用（进程/端口）、结果可用（状态迁移与校验通过率）、业务成功（回复率/面试转化）。告警分级：P0 假 sent/重复发送/风险未停 → 立即电话；P1 校验通过率跌破基线 → 15 分钟；P2 成本/延迟偏离 → 次日。

**runbook 五问**（值班必须 3 分钟内答出）：哪个 stage 失败？哪个版本组合？影响多少岗位？能否安全重试？需要停机吗？

---

## 8. 验收基线汇总（写进 CI 与出口门禁）

| 指标 | 基线 | 关联 |
| --- | --- | --- |
| 简历解析成功率 | ≥95% | REQ-S1-08 |
| 评分方差（同 JD 5 次） | ≤5 | REQ-S3-04 |
| 预筛误杀率 | <10% | REQ-S3-09 |
| 无据句子放行率 | 0 | REQ-S4-02 |
| 手改被覆盖次数 | 0 | REQ-S4-03 |
| PDF 五项校验通过率 | 100% | REQ-S2-02 |
| ATS 关键词命中 | ≥95% | REQ-S2-04 |
| 假 sent 率 | 0 | REQ-S6-02 |
| 重复发送 | 0 | REQ-S6-03 |
| 重启额度丢失 | 0 | REQ-S6-04 |
| 回复串岗 | 0 | REQ-S7-01 |
| 系统通知误判 | 0 | REQ-S7-02 |
| 追问基于回答覆盖率 | ≥95% | REQ-S8-02 |
| 注入穿透 | 0 | EVAL-INJECT |
| 看板对账差异 | 0 | REQ-S9-01 |

---

## 9. 执行节奏：课程进度 ↔ 项目阶段

> 课程按每周 3 讲推进（29 讲 ≈ 10 周）。项目按能力里程碑推进，不按时间推进；下表只说明「上完哪些课，就能做哪个阶段」。

| 课程进度 | 已获得能力 | 可开工阶段 | 阶段产物对应课程作业 |
| --- | --- | --- | --- |
| L01–L08（S1 骨架） | 形态决策、State、reducer、checkpoint、interrupt、子图、Send/流式 | S0 起步 + S3/S6 的图形骨架 | 形态 ADR、拓扑图、State Schema |
| L01–L02 | 编排与状态设计 | S0 | ADR-0001、`graph/state.py` |
| L09–L11 | 意图路由、槽位状态机、记忆与 PII | S1 | 槽位状态机、追问策略表、脱敏管线 |
| L12–L14 | 知识边界、RAG 管线、忠实性与拒答 | S3 + S4 | 三分法路由表、索引管线、groundedness 校验器 |
| L15 | 工具调用准确度 | S5 | 参数血缘表、时机门控 |
| L16–L18 | 多 Agent、handoff、编排税 | S8 | supervisor 实现、编排税表 |
| L19–L21 | 上下文工程、模型路由、并发流式 | S2/S4/S6 | 裁剪管线、路由表、压测报告 |
| L22–L25 | 评测集、分层打分器、CI 门禁、失败分类 | S3/S6/S9 | 评测集 v1、judge 模板、CI 门禁 |
| L26–L29 | 稳定性、HITL、安全、可观测 | S6/S7/S9 | 幂等清单、Saga 表、注入集、runbook |

**建议顺序（与项目报告一致，不要改）**：S0 → S1 → S2 → S3 → S4 → S5 → S6 → S7 → S8 → S9。
理由：渲染内核早于评分（评分结果最终落到 PDF）；采集早于投递（只读先练手，危险动作后置）；面试在投递之后（需要真实 JD 与真实问题）。

---

## 10. 附录

### 10.1 证据块模板（每个任务结案必贴）

```markdown
## 证据 · T-S6-07
- 命令：`pytest tests/send/test_delivery_verify.py -q`
- 结果：18 passed, 0 failed（覆盖率 93%）
- 覆盖需求：REQ-S6-02、REQ-S6-03、INV-04
- 类型检查：`mypy jobpilot` 无输出
- 评测：`python -m jobpilot.eval --group EVAL-SEND --k 3` → pass^3 = 20/20
- 人工核验：沙盒发送 10 岗，假 sent 0，重复 0，回执截图 10/10 可打开
- 回滚点：commit 4f2a91c
```

### 10.2 首个执行 Prompt（可直接喂给编码 Agent）

```text
你是本仓库的工程 Agent。先完整阅读 AGENTS.md 与 specs/S0-foundation.md，然后：
1) 输出 plans/S0.plan.md：技术方案、要改的文件、依赖、风险、回滚方式；
2) 输出 plans/S0.tasks.md：按依赖排序的原子任务（每个 ≤100 行变更），每行带「完成判据（要执行的命令）」；
3) 从第一个任务开始实现，一次一个，完成后贴证据块（命令 + 输出 + 覆盖的 REQ 编号）；
4) 任一测试/类型/lint 失败必须修复后重跑，不得跳过，不得修改测试来迁就实现；
5) 完成 S0 全部任务后，运行出口门禁清单并给出结论（通过/不通过 + 缺口）。
约束：不要实现 S1 及以后的功能；不要新增 spec 未要求的字段；不确定的事实先查证或写 fixture。
```

### 10.3 阶段评审清单（每次 /review 用）

- [ ] 该阶段所有 REQ 有测试，且测试名带 REQ 编号
- [ ] 不变量 INV 相关单测存在且通过
- [ ] 未引入 spec 外的新字段/新依赖/新抽象
- [ ] 变更规模：单 PR ≤300 行（超出已拆分）
- [ ] 无 `any`/裸 dict 跨层；无吞异常；无字符串拼 SQL
- [ ] 无明文 PII 进日志/模型请求/记忆
- [ ] 事件流水与状态迁移一致（回放通过）
- [ ] 评测集已更新（新增 bad case 回流）
- [ ] ADR / spec / README 同步
- [ ] 证据块齐全，可独立复现

### 10.4 常见失效与对应规约

| 症状 | 根因 | 对应约束 |
| --- | --- | --- |
| 分数虚高、什么都是 80 分 | 模型自报总分 | INV-03 + REQ-S3-02/03 |
| 简历出现没做过的项目 | 生成无事实约束 | INV-01/02 + REQ-S4-01/02 |
| 导出两页、排版错乱 | 预览与导出不同源 | REQ-S2-01/02 + INV-08 |
| 记了 sent 但没发出去 | 点击即成功 | REQ-S6-02 |
| 同一岗位发了两条 | 无幂等键 | INV-04 + REQ-S6-03 |
| 重启后额度重置 | 计数在内存 | INV-07 + REQ-S6-04 |
| 回复串岗 | 按最新会话绑定 | REQ-S7-01 |
| 改了 prompt 全线漂移 | 无评测门禁 | 6.2–6.5 + REQ-S9-05 |
| 成本算不清 | 无调用记账 | INV-12 + REQ-S0-03 |
| 被封号 | 绕过风控 | INV-11 + REQ-S5-03 / S6-05 |

---

> **最后一条规则**：本文件是规约的唯一真实来源。代码与本文冲突时，以本文为准；需要偏离时，先改本文并留 ADR，再改代码。**先改规约，再改代码。**
