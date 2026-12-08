# BOSS 直聘「自动采集 → 生成招呼语 → 自动投递」复现手册

> 参考对象：`D:\APP\pyCharm\JupyterProject\goutoujunshi\BossHunter`（v2.4.0）
>
> 本文只聚焦 **BOSS 直聘** 的采集、评分、招呼语、投递、回复监测链路，目标是让我们能按图复现。
>
> **合规提醒**
> 1. 参考项目使用 PolyForm Noncommercial 1.0.0 许可证，**代码不可直接用于商业产品**，本文只提炼思路、DOM 事实与工程参数，落地时需自己重写。
> 2. 自动化操作招聘平台存在账号风控与封禁风险，本文所有"风控参数"都是下限参考，**不要为了效率调高频率**。
> 3. 参考项目的原则是"检测到验证码/风控即停止，不绕过"。建议我们保持一致。

---

## 目录

1. 结论先行：10 个关键设计
2. 边界与技术选型
3. 总体架构与目录
4. 浏览器执行底座（CDP）
5. 数据模型与状态机
6. 岗位采集（含全部 JS）
7. 硬预筛
8. AI 匹配评分
9. 招呼语生成
10. 自动投递（核心）
11. 回复监测
12. 发送简历
13. 风控参数总表
14. 配置模板
15. 复现路线
16. 踩坑清单
17. 参考文件索引

---

## 1. 结论先行：10 个关键设计

| # | 设计 | 为什么重要 |
|---|---|---|
| 1 | **Python 不直接碰浏览器**，中间加一层 Node CDP Proxy | 浏览器细节与业务逻辑解耦，换平台只换 JS |
| 2 | **操作本人已登录的 Chrome**（独立 user-data-dir） | 登录态、Cookie、指纹都是真的，无需处理扫码登录 |
| 3 | **搜索 URL 直接构造，不点筛选器** | 稳定、可批量、可断点 |
| 4 | **翻页分两种模式：滚动列表 or `page` 参数** | 滚动容器存在时必须滚动；否则 URL 加 `page=N`。只做一种会漏数据 |
| 5 | **薪资数字要解码字体**（PUA 映射） | 不做就会把薪资读成乱码，进而误杀岗位 |
| 6 | **AI 只输出结构化证据，程序算总分** | 防止模型自评分虚高，可解释、可复核 |
| 7 | **招呼语"生成 → 建议式质检 → 人工确认/编辑"** | 质检默认只给建议、不自动改写；发送前必须人工确认 |
| 8 | **"点了发送"≠"发送成功"**，必须做 DOM 级送达校验 | 否则会产生大量假 `sent` 脏数据 |
| 9 | **风险锁、日额度、冷却时间全部落库** | 进程重启后不会忘记"今天已发 30 条" |
| 10 | **所有状态可追溯**（history + score_trace + risk_event） | 出问题能定位，用户也敢用 |

---

## 2. 边界与技术选型

### 2.1 能力边界（参考项目的真实情况）

| 平台 | 采集 | AI 评分/招呼语 | 自动投递 | 回复监测 |
|---|---|---|---|---|
| BOSS 直聘 | ✅ | ✅ | ✅ | ✅ |
| 智联 | ✅ | ✅ | ❌ 人工投递后回填 | ❌ |
| 51job | ✅ | ✅ | ❌ | ❌ |
| 猎聘 | ✅ | ✅ | ❌ | ❌ |

结论：**投递与监测是 BOSS 专属能力**，其他平台只做到"准备好素材"。

### 2.2 技术选型

| 层 | 选型 | 说明 |
|---|---|---|
| 语言 | Python 3.10+ | 业务、AI、DB |
| 浏览器桥 | Node.js ≥ 22 + `ws` + CDP | 只做"导航/执行 JS/点击" |
| 浏览器 | 本机 Chrome，独立用户目录 | 不用 Playwright 自带 Chromium，指纹更真实 |
| 存储 | SQLite（WAL） | 单机、零部署 |
| Web | Bottle + React（或 FastAPI + React） | 本地工作台 |
| AI | Anthropic / OpenAI 兼容接口 | 评分、招呼语、简历、回复建议 |
| 配置 | YAML | 用户可读可改 |

**为什么不用 Playwright/Selenium？**
- Playwright 能复用 `storage_state`，但指纹、字体、插件仍与真实 Chrome 有差异；
- 参考项目选择"CDP 接管真实 Chrome"，代价是选择器更脆弱（页面就是给人看的），收益是风控特征更自然；
- 我们的折中方案：**CDP + 独立 profile**，同时保留 Playwright 作为开发期调试工具。

### 2.3 建议目录

```
bosshunter/
├─ config.yaml
├─ data/
│  ├─ bosshunter.db
│  ├─ resumes/                  # 定制简历产物 .md/.pdf/.png
│  └─ history.jsonl             # 可选：额外审计流水
├─ src/
│  ├─ main.py                   # CLI 入口
│  ├─ db.py                     # SQLite + 状态机
│  ├─ config.py                 # 配置加载/校验
│  ├─ browser/
│  │  ├─ __init__.py            # Python 侧 CDP 客户端
│  │  ├─ runtime/               # cdp-proxy.mjs + 启动器
│  │  └─ launcher.py            # 启动专用 Chrome
│  ├─ collection/
│  │  ├─ orchestrator.py        # 串行队列、冷却、断点
│  │  └─ platforms/boss.py      # ★ 采集实现
│  ├─ ai/
│  │  ├─ prefilter.py           # 硬预筛
│  │  ├─ scorer.py              # 评分
│  │  ├─ greeter.py             # 招呼语
│  │  ├─ resume.py              # 定制简历
│  │  └─ reply.py               # 回复建议
│  ├─ executor/
│  │  ├─ sender.py              # ★ 投递
│  │  └─ monitor.py             # ★ 回复监测
│  ├─ throttle.py               # 节流/窗口/额度
│  ├─ platform_safety.py        # 风险锁
│  └─ web/                      # 工作台 API + 静态资源
└─ tests/
   └─ fixtures/                 # 保存页面 HTML，做选择器回归测试
```

> 强烈建议：**把 BOSS 页面 HTML 存成 fixture**，改选择器时跑离线测试，而不是每次真开浏览器。

---

## 3. 总体架构与目录

```
CLI / Web / Agent API
        │
        ▼
任务编排（collect / score / greet / deliver / monitor）
        │
   ┌────┼──────────┬──────────────┐
   ▼    ▼          ▼              ▼
  AI 层 采集层    执行层         数据层
        │          │
        └────┬─────┘
             ▼
     Browser Runtime
  Python → HTTP → Node(cdp-proxy) → Chrome CDP
```

一次完整"投递"的数据流：

```
采集 → jobs(status=pending)
  → 预筛淘汰(filtered)
  → AI 评分 → ready（≥阈值）
  → 生成招呼语 → status=ready, greeting_selection=generated
  → 人工确认/编辑 → greeting_selection=original/optimized/edited
  → 发送（status ∈ ready/approved 且已确认招呼语）→ sent
  → 监测到 HR 回复 → replied
  → HR 要简历 → needs_resume → resume_sent
  → 无回复 → follow_up_sent
```

---

## 4. 浏览器执行底座（CDP）

### 4.1 Chrome 启动参数

参考项目使用固定端口池 `[9222, 9229, 9333]`，启动专用 Chrome：

```powershell
& "$env:ProgramFiles\Google\Chrome\Application\chrome.exe" `
  --remote-debugging-port=9222 `
  --user-data-dir="$env:LOCALAPPDATA\BossHunterChrome" `
  --no-first-run --no-default-browser-check
```

> 参考实现**没有**加 `--disable-blink-features=AutomationControlled`，也没有任何反检测启动参数，复现时不要凭空添加。

要点：

1. **Chrome 136+ 必须指定独立 `--user-data-dir`**，否则 `--remote-debugging-port` 不生效。这是最常见的坑。
2. **不要复用日常 Chrome 的默认 profile**：日常 Chrome 运行时会锁住该目录，且我们不想污染用户环境。
3. 首次启动后让用户手动登录 BOSS，登录态会持久化在这个独立 profile 里。
4. 端口池 + **端口守卫**：启动前探测端口上是不是我们的 Chrome（读 `/json/version` 的 `Browser` 与进程信息），避免连到用户其他调试实例。

> 注意：**CLI 运行时不托管 Chrome 进程**，`auto_start_proxy: true` 只负责拉起 Node Proxy；但项目自带的一键启动器（Windows `start-bosshunter.ps1` / macOS `start-bosshunter.command`）会先用上面参数打开专用 Chrome（`%LOCALAPPDATA%\BossHunterChrome` / `~/.bosshunter-chrome`），并支持 `-SkipChrome` 复用已开实例。单独跑 CLI 时 Chrome 需自行启动，`browser/diagnostics.py` 会打印操作指引。

### 4.2 Proxy 需要暴露的能力

Node 侧建议做成一个本地 HTTP 服务（参考实现：`127.0.0.1:3456`），Python 侧只调这些原子操作：

| 能力 | 说明 |
|---|---|
| `new_tab(url, background=true)` | 后台开标签，不抢焦点 |
| `close_tab(target_id)` | 关闭 |
| `navigate(target_id, url)` | 导航 |
| `evaluate` + `readyState` 轮询 | 仓库**没有**独立的 `wait_for_load` 端点（下文伪代码里的 `wait_for_load()` 只是封装函数）；等待加载靠轮询 `/eval` 读 `document.readyState` |
| `evaluate(target_id, js, timeout)` | 执行 JS，返回 JSON 字符串 |
| `click_at(target_id, "x,y")` | 真实鼠标点击（坐标） |
| `press_key(target_id, "SelectAll"/"Backspace"/"Enter")` | 按键 |
| `type_text(target_id, text, human=true)` | 模拟真实键入（逐字符 + 随机延迟） |
| `scroll(target_id, x, y)` | 滚动 |
| `screenshot(target_id)` | 调试/留证 |
| `print_pdf(target_id)` | 简历导出 PDF |
| `get_page_targets()` | 列出所有标签（用于"认领"新开的聊天页） |

设计原则：

- **业务层只发送 JS 和坐标**，不依赖 Selenium 的 element handle；
- 每次操作带超时，失败抛出结构化错误而不是卡死；
- 后台标签的滚动/点击可能失效，必要时用 `Page.bringToFront` 后再操作，操作完不抢焦点即可。

### 4.3 标签页管理（很关键）

发送流程会"从岗位页跳到聊天页"，BOSS 可能：
- 在同一个 tab 内跳转；
- 新开一个聊天 tab（原岗位页仍在）。

所以需要：

1. 记录发送前的 target 列表；
2. 发送后轮询所有 target，找到 URL 含 `/web/geek/chat` 且**匹配当前岗位**的页面；
3. 认领该 target，关闭旧的岗位页，继续后续操作。

匹配函数（参考实现思路）：

```js
// id 命中：URL 或当前会话 DOM 里出现 job_id
// 身份命中：当前会话文本同时包含公司名 + 职位名
const idMatch = expectedId && (location.href.includes(expectedId) || activeHtml.includes(expectedId));
const identityMatch = expectedCompany && activeText.includes(expectedCompany)
  && (!expectedTitle || activeText.includes(expectedTitle));
return matches = idMatch || identityMatch;
```

> 只按"最新打开的 tab"认领会串号，必须做身份校验。

---

## 5. 数据模型与状态机

### 5.1 表设计（等价简化，真实结构以 db.py 为准）

> 真实 `jobs` 表还包含迁移新增列：`source_platform`、`source_job_id`、`source_keyword`、`source_city_code`、`deleted_at`、`deleted_reason`、`greeting_original`、`greeting_optimized`、`greeting_style_issues`、`greeting_selection`、`greeting_reviewed_at`、`outsourcing_*`、`city` 等。`score` 实际是 `INTEGER`，没有单独的 `score_json` 列（证据在 `score_traces`）。另外 jobs 表**没有** `salary_min` / `salary_max` 列（薪资只存原始文本，解析值是运行时派生），也**没有** `is_outsourcing` 列（外包字段是 `outsourcing_level` 等）。

```sql
CREATE TABLE jobs (
    id TEXT PRIMARY KEY,                 -- BOSS job_id（从 /job_detail/<id>.html 提取）
    title TEXT NOT NULL, company TEXT NOT NULL,
    salary TEXT, city TEXT,              -- 薪资只存原始文本；解析值是运行时派生，不落库
    experience TEXT, education TEXT,
    jd TEXT, url TEXT,
    hr_name TEXT, hr_title TEXT, hr_active TEXT,
    recruitment_type TEXT DEFAULT 'unknown',
    company_size TEXT, company_industry TEXT,
    status TEXT DEFAULT 'pending',
    score INTEGER DEFAULT 0, score_reason TEXT,
    greeting TEXT,                       -- 当前生效的招呼语
    greeting_original TEXT,              -- 生成的原稿
    greeting_optimized TEXT,             -- 可选：优化稿（可能为空）
    greeting_style_issues TEXT,          -- JSON 数组：质检建议
    greeting_selection TEXT DEFAULT 'legacy',  -- legacy / generated / pending / original / optimized / edited
    greeting_reviewed_at TEXT,           -- 非空 = 已人工确认，禁止再覆盖
    outsourcing_level TEXT,              -- none / suspected / confirmed
    outsourcing_confirmed INTEGER, outsourcing_matches TEXT,
    outsourcing_layers TEXT, outsourcing_updated_at TEXT, outsourcing_rules_version TEXT,
    source_platform TEXT DEFAULT 'boss',
    source_job_id TEXT, source_keyword TEXT, source_city_code TEXT,
    created_at TEXT, updated_at TEXT,
    deleted_at TEXT, deleted_reason TEXT  -- 软删除
);

CREATE TABLE history (                   -- 全事件流水，审计与统计
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    job_id TEXT, action TEXT, detail TEXT, created_at TEXT
);
-- 源码实际写入的 action：agent_evaluated / greeting_selected / sent / error /
--         rejected / replied / follow_up_sent 等。
-- 注意：already_present 只是 sender 的返回标记，send_failed 只是 web 报告里的键，
--       都不是 history.action；评分证据落在 score_traces，不写 history。

CREATE TABLE risk_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_type TEXT NOT NULL,            -- 注意：是 event_type，不是 kind
    detail TEXT, created_at TEXT
);

CREATE TABLE platform_safety_state (     -- 单行：id 固定为 1
    id INTEGER PRIMARY KEY CHECK (id = 1),
    reason TEXT NOT NULL, locked_until TEXT NOT NULL,
    updated_at TEXT
);

CREATE TABLE platform_access_events (    -- 日页面预算
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    platform TEXT, stage TEXT, action TEXT, created_at TEXT
);

CREATE TABLE scoring_runs (               -- 实际列（db.py）
    id TEXT PRIMARY KEY, task_id TEXT, status TEXT,
    options_json TEXT, remaining_job_ids_json TEXT, progress_json TEXT,
    pause_reason TEXT, error TEXT,
    created_at TEXT, updated_at TEXT, finished_at TEXT
);

CREATE TABLE score_traces (              -- 每次评分的证据链：job_id 为主键，重评即覆盖
    job_id TEXT PRIMARY KEY, schema_version INTEGER,
    trace_json TEXT, created_at TEXT, updated_at TEXT
);

CREATE TABLE collect_progress (          -- 51job 专用：按 城市×关键词 的词级完成标记
    source TEXT, city TEXT, keyword TEXT, finished_at TEXT
);
-- 注意：BOSS 的断点不在 collect_progress，存在 collection_runs.boss_checkpoint_json
```

关键点：

- **状态、额度、锁、断点全部落库**，不要只放内存；
- `history` 只追加不修改，方便排障与统计漏斗；
- `score_traces` 保存原始模型输出，方便复盘"为什么这个岗位没过"。

### 5.2 状态机

```
pending ──评分过线──▶ ready ──人工确认──▶ approved ──发送成功──▶ sent
   │                    │                                        │
   └──评分淘汰──▶ filtered └──招呼语未选/未生成（停在 ready）        ├──HR回复──▶ replied
                                                                  ├──要简历──▶ needs_resume ──▶ resume_sent
                                                                  ├──HR拒绝──▶ rejected
                                                                  ├──发送失败──▶ error（可重试）
                                                                  └──跟进已发──▶ follow_up_sent
```

硬规则（根据 `db.get_jobs_ready_to_send`）：

- 可发送 = `status IN ('ready','approved')` **且** `greeting` 非空 **且** `greeting_selection != 'pending'`；
- 也就是说 **`ready` 本身就能发**，不强制先经过 `approved`；
- 但走 Agent 评分（`history.action='agent_evaluated'`）且之后没有 `approved` 记录的岗位会被排除；
- 工作台里如果用户还没选定招呼语，会把 id 放进 `_workbench_pending_review_ids`，本轮直接过滤；
- 已 `sent/replied/resume_sent/needs_resume/follow_up_sent` 的岗位禁止再改招呼语。

---

## 6. 岗位采集（`collection/platforms/boss.py`）

### 6.1 搜索 URL 构造

```python
SEARCH_URL = "https://www.zhipin.com/web/geek/job"

params = {
    "query": keyword,
    "city": city_code,          # 不是城市名
    "jobType": "...",           # 白名单归一化后的编码
    "experience": "...",
    "degree": "...",
    "scale": "...",
    "salary": "...",
    "industry": "...",
    "sortType": "2",            # 2 = 最新
}
url = f"{SEARCH_URL}?{urlencode(params)}"
```

要点：

1. **城市名 → city_code** 用一份内置 JSON 映射（参考项目 `boss_cities.json`，约 41KB）。BOSS 的 city code 不是行政区划码，必须维护映射表。
2. 筛选参数必须**白名单归一化**：只接受枚举值，再映射成 BOSS 的编码，防止把用户输入直接拼进 URL。
3. 薪资筛选建议只做粗筛（如 `10-20K` 段），精确判断放在本地预筛，因为 BOSS 的薪资字段本身有字体加密。

### 6.2 列表页抽取 JS（可直接复用）

```js
(() => {
    const wraps = document.querySelectorAll('.job-card-wrap');
    const jobs = [];
    wraps.forEach((wrap) => {
        const box = wrap.querySelector('.job-card-box') || wrap;
        const nameEl = box.querySelector('.job-name');
        const salaryEl = box.querySelector('.job-salary');
        const tags = box.querySelectorAll('.tag-list li');
        const companyEl = box.querySelector('.boss-name') || box.querySelector('.company-name');
        const locationEl = box.querySelector('.company-location');
        const href = nameEl ? nameEl.getAttribute('href') : '';
        if (!nameEl || !href) return;
        jobs.push({
            title: nameEl.textContent.trim(),
            salary: salaryEl ? salaryEl.textContent.trim() : '',
            experience: tags[0] ? tags[0].textContent.trim() : '',
            education: tags[1] ? tags[1].textContent.trim() : '',
            company: companyEl ? companyEl.textContent.trim() : '',
            location: locationEl ? locationEl.textContent.trim() : '',
            url: href
        });
    });
    return JSON.stringify(jobs);
})()
```

> 为什么用 JS 批量抓：一次 `Runtime.evaluate` 就能拿到整页 30 条，比逐个元素定位快一个数量级，也更抗 DOM 结构小改动。

### 6.3 翻页：两种模式，别只做一种（重点）

参考实现先检测列表类型：

```js
// 存在这个容器 → 滚动加载模式；否则走 URL 的 page 参数
Boolean(document.querySelector('.page-jobs .job-list-container .rec-job-list'))
```

**模式 A：滚动加载（存在上述容器）**

- BOSS 的 `/web/geek/jobs` 在滚动模式下忽略 URL 的 `page=N`；
- 做法：`scrollTo(top) → scrollTo(bottom) → window.dispatchEvent(new Event('scroll'))`，等新岗位出现；
- 代码注释也写明：隐藏 tab 里原生滚动事件可能被 Chrome 延迟，所以**必须手动派发 scroll 事件**驱动站点自己的加载逻辑；
- 续采/跳页时，用"从第一屏开始反复 advance，直到目标页"的方式重建，而不是直接跳 URL。

**模式 B：URL 分页（不存在滚动容器）**

- 直接 `search_url += f"&page={page}"` 再 `navigate`；
- 第 1 页不带 `page`，从第 2 页开始带。

**两种模式都必须做的防重**：

```
记录每页的 job_id 集合指纹 frozenset
若某页指纹与之前任意一页完全相同
  → 判定 repeated_search_page，立即停止该 城市×关键词
  → 不把重复页面计入"已扫描"
```

另外两个边界：

- 抽到空列表**不等于**搜索已穷尽，代码会把 `combo_complete` 置 False 再 break；
- 单页内岗位缺少有效 URL 会记 `on_parse_failed`，不会静默跳过。

> 小结：不是"BOSS 永远忽略 page"，而是"滚动容器存在时必须滚动，否则仍可用 page"。复现时两种都要实现。

### 6.4 详情页抽取 JS（可直接复用）

```js
(() => {
    const info = {};
    info.title = document.querySelector('.info-primary .name h1')?.textContent?.trim()
        || document.querySelector('.name h1')?.textContent?.trim()
        || document.title.split('-')[0]?.trim();
    info.salary = document.querySelector('.info-primary .salary')?.textContent?.trim()
        || document.querySelector('.salary')?.textContent?.trim() || '';

    const tagItems = document.querySelectorAll('.info-primary .tag-list span');
    const tagTexts = Array.from(tagItems).map(t => t.textContent.trim());
    info.experience = tagTexts[0] || '';
    info.education = tagTexts[1] || '';

    const pageText = [info.title, info.experience,
        document.querySelector('.job-sec-text')?.textContent || ''].join(' ');
    info.recruitment_type = /校招|校园招聘|应届|毕业生|管培生/.test(pageText)
        ? 'campus'
        : (/社招|社会招聘/.test(pageText) ? 'experienced' : 'unknown');

    info.jd = document.querySelector('.job-sec-text')?.textContent?.trim() || '';

    // 公司名：侧栏公司信息里的第一个非链接文本
    const companyLinks = document.querySelectorAll('.sider-company .company-info a');
    info.company = '';
    for (const link of companyLinks) {
        const text = link.textContent.trim();
        if (text && !text.includes('http')) { info.company = text; break; }
    }
    if (!info.company) {
        const titleMatch = document.title.match(/_(.+?)招聘/);
        info.company = titleMatch ? titleMatch[1] : '';
    }

    const companyTags = document.querySelectorAll(
        '.sider-company .res-industry-item, .company-info-item');
    info.company_size = ''; info.company_industry = '';
    companyTags.forEach(tag => {
        const text = tag.textContent.trim();
        if (text.includes('人')) info.company_size = text;
        else if (!info.company_industry) info.company_industry = text;
    });

    // HR：.job-boss-info 同时有姓名和活跃状态；.boss-info-attr 是 "公司 · 职位"
    const bossCard = document.querySelector('.job-boss-info');
    const bossAttr = document.querySelector('.boss-info-attr');
    const cardLines = (bossCard?.innerText || '')
        .split('\n').map(l => l.trim()).filter(Boolean);
    const attrText = (bossAttr?.innerText || '').replace(/\s+/g, ' ').trim();

    const nameNode = bossCard?.querySelector('.name') || bossAttr?.querySelector('.name');
    const nameText = nameNode
        ? (nameNode.firstChild?.nodeType === 3 ? nameNode.firstChild.textContent : nameNode.textContent)
        : '';
    info.hr_name = (nameText || (cardLines[0] || '').split(/\s+/)[0] || '').trim()
        .replace(new RegExp('在线|刚刚活跃|今日活跃|本周活跃|本月活跃|半年前活跃|[0-9一二两三四五六七八九十]+(?:日|天|周|个?月)内活跃', 'g'), '')
        .trim();

    info.hr_title = bossCard?.querySelector('.title')?.textContent?.trim()
        || bossAttr?.querySelector('.title')?.textContent?.trim()
        || (attrText.includes('·') ? attrText.split('·').pop().trim() : '');

    info.hr_active = document.querySelector('.boss-active-time')?.textContent?.trim()
        || document.querySelector('.boss-online-tag')?.textContent?.trim() || '';
    if (!info.hr_active) {
        const bossText = `${bossCard?.innerText || ''} ${attrText}`;
        const activeMatch = bossText.match(
            new RegExp('在线|刚刚活跃|今日活跃|本周活跃|本月活跃|半年前活跃|[0-9一二两三四五六七八九十]+(?:日|天|周|个?月)内活跃'));
        info.hr_active = activeMatch ? activeMatch[0] : '';
    }

    info.url = window.location.pathname;
    return JSON.stringify(info);
})()
```

**HR 活跃度是宝**：`在线 / 刚刚活跃 / 今日活跃 / 3日内活跃 / 本月活跃` 可以直接用于排序或"优先投递"，回复率差别很大。

### 6.5 薪资字体反爬（必须处理）

BOSS 会把薪资数字映射到 Unicode 私用区（U+E031~U+E03A 显示成 0-9）。直接 `textContent` 拿到的是乱码。

处理策略（三层，顺序不能反）：

1. **静态映射**：`U+E031..U+E03A → 0..9`；
2. **动态重建**：BOSS 每次加载字体会**重排** PUA 映射，静态表会过期。需要解析页面实际加载的 `@font-face` 字体文件（带 `Referer: https://www.zhipin.com/` 下载），读字体 cmap 生成"字符码→数字"映射并安装；
3. **仍无法解析时的兜底（配置 `collection.boss_salary_decode_failure`）**：
   - `stop`（**默认**）：整轮停止，原因 `salary_decode_failed`，明确"未将岗位判为薪资不匹配"；
   - `skip_job`：保留该岗位但**把薪资置空**，交给 `profile.filter_unparsed_salary` 决定去留。

细节：

- 解码后再检查是否残留私用区字符（`[\ue000-\uf8ff]`），有残留说明字体没对上；
- 列表阶段能解码就先解码；详情阶段再兜底一次；
- 绝对不要做的事：**把解析失败当成"薪资不匹配"去过滤岗位**。

### 6.6 风险检测 JS（每次开页都跑）

```js
(() => {
    const text = (document.body?.innerText || '').slice(0, 10000);
    const url = String(location.href || '');
    const title = String(document.title || '');
    const hasExpectedContent = Boolean(document.querySelector(
        '.job-card-wrap, .job-sec-text, .job-detail, .job-primary'));

    const captcha = document.querySelector(
        '.geetest_panel, .captcha, [class*="captcha"], [id*="captcha"], iframe[src*="captcha"], iframe[src*="verify"]');
    if (captcha) return JSON.stringify({risk: 'captcha', evidence: 'captcha_element'});
    if (/captcha|security-check|\/verify/i.test(url))
        return JSON.stringify({risk: 'captcha', evidence: 'captcha_url'});
    if (/\/web\/user\/(?:login|\?ka=header-login)/i.test(url))
        return JSON.stringify({risk: 'login_required', evidence: 'login_url'});

    const pageUrl = new URL(url);
    const blockedPath = /(?:^|\/)(?:403|forbidden|access-denied)(?:\/|$)/i.test(pageUrl.pathname);
    const blockedStatus = Array.from(pageUrl.searchParams).some(([key, value]) =>
        /^(?:code|status|error|error_code|status_code)$/i.test(key)
        && /^(?:403|forbidden|access-denied)$/i.test(value));
    if (blockedPath || blockedStatus)
        return JSON.stringify({risk: 'blocked', evidence: 'blocked_url'});

    if (/^(?:403(?:\s+forbidden)?|forbidden|access denied|访问被拒绝|账号异常|账号受限)/i.test(title.trim()))
        return JSON.stringify({risk: 'blocked', evidence: 'blocked_title'});

    if (!hasExpectedContent && /验证码|安全验证|完成验证/.test(text))
        return JSON.stringify({risk: 'captcha', evidence: 'captcha_page'});
    if (!hasExpectedContent && /(?:^|\n)\s*403(?:\s+forbidden)?\s*(?:\n|$)|访问被拒绝|账号异常|账号受限/i.test(text))
        return JSON.stringify({risk: 'blocked', evidence: 'blocked_page'});
    if (!hasExpectedContent && /操作频繁|访问频繁|请求频繁|稍后再试|频率限制/.test(text))
        return JSON.stringify({risk: 'rate_limit', evidence: 'rate_limit_page'});

    return JSON.stringify({risk: null});
})()
```

工程约束：

- **连续两次检测到同一风险才算命中**，两次之间等待 `1.0s × collection_delay_multiplier`，避免首屏未加载完误报；
- 命中即：停止当前采集 → 写 `risk_events` → 设置平台锁（随机 5–10 分钟，`risk_pause_min_minutes` / `risk_pause_max_minutes`）→ 不绕过；
- 筛选参数里可能合法出现"403"字样，所以只匹配**明确的错误路径/状态参数**，不匹配整段 URL。

### 6.7 预算、断点、去重

| 项 | 参考值 | 说明 |
|---|---|---|
| 单关键词单城市最大页数 | `search.max_pages` | 5 | 10–20 |
| 单日搜索页上限 | `daily_search_page_limit` | 60（BOSS） | 40 |
| 单日详情页上限 | `daily_detail_page_limit` | 900（BOSS） | 300 |
| 单日平台总页面上限 | `daily_platform_page_limit` | 1100（BOSS） | 500 |
| 连续页面失败停止阈值 | `collection.max_consecutive_page_failures` | 3 | 只结束本轮，**不写账号风险锁** |
| 采集后冷却 | 5–15 分钟 | 投递前先"冷却"，避免刚爬完就投 |
| 采集间隔 | 2–5s × 1.5 = 3–7.5s | 可配置倍率 |

断点续采：以 `(城市, 关键词)` 为 key 记录页号，下次从下一页继续。**BOSS 的断点存在 `collection_runs.boss_checkpoint_json`**；`collect_progress` 表只用于 51job 的词级完成标记，两套不是同一张表。

去重：

- 主键 = 从 URL 提取的 job_id：`/job_detail/([^.]+)`，提取不到则用 URL 的 md5 前 16 位；
- 跨关键词/跨城市重复时保留首次来源，更新薪资等易变字段。

### 6.8 采集主流程伪代码

```python
def collect_boss(config):
    ensure_chrome_and_proxy(config)          # 只启动 Node proxy；Chrome 需已开调试端口
    if platform_locked("boss"):
        return

    worker = None                            # 列表页复用同一个标签
    detail_worker = None                     # 滚动模式下详情页也复用同一个标签

    for (city, keyword) in search_combinations(config):
        if daily_page_budget_exhausted("boss"):
            break
        start_page = completed_page(city, keyword) + 1
        scroll_list = False
        loaded_ids, fingerprints = set(), set()

        for page in range(start_page, config.max_search_pages + 1):
            search_url = build_search_url(keyword, city, config.filters)
            if page > 1:
                search_url += f"&page={page}"

            if scroll_list:
                jobs = advance_list(loaded_ids)      # 滚动 + 派发 scroll 事件
            else:
                reserve("search_page")
                worker = open_or_navigate(worker, search_url, background=True)
                wait_for_load(worker)
                confirm_risk(worker)                 # 两次检测，间隔 1s×倍率
                refresh_font_digits(worker)
                scroll_list = evaluate(worker, JS_IS_SCROLL_LIST) is True
                jobs = read_list(worker)
                if scroll_list:
                    loaded_ids = set(job_ids(jobs))

            fingerprint = frozenset(job_ids(jobs))
            if fingerprint in fingerprints:           # 翻页没生效
                stop_with("repeated_search_page")
            fingerprints.add(fingerprint)

            for job in jobs:
                if not quick_score_pass(job):         # 列表阶段就淘汰明显不合适的
                    continue
                if exists_in_db(job_id(job)):
                    continue
                reserve("detail_page")

                if scroll_list:
                    detail_worker = navigate(detail_worker, detail_url)  # 复用详情标签
                else:
                    detail_worker = navigate(worker, detail_url)
                sleep(2 * config.collection_delay_multiplier)
                wait_for_load(detail_worker)
                confirm_risk(detail_worker)

                detail = json.loads(evaluate(detail_worker, JS_EXTRACT_DETAIL))
                detail = merge(detail, job)
                if has_private_glyph(detail.salary):
                    detail.salary = decode_salary(detail.salary)
                if not (detail.title and detail.company and detail.url and detail.jd):
                    continue
                save_job(detail, keyword=keyword, city=city)
                sleep(random.uniform(2, 5) * config.collection_delay_multiplier)

            mark_page_done(city, keyword, page)
```

---

## 7. 硬预筛（`ai/prefilter.py`）

> 参考实现在**列表页阶段**就先跑一次 `quick_score`（只用列表字段：标题/公司/城市/薪资/经验/学历），通过后才打开详情页；详情页拿到 JD 后再跑完整预筛。这样能显著减少详情页访问量。

目的：**在花 AI token 之前砍掉明显不合适的**。

| 规则 | 行为 | 备注 |
|---|---|---|
| 薪资上限 < 期望下限 | 淘汰 | 用解码后的数值 |
| 薪资下限 > 期望上限 × 1.5 | 淘汰 | 防止"高攀"过度 |
| 薪资无法解析 | 默认淘汰（可关） | 建议改为"保留并标记待确认" |
| 实习/管培（标题关键词） | `allow_internship=false` 时淘汰 | 校招要单独处理 |
| `deal_breakers` | **只查标题** | 避免 JD 里"不加班"误伤 |
| `jd_deal_breakers` | 查 JD | 如"外包派遣""电话销售" |
| 公司黑名单 | 淘汰 | 公司名先归一化（去"有限公司/科技"等后缀） |
| 匿名公司（"某公司"） | 淘汰 | 无法判断，也基本无法投 |
| 外包信号 | **打标签，不直接淘汰** | 规则见 `outsourcing.py`：关键词、公司库、JD 结构、HR 回复文本 |

建议的预筛输出：

```json
{"passed": false, "reasons": ["salary_below_expectation"], "labels": ["outsourcing"]}
```

---

## 8. AI 匹配评分（`ai/scorer.py`）

### 8.1 输出结构（强制 JSON）

```json
{
  "role_summary": "一句话概括岗位核心工作",
  "hard_requirements":     {"evidence": "JD原文 → 简历对应事实", "score": 0},
  "core_duties":           {"evidence": "简历原文短句", "score": 0},
  "transferable_evidence": {"evidence": "可迁移经历原文", "score": 0},
  "tools_industry":        {"evidence": "工具/行业证据", "score": 0},
  "practical_fit":         {"evidence": "城市/薪资核对", "score": 0},
  "caps": ["technical_required"],
  "hard_gaps": ["JD必备原文 → 未体现"],
  "reason": "最关键的匹配判断",
  "missing": "最关键缺失"
}
```

**总分由程序求和**，不让模型自报总分。

### 8.2 维度与分值

| 维度 | 上限 |
|---|---|
| 核心职责匹配 | 40 |
| 可迁移证据 | 25 |
| 硬性要求 | 15 |
| 工具与行业 | 10 |
| 实际条件（城市/薪资） | 10 |

### 8.3 封顶规则（防止虚高）

| cap | 触发 | 最高分 |
|---|---|---|
| `technical_required` | JD 核心是硬技术（SQL/Linux/编程/私有化部署），简历无证据 | 55 |
| `sales_acquisition_core` | 核心是销售获客/业绩指标，简历无证据 | 65 |
| `weak_core_transfer` | 只有少量辅助职责可迁移 | 70 |

反向约束（写进 prompt）：

- 行业优先，工具可以入职后学；
- 普通协作事项不得触发封顶；
- 同一缺口不在多个维度重复扣分；
- 没写 ≠ 没做过，只能说"未体现"；
- "A 或 B"满足任一即可；"A，C 优先"不能把 A 当优先；
- 先写 evidence，再给 score。

### 8.4 工程参数

```yaml
scoring:
  threshold: 70                 # 60~70 之间，建议先 65
  max_candidates: 20            # 单轮最多评多少
  scoring_concurrency: 1        # AI 并发（默认 1，可 1–3），DB 串行写
  second_review: true           # 临界分二次复核
  second_review_band: [68, 79]  # 进入复核的分数带
  max_attempts: 3
```

二次复核：用**独立 prompt** 重评，两次结果**按维度合并**（取更保守的证据），不是简单平均。

评分失败不阻塞整批：记录 `failed`，允许下一轮重试；`scoring_runs` 支持暂停/恢复。

---

## 9. 招呼语生成（`ai/greeter.py`）

### 9.1 设计目标

一句话：**让 HR 觉得"这个人认真看过岗位"，而不是群发。**

参考项目的做法是"生成**一份**草稿 → 可选自评（默认关闭）→ 人工确认/编辑"，**不是**"生成两版让用户二选一"，也不是"生成完直接发"。

### 9.2 输入（缺一不可）

| 输入 | 原因 |
|---|---|
| **完整简历文本** | 让模型跨段落找最相关证据，不要只给摘要 |
| JD 摘要 / 核心职责 | 决定"提哪段经历" |
| 评分理由 + 匹配点 | 复用已经验证过的匹配逻辑 |
| 用户亮点/偏好 | 个性化 |
| **最近 8 条招呼语开头** | 防止句式雷同（群发感的最大来源）。实际从最近 20 条生成历史里取最后 8 条 |
| 语气偏好 | 简洁/真诚/专业 |

### 9.3 建议 Prompt 模板

```text
你是一位资深猎头/求职顾问，正在帮候选人写 BOSS 直聘的第一条招呼语。

【候选人简历】
{resume_full}

【目标岗位】
职位：{title}
公司：{company}
JD：{jd}

【匹配分析（已由另一模型给出，可参考但不要照抄）】
{score_reason}

【候选人希望强调的亮点】
{highlights}

【最近已使用的开头（禁止复用相同开头和句式）】
{recent_openings}

【写作要求】
1. 正文 40~90 字，最多 3 句，整体不超过 300 字符；
2. 第一句必须直接说明"我和这个岗位的哪一点匹配"，不要寒暄；
3. 必须引用 1 个具体事实（项目/数据/行业经验），事实必须来自简历；
4. 不得编造职位、公司、年限、学历、业绩数字；
5. 不得提任何缺点、空窗、转行顾虑；
6. 技术名词最多 2 个，避免堆砌；
7. 不复述 JD，不写"贵司发展前景好"这类空话；
8. 不输出任何 URL、邮箱、电话；
9. 语气：{tone}。

只输出招呼语正文，不要解释。
```

### 9.4 质量检查（默认是可选的建议，不是自动重写）

生成后可以让模型按 4 个维度打分（1–10）：

| 维度 | 检查点 |
|---|---|
| 自然度 | 像普通求职者的简短私信；"您好"不扣分，说教/行业金句/故作熟络扣分 |
| 相关性 | 是否针对岗位突出匹配点；不因"没给业务建议"扣分 |
| 差异化 | 是否有具体经历支撑；不奖励猎奇开头和夸张承诺 |
| 克制度 | 只讲一个匹配点，避免项目名/术语堆叠和求职套话 |

实际行为（务必注意）：

- 受 `ai.greeting_style_suggestions` 控制，**默认 `false`，即默认不调用质量检查**；
- 开启后**只调用一次，不重写、不重试**；
- 均分 < `greeting_review_threshold`（默认 7）时，把 `critique` **追加到 `greeting_style_issues` 建议列表**，草稿照常保留；
- 检查接口不可用时，本批跳过后续检查，不影响生成与保存。

也就是说：**不要把它写成"低分自动重写循环"**，参考实现没有这么做。

### 9.5 本地校验（模型之外的第二道）

| 校验 | 真实处理方式 |
|---|---|
| 长度 40–90 | 只作为 `greeting_style_issues` 建议，**不截断、不重写**；实现上只检查是否超过 90，没有下限检查 |
| 超过 300 字 | 生成时追加警告但**完整保留草稿**；人工选择/编辑时才是硬错误 |
| URL 白名单 | 出现简历、母版或 `profile.portfolio_url` 之外的网址 → 本次生成返回 `None`，带反馈重试（`greeting_max_attempts`，默认 2） |
| 开头重复 | 记录 opening signature 供下一条避开，并提示；不自动重写 |
| 问句偏好 | 仅当 `profile.greeting_preference` 明确写"不提问/不问句"时才提示；不自动改写 |

### 9.6 入库与人工确认（真实行为）

生成阶段只保存**一个草稿**：

```python
save_generated_greeting_preview(
    job_id,
    original=greeting,         # 生成稿
    optimized=None,            # 当前实现不生成第二版
    style_issues=issues,       # 40-90字、>300字、提问偏好、质检 critique 等，都是"建议"
    selected_greeting=greeting,
    selection="generated",
)
# 同时把 status 置为 ready，并写入 greeting_reviewed_at=NULL
```

人工确认（必须显式 `confirmed=true`）：

```python
select_job_greeting(
    job_id,
    selection="original" | "optimized" | "edited",
    edited_greeting="...",     # selection=edited 时必填
    confirmed=True,
)
# 写入 greeting / greeting_selection / greeting_reviewed_at
# 状态只允许 ready / approved / error
# 已 sent/replied/... 的岗位禁止修改
# 所选文案 > 300 字直接报错
```

关于"双版本"：

- 数据库**支持** `greeting_original / greeting_optimized` 两列，选择接口也支持 `original/optimized`；
- 但当前 greeter 的生成流程只写 `original`，`optimized` 为 `None`；
- 所以产品上应描述为"**一份草稿 + 可编辑 + 显式确认**"，不要承诺"AI 自动给两版二选一"。

发送侧的真正闸门：

- `get_jobs_ready_to_send` 会排除 `greeting_selection == 'pending'`；
- 工作台在用户选版本但尚未确认发送时，会把 id 放进 `_workbench_pending_review_ids`，`send_greetings` 本轮跳过；
- `greeting_reviewed_at` 一旦写入，后续生成不会覆盖（防止把已确认文案改掉）。

---

## 10. 自动投递（`executor/sender.py`）——核心

### 10.1 发送前的四道闸

```python
# 真实实现没有独立的 can_send() 函数，四道闸是内联在 send_greetings() 里的，
# 逻辑等价于下面这个封装：
def pre_send_gates_ok(config, force=False) -> bool:
    if platform_locked("boss"):                        return False  # 1. 风险锁（force 也不跳过）
    if not force and is_random_day_off(config):        return False  # 2. 随机休息日 5%
    if not force and not within_send_window(config):   return False  # 3. 09:00-17:00
    if today_sent_count() >= config.daily_limit:       return False  # 4. 日上限 30
    return True
```

补充（与源码一致）：

- 日上限统计 SQL 是 `WHERE action='sent' AND date(created_at)=date('now')`。SQLite 的 `CURRENT_TIMESTAMP` 与 `date('now')` **都是 UTC**，所以额度实际在北京时间 **08:00** 重置，不是 00:00。复现时要么统一用 UTC，要么显式改成本地时区；
- `--force` 跳过"随机休息日"和"发送窗口"，**但不能跳过风险锁和日上限**；
- 发送前还会过滤 `internship_rejection`：岗位类型不符合 `profile.recruitment_type/education` 的直接跳过；
- 发送前会给每打开一个岗位页 `reserve("job_page")`，占用平台总页面额度。

### 10.2 单岗位发送流程（完整）

```
┌ 1. 占用页面额度 → 打开岗位详情页（后台标签）
├ 2. 检查是否已关闭/下架 → job_page_unavailable（不算失败）
├ 3. 模拟浏览 15~30s（browse_before_greet 为 bool，时长单独配置）
├ 4. 找"沟通"按钮（多选择器 + 打分，最多重试 30 次）
├ 5. 点击后固定等 4s，再处理三种首次沟通形态
│    a) 预设招呼语弹窗 → 确认
│    b) startchat 对话框 → 复用 redirectUrl 跳聊天页；拿不到则报错跳过
│    c) 无弹窗 → 已进入聊天页
├ 6. 等待并认领聊天 target（最多 20 × 0.5s）
├ 7. 发送消息（后台 Vue submit 优先，fill+click 兜底）
├ 8. 送达校验（20 × 0.5s，看消息状态）
├ 9. 状态不稳定 → 去聊天列表二次验证（6 × 1s）
└ 10. 关闭标签，写 sent / error
```

### 10.3 识别"岗位已关闭"

在按钮找不到等失败场景下，先判断是不是岗位本身没了，避免把业务结论误报成技术错误。

```python
JOB_CLOSED_MARKERS = (
    "访问的页面不存在", "您访问的页面不存在", "Oops!",
    "职位已关闭", "职位已经关闭", "该职位已关闭", "此职位已关闭", "岗位已关闭",
    "该职位已下线", "该职位已下架", "职位已下线", "职位已下架",
    "该职位已暂停招聘", "职位已暂停招聘", "职位暂停招聘", "停止招聘", "已停止招聘",
    "暂停招聘", "招聘已暂停", "该职位已招满", "职位已招满", "已招满",
    "该职位暂不招人", "暂不招人",
)
```

命中后返回 `{error: "job_page_unavailable", skip_backoff: true}`：标记岗位不可用，但**不触发退避惩罚**。

### 10.4 "沟通"按钮：8 个候选 + 打分

BOSS 的按钮会换 class / 换标签，单一选择器必然失效。参考实现：

```js
(() => {
    const selectors = [
        'a[redirect-url*="/web/geek/chat"]',
        'a[data-url*="/friend/add"]',
        'a.btn-startchat',
        '[ka="job_detail_chat"]',
        '[ka^="go_chat"]',
        '[ka*="gochat"]',
        '.op-btn-chat',
        '.btn-startchat-wrap'
    ];
    const candidates = selectors.flatMap((selector, priority) =>
        Array.from(document.querySelectorAll(selector)).map(el => ({el, selector, priority})));

    const elementState = (el) => {
        const rect = el.getBoundingClientRect();
        const style = getComputedStyle(el);
        const visible = !!(rect.width && rect.height &&
            style.display !== 'none' && style.visibility !== 'hidden' &&
            style.pointerEvents !== 'none');
        const inViewport = visible && rect.bottom > 0 && rect.right > 0 &&
            rect.top < innerHeight && rect.left < innerWidth;
        const x = Math.min(Math.max(rect.x + rect.width / 2, 0), innerWidth - 1);
        const y = Math.min(Math.max(rect.y + rect.height / 2, 0), innerHeight - 1);
        const top = inViewport ? document.elementFromPoint(x, y) : null;
        const topmost = !!(top && (top === el || el.contains(top)));
        return {rect, visible, inViewport, topmost};
    };

    const score = ({el, priority}) => {
        const text = (el.innerText || el.textContent || '').trim();
        const ka = el.getAttribute('ka') || '';
        const redirectUrl = el.getAttribute('redirect-url') || '';
        const dataUrl = el.getAttribute('data-url') || '';
        const tagName = String(el.tagName || '').toLowerCase();
        const state = elementState(el);
        let value = 0;
        if (state.visible) value += 1000;
        if (state.inViewport) value += 500;
        if (state.topmost) value += 300;
        if (tagName === 'a') value += 200;
        if (redirectUrl.includes('/web/geek/chat')) value += 300;
        if (dataUrl.includes('/friend/add')) value += 250;
        if (el.classList?.contains('btn-startchat')) value += 120;
        if (text.includes('沟通')) value += 80;
        if (ka === 'job_detail_chat' || ka.includes('go_chat') || ka.includes('gochat')) value += 60;
        if (el.classList?.contains('btn-startchat-wrap')) value -= 100;
        return value - priority;
    };

    const matches = candidates
        .filter(({el}) => {
            const text = (el.innerText || el.textContent || '').trim();
            const ka = el.getAttribute('ka') || '';
            const redirectUrl = el.getAttribute('redirect-url') || '';
            const dataUrl = el.getAttribute('data-url') || '';
            return text.includes('沟通')
                || redirectUrl.includes('/web/geek/chat')
                || dataUrl.includes('/friend/add')
                || ka === 'job_detail_chat'
                || ka.includes('go_chat') || ka.includes('gochat');
        })
        .sort((a, b) => score(b) - score(a));

    const btn = matches[0]?.el;
    if (!btn) return JSON.stringify({success: false, error: 'no_chat_button'});

    btn.scrollIntoView({block: 'center', inline: 'center'});
    const rect = btn.getBoundingClientRect();
    btn.click();
    return JSON.stringify({
        success: true,
        interaction: 'dom_click',
        x: rect.x + rect.width / 2,
        y: rect.y + rect.height / 2,
        button_text: (btn.innerText || '').trim(),
        redirectUrl: btn.getAttribute('redirect-url')
    });
})()
```

失败兜底：用返回的 `x, y` 走 **CDP 真实鼠标点击**（有些元素监听的是 pointer 事件，`element.click()` 不触发）。

### 10.5 首次沟通的三种弹窗

```js
// 1) 预设招呼语弹窗
'.greet-boss-pop, .greet-pop'

// 2) startchat 对话框（DOM 上可编辑，但当前流程不往里填字）
'.dialog-wrap.startchat-dialog'  内含 'textarea.input-area'

// 3) 普通 dialog 但文案含"预设招呼语/默认招呼语/自动招呼语"
```

处理方式：

| 形态 | 动作 |
|---|---|
| `preset_greeting` | 找 `[ka="dialog_confirm"] / .btn-sure / 文案含 确定/确认/继续/开始沟通`，点击确认 |
| `startchat_dialog` | **只复用返回的 `redirectUrl`** 直接 `navigate` 到聊天页；拿不到 `redirectUrl` 就返回 `startchat_redirect_unavailable`、跳过本岗位（**当前版本不填输入框**） |
| 无弹窗 | 视为已进入会话，继续 |

> 注意：源码里虽然还留着 `_submit_startchat_greeting()`（点击输入框 → SelectAll/Backspace → `type_text(human=True)` → 回读校验 → 点发送真实坐标），但**已无任何调用点**，属于死代码。复现时不要以为 BOSS 新版还能靠"填 startchat 输入框"发出去。

### 10.6 等待聊天页 + 认领 target

```python
for attempt in range(20):
    sleep(0.5)
    if "/web/geek/chat" in evaluate(target, "location.pathname"):
        if chat_matches_job(target, job):
            return {"target_id": target}
    for candidate in get_page_targets():        # 新开 tab 的情况
        if candidate.id != target and "/web/geek/chat" in candidate.url \
           and chat_matches_job(candidate.id, job):
            return {"target_id": candidate.id, "opened_new_tab": True}
return {"success": False, "error": "chat_navigation_timeout"}
```

超时不要盲发：直接失败并关闭标签，避免发到错误会话。

### 10.7 发送消息：后台优先，前台兜底

**首选（不抢焦点）**：找到 `#chat-input` 的 Vue 实例，设置文本并调用组件自身的提交方法。

```js
(() => {
    const input = document.querySelector('#chat-input');
    if (!input) return JSON.stringify({success: false, error: 'no_chat_input'});

    let vue = null, element = input;
    for (let i = 0; i < 15 && element; i++) {
        if (element.__vue__) { vue = element.__vue__; break; }
        element = element.parentElement;
    }
    if (!vue || typeof vue.handleSubmit !== 'function')
        return JSON.stringify({success: false, error: 'legacy_submit_unavailable'});

    input.innerText = GREETING;
    input.dispatchEvent(new InputEvent('input', {
        bubbles: true, inputType: 'insertText', data: GREETING
    }));
    if (vue._data) vue._data.enableSubmit = true;
    vue.handleSubmit();
    return JSON.stringify({success: true, action: 'chat_submitted_background'});
})()
```

**兜底**：真实聚焦输入框 → 清空 → `type_text` → 回读校验 → 点击 `.btn-send` 坐标。

> Vue 内部 API 会随版本变化，必须保留兜底路径。

### 10.8 送达校验（最重要的一步）

"点了发送"不等于"发出去了"。参考实现是**轮询 DOM 消息状态**：

```js
(() => {
    const normalize = (v) => String(v || '')
        .replace(/[\u200b-\u200f\ufeff]/g, '')
        .replace(/\s+/g, ' ').trim();
    const stripLabels = (v) => normalize(v)
        .replace(/(发送中|已读|未读|送达|发送成功|重试|重新发送)$/g, '').trim();
    const textMatches = (v, expected) => {
        const t = stripLabels(v);
        return t === expected || t.includes(expected);
    };
    const messageText = (node) => {
        const content = node.querySelector(
            '.message-content, .text, .content, .message-text, ' +
            '[class*="message-content"], [class*="msg-content"], [class*="text"]');
        return normalize(content ? (content.innerText || content.textContent)
                                 : (node.innerText || node.textContent));
    };
    const expected = normalize(GREETING);

    const own = Array.from(document.querySelectorAll(
        '.chat-record .message-item.item-myself, .chat-record .item-myself, ' +
        '.chat-record .message-item.item-self, .chat-record [class*="item-my"]'));
    const matching = own.filter(node => textMatches(messageText(node), expected));

    const list = document.querySelector('.chat-record');
    const vue = list && list.__vue__;
    const records = vue && Array.isArray(vue.list$) ? vue.list$ : [];
    const matchingRecords = records.filter(m => {
        if (!m || !m.isSelf) return false;
        const text = m.text || m.lastText || m.content || m.message || m.body || '';
        return textMatches(text, expected);
    });

    if (!matching.length && !matchingRecords.length)
        return JSON.stringify({success: true, state: 'missing'});

    const domStates = matching.map(node => {
        const status = node.querySelector('.message-status');
        const cls = status ? String(status.className || '') : '';
        if (cls.includes('status-error')) return 'failed';
        if (cls.includes('status-loading')) return 'pending';
        return 'delivered';
    });
    const recordStates = matchingRecords.map(r => {
        const status = Number(r.status);
        if (status === 4) return 'failed';
        if (status === 0) return 'pending';
        return 'delivered';
    });

    const states = [...domStates, ...recordStates];
    const state = states.includes('delivered') ? 'delivered'
        : states.includes('pending') ? 'pending' : 'failed';
    return JSON.stringify({success: true, state});
})()
```

判定逻辑：

```
missing   → 消息没出现，继续等（最多 20 × 0.5s）
pending   → 继续等
delivered → 再等 2s，仍是 delivered 才记成功
failed    → 立即判失败，不记成功
```

### 10.9 聊天列表兜底验证

当会话内状态"模糊"（既没有明确 delivered，也没有 failed），再去聊天列表按 **公司名 + 完整招呼语** 匹配：

```js
const rows = Array.from(document.querySelectorAll('li[role=listitem]'));
const matched = rows.some(row => {
    const spans = Array.from(row.querySelectorAll('.name-box span'));
    const company = normalize(spans.length >= 2 ? spans[1].textContent : '');
    const last = row.querySelector('.last-msg-text, .last-msg, .message-text');
    const message = normalize(last ? last.textContent : row.innerText);
    return company && message.includes(expectedGreeting) &&
        (company === expectedCompany || company.includes(expectedCompany)
         || expectedCompany.includes(company));
});
```

为什么必须"公司 + 完整招呼语"同时匹配：只匹配公司会串到历史会话，只匹配招呼语可能匹配到别的岗位。

### 10.10 重复发送防护

发送前/发送中发现消息已存在时：

| 已有状态 | 处理 |
|---|---|
| `delivered` | 记为 `already_present`，视为成功（幂等） |
| `pending` | 不重发，报"消息状态待确认" |
| `failed` | 不自动重发，报人工检查 |
| `missing` | 正常发送 |

这条规则能避免重试逻辑造成"同一岗位发两遍"。

### 10.11 失败分类与退避

| 错误 | `skip_backoff` | 处理 |
|---|---|---|
| `job_page_unavailable` | ✅ | 标记岗位失效 |
| `no_chat_button` / 弹窗找不到 | ✅ | 跳过本岗位 |
| `outside_window` | ✅ | 立即停止本轮 |
| `stopped` | ✅ | 用户手动停止 |
| `chat_navigation_timeout` | ❌ | 计一次失败 |
| `captcha` | ❌ | **立即停止 + 平台锁 + 写风险事件** |
| `rate_limit` | ❌ | **立即停止 + 平台锁（`risk_lock_minutes`，默认 10 分钟）+ 写风险事件** |
| `blocked` | ❌ | 停止 + 长冷却，必要时要求人工登录 |

渐进退避：

```
连续 1 次失败 → 等 60s
连续 2 次失败 → 等 120s
连续 3 次失败 → 设置平台锁 `safety.risk_lock_minutes`（默认 10 分钟）并结束本轮
```

> 注意：退避表里的 1800s 只是 `ProgressiveBackoff` 的返回值；落到平台锁上的时长是 `risk_lock_minutes`（默认 10 分钟），不是 30 分钟。

### 10.12 发送主循环伪代码

```python
def send_greetings(config):
    if not pre_send_gates_ok(config):       # 对应 10.1 的四道闸
        return

    jobs = list_jobs(status=["ready", "approved"],
                     greeting_selection__not="pending",
                     has_greeting=True)

    sent_today = today_sent_count()
    consecutive_errors = 0

    for job in jobs:
        if sent_today >= config.daily_limit: break
        if stop_requested(config): break
        if not within_send_window(config): break
        if platform_locked("boss"): break

        result = send_one(job, job.greeting)

        if result.success:
            update_status(job, "sent")
            add_history(job, "sent")
            sent_today += 1
            consecutive_errors = 0
        elif result.error in BACKOFF_ERRORS:
            consecutive_errors += 1
            add_history(job, "error", result.history_detail)
            if result.error in {"captcha", "rate_limit", "blocked"}:
                lock_platform("boss", minutes=10, reason=result.error)
                break
            if consecutive_errors >= 3:
                break
            sleep(backoff(consecutive_errors))
        # skip_backoff 类错误不计入连续失败

        sleep(interval(60, 180))    # 高斯 std=(max-min)/4 + 5% 犹豫 + 突发惩罚
```

节流器真实实现（`throttle.RequestThrottle`）：

```python
def wait(delay_min=60, delay_max=180, last_request_time):
    elapsed = now() - last_request_time
    mean = (delay_min + delay_max) / 2
    std  = (delay_max - delay_min) / 4          # 注意是 /4，不是 /6
    base = max(0, random.gauss(mean, std) - elapsed)

    if random.random() < 0.05:                  # 5% 概率"犹豫"
        base += random.uniform(2.0, 5.0)        # 只加 2~5 秒

    recent_15s = count_requests_within(15)
    recent_45s = count_requests_within(45)
    if recent_45s >= 6:                         # 突发惩罚
        base += random.uniform(4.0, 7.0)
    elif recent_15s >= 3:
        base += random.uniform(1.2, 2.8)

    sleep(base)
```

---

## 11. 回复监测（`executor/monitor.py`）

陪跑产品的价值在"投完之后"，这部分建议一起做。

### 11.1 监测循环

```
每 30 分钟一轮（首次启动前冷却 10 分钟）
  → 打开 /web/geek/chat
  → 抽取会话列表
  → 与本地 jobs 匹配
  → 只处理"最后一条是 HR 发的"会话
  → 每轮最多 5 个会话
```

跟踪状态：`sent / replied / resume_sent / follow_up_sent / needs_resume`。

### 11.2 会话列表抽取 JS

```js
(() => {
    const items = document.querySelectorAll('li[role=listitem]');
    const results = [];
    items.forEach(item => {
        const nameText = item.querySelector('.name-text');
        if (!nameText) return;
        const nameBox = item.querySelector('.name-box');
        const lastMsgEl = item.querySelector('.last-msg-text');
        const msgStatus = item.querySelector('.message-status');
        const unreadEl = item.querySelector('.unread-count, .badge-count, .notice-badge, [class*="unread"]');

        const spans = nameBox ? nameBox.querySelectorAll('span') : [];
        const company = spans.length >= 2 ? spans[1].textContent.trim() : '';
        const hrTitle = spans.length >= 3 ? spans[spans.length - 1].textContent.trim() : '';

        const statusClass = msgStatus ? msgStatus.className : '';
        const lastMsgClass = lastMsgEl ? String(lastMsgEl.className || '').toLowerCase() : '';
        const lastMessage = lastMsgEl ? lastMsgEl.textContent.trim().substring(0, 200) : '';

        // 缺失投递标记不足以证明是 HR 发的，先标 unknown，进会话再确认
        const isOurMessage = statusClass.includes('status-read')
            || statusClass.includes('status-delivery')
            || /(myself|self|mine|outgoing|send)/.test(lastMsgClass);
        const isHrMessage = /(friend|other|incoming|receive)/.test(lastMsgClass);
        const isSystemMessage = /正在与Boss.+沟通|近30天过滤了.+BOSS发来的消息|你与该职位竞争者PK情况|新岗位速递|VIP数据总结|根据你的历史开聊\/收藏岗位|根据你的开聊\/收藏岗位.+为你推荐\d+个新岗位|识别到以下新发布岗位你可能感兴趣|我是你的求职助手|感谢您使用VIP权益|(?:您的|VIP)权益已到期|点击续费vip|牛人vip怎么样|附件简历请求已发送|附件简历已发送给对方|附件简历.{0,80}已发送给Boss/i.test(lastMessage);
        const lastDirection = isOurMessage ? 'me' : (isHrMessage ? 'hr' : 'unknown');

        results.push({
            hr_name: nameText.textContent.trim(),
            company, hr_title: hrTitle,
            last_message: lastMessage,
            has_reply: !!lastMsgEl && lastDirection !== 'me' && !isSystemMessage,
            has_unread: !!unreadEl,
            is_our_message: isOurMessage,
            last_direction: lastDirection,
            element_index: results.length
        });
    });
    return JSON.stringify(results);
})()
```

### 11.3 会话与岗位匹配

按优先级：

1. **HR 姓名 + 公司名完全一致**；
2. HR 姓名一致 + 公司名互相包含；
3. 岗位没有 HR 姓名时，仅按公司名互相包含。

匹配不到就丢弃，**不要按"最新会话"强行绑定**，否则会把 A 公司的回复写到 B 岗位。

### 11.4 方向判定与去重

- 列表页方向可能是 `unknown`，必须打开会话用完整消息再判一次；
- 系统消息（"您正在与Boss沟通""近30天过滤了…"）不算 HR 回复；
- 去重键：**"我最后一条回复之后的 HR 消息文本"**；
- 已有 `reply_pending` 且内容相同 → 跳过；
- 已处理过的相同 HR 消息 → 跳过。

### 11.5 单个会话决策树

```
1. 我已经回复过？            → 同步状态，不再生成
2. 这条 HR 消息处理过？      → 跳过
3. 是拒绝？                  → status=rejected
4. 是要简历？                → 生成定制简历 → needs_resume
5. 普通回复                  → AI 生成回复建议
   - auto_reply=false（默认）→ reply_pending，等人工确认
   - auto_reply=true         → 自动发送（需显式开启）
```

拒绝识别注意：先排除"发送简历/是否接受工作地点"这类**动作卡片**，避免把按钮文案当拒绝。

### 11.6 会话详情抽取

```js
(() => {
    const MESSAGE_SELECTORS = '.chat-message, .message-item';
    const TEXT_SELECTORS = '.msg-text, .text, .message-text';
    // 卡片（简历请求等）的文本要一起收集，按钮文案也算证据
    const CARD_SELECTORS = ['.card', '.card-wrap', '.message-card', '.system-card',
        '.resume-card', '[class*="card"]', '[class*="Card"]',
        '[class*="resume"]', '[class*="Resume"]',
        '[class*="attachment"]', '[class*="Attachment"]'].join(',');
    const ACTION_SELECTORS = 'button, a, [role=button], .btn, [class*="btn"], [class*="button"]';

    const normalize = v => (v || '').replace(/\s+/g, ' ').trim();
    const isVisible = el => el && el.getClientRects().length > 0
        && getComputedStyle(el).visibility !== 'hidden'
        && getComputedStyle(el).display !== 'none';
    const visibleText = el => isVisible(el)
        ? normalize(el.innerText || el.textContent || el.getAttribute('aria-label') || el.getAttribute('title'))
        : '';

    const msgs = document.querySelectorAll(MESSAGE_SELECTORS);
    const results = [];
    msgs.forEach(msg => {
        const parts = [];
        const textEl = msg.querySelector(TEXT_SELECTORS);
        if (textEl) parts.push(visibleText(textEl));
        msg.querySelectorAll(CARD_SELECTORS).forEach(card => {
            parts.push(visibleText(card));
            card.querySelectorAll(ACTION_SELECTORS).forEach(a => parts.push(visibleText(a)));
        });
        if (!parts.length) parts.push(visibleText(msg));
        const text = normalize(parts.join(' '));
        if (!text) return;

        // 简历请求卡片：必须同时有"附件简历"和请求意图
        const isResumeCard = (text.includes('附件简历') || text.includes('您的附件简历'))
            && ['是否同意', '同意', '想要一份', '请求', '获取', '发送', '发给'].some(k => text.includes(k));

        // 发送方：class 判定优先，失败再结合系统消息特征
        const cls = [msg, ...msg.querySelectorAll('[class]')]
            .map(el => String(el.className || '').toLowerCase()).join(' ');
        let sender = 'unknown';
        if (/(^|\s|[-_])(item-myself|message-self|msg-self|is-self|my-message|message-mine|from-me|outgoing)(\s|$|[-_])/.test(cls)) sender = 'me';
        else if (/(^|\s|[-_])(item-friend|message-other|message-receive|from-other|incoming)(\s|$|[-_])/.test(cls)) sender = 'hr';

        results.push({sender, text: text.substring(0, 500),
                      kind: isResumeCard ? 'resume_request_card' : 'message'});
    });
    return JSON.stringify(results);
})()
```

---

## 12. 发送简历

当判定 HR 在要简历时，有两种做法：

### 12.1 人工确认后由程序发送（推荐）

1. 在工作台里生成定制简历（Markdown → PDF/PNG），人工预览；
2. 用户确认后，程序进入会话，点击"发送简历"按钮（实际选择器 `[d-c="62009"]`，不是 `.toolbar-btn`）；
3. 等待选择简历对话框：

```js
(async () => {
    for (let i = 0; i < 10; i++) {
        const dialog = document.querySelector('.choose-resume-dialog');
        if (dialog && dialog.offsetHeight > 0) {
            const items = dialog.querySelectorAll('.list-item');
            const names = Array.from(items).map(it => {
                const n = it.querySelector('.resume-name');
                return n ? n.textContent.trim() : '';
            });
            return JSON.stringify({success: true, items: names.length, names});
        }
        await new Promise(r => setTimeout(r, 300));
    }
    return JSON.stringify({success: false, error: 'dialog_not_appeared'});
})()
```

4. 参考实现**固定选第一个 `.list-item`**（不按名字选），再点 `.choose-resume-dialog .btn-confirm`。若要支持"选指定简历"，需要自己加按 `.resume-name` 匹配的逻辑；
5. 验证（等 2 秒，看最近 8 条消息）：

```js
(async () => {
    await new Promise(r => setTimeout(r, 2000));
    const msgs = document.querySelectorAll('.message-item');
    const lastEight = Array.from(msgs).slice(-8);
    for (const m of lastEight) {
        const text = m.textContent.trim();
        if (text.includes('附件简历请求已发送')
            || text.includes('联系方式已隐藏')
            || text.includes('简历已发送')) {
            return JSON.stringify({sent: true});
        }
    }
    return JSON.stringify({sent: false});
})()
```

### 12.2 定制简历的质量约束

- 只允许调整顺序、强调、措辞，**不得新增事实**；
- 项目标题 + 至少一条核心经历必须保留；
- 数字必须带周期和归属（"3 个月做到 X"而不是"X"）；
- 不允许为了压到 3 页而删项目；
- 生成后做本地校验：是否有过程性表达、是否新增占位符、是否丢失核心事实、是否几乎没改。

---

## 13. 风控参数总表

| 层 | 参数 | 参考默认值 | 我们的建议 |
|---|---|---|---|
| 发送间隔 | 高斯，`std=(max-min)/4` | 60–180s | 90–240s |
| 犹豫停顿 | 概率 | 5%，额外 +2–5s | 保持 |
| 突发惩罚 | 频率检测 | 15s≥3 次 +1.2–2.8s；45s≥6 次 +4–7s | 保持 |
| 日发送上限 | `daily_limit` | 30 | **20**（新号更低） |
| 日额度重置 | SQLite `date('now')` | UTC，北京时间 08:00 | 显式改本地时区 |
| 发送窗口 | `send_windows` | 09:00–17:00 | 10:00–17:00 |
| 随机休息日 | `day_off_probability` | 5% | 10% |
| 发送前浏览 | `browse_before_greet` | 开，15–30s | 20–40s |
| 搜索页上限 | 每日（BOSS） | 60 | 40 |
| 详情页上限 | 每日（BOSS） | 900 | 300 |
| 平台总页面 | 每日（BOSS） | 1100 | 500 |
| 采集间隔 | 2–5s × 倍率 | ×1.5 | 3–6s ×1.5 |
| 采集后冷却 | 投递前 | 5–15 分钟 | 保持 |
| 采集风险暂停 | 验证码/频控 | 5–10 分钟 | 30 分钟 |
| 账号风险锁 | `risk_lock_minutes` | 10 分钟 | 30 分钟 |
| 连续失败 | 停止阈值 | 3 | 3 |
| 监测间隔 | 轮询 | 30 分钟 | 30–60 分钟 |
| 单轮处理会话 | 上限 | 5 | 3 |
| 二次跟进 | 间隔 | 30 小时（配置文件） | 保持；注意代码内兜底默认是 48 小时 |
| 自动回复 HR | 默认 | **关闭** | 关闭 |

---

## 14. 配置模板

> 说明：参考项目的真实键名以 `config.example.yaml` 为准（`ai.*`、`collection.*`、`safety.*`、`monitor.*`）。下面这份是**给我们落地用的归并模板**，键名做了简化，数值体现了"参考默认值 + 我们更保守的建议"。

```yaml
llm:
  provider: "anthropic"          # 或 openai-compatible
  api_key: "sk-..."
  scoring_model: "claude-sonnet-4-20250514"
  greeting_model: "claude-sonnet-4-20250514"
  concurrency: 2

profile:
  resume_path: "./resumes/master.md"
  highlights: ["7 年 B 端产品", "主导过 0-1 SaaS"]
  tone: "真诚、简洁"

search:
  keywords: ["产品经理", "AI 产品经理"]
  cities: ["深圳", "广州"]
  salary_min: 20
  salary_max: 45
  experience: ["3-5年"]
  degree: ["本科"]
  max_pages_per_keyword: 20
  collection_delay_multiplier: 1.5

scoring:
  threshold: 70
  max_candidates: 20
  second_review: false          # 参考实现默认关闭；复核分数带固定为 68~79
  max_attempts: 2

greeting:
  min_chars: 40                 # 只是建议值，用于生成提示
  max_chars: 90                 # 只是建议值
  max_total_chars: 300          # 人工选择/编辑时才是硬限制
  review_threshold: 7
  style_suggestions: false       # 默认关闭；开启也只检查一次，不重写

throttle:
  daily_limit: 20
  interval_min: 90
  interval_max: 240
  send_windows: ["10:00-17:00"]
  day_off_probability: 0.10
  browse_before_greet: true      # 布尔开关；时长单独配
  browse_duration_min: 20
  browse_duration_max: 40

safety:
  daily_search_page_limit: 40
  daily_detail_page_limit: 300
  daily_platform_page_limit: 500
  risk_pause_min_minutes: 15      # 采集风控暂停（参考 5–10 随机，我们更保守）
  risk_pause_max_minutes: 30
  risk_lock_minutes: 30           # 投递风控锁（参考 10，我们 30）

collection:
  collection_delay_multiplier: 1.5
  max_consecutive_page_failures: 3
  boss_salary_decode_failure: "stop"   # stop（默认）/ skip_job

browser:
  proxy_host: "127.0.0.1"
  proxy_port: 3456
  chrome_ports: [9222, 9229, 9333]
  chrome_user_data_dir: "~/.bosshunter-chrome"
  auto_start_proxy: true
  enable_port_guard: true

monitor:
  enabled: true
  interval_minutes: 30
  initial_cooldown_minutes: 10
  max_conversations_per_cycle: 3   # 参考实现是 5，我们建议更保守
  max_resume_sends_per_cycle: 3
  auto_reply_hr_questions: false

follow_up:
  enabled: false                   # 参考实现默认关闭
  hours: 30
  skip_weekends: true
```

---

## 15. 复现路线（建议按里程碑推进）

### M0：浏览器底座（1 天）
- [ ] 启动专用 Chrome（独立 profile，远程调试端口）
- [ ] Node CDP Proxy 跑通 `new_tab / evaluate / close_tab`
- [ ] 手动登录 BOSS，验证 `/web/geek/job` 能取到 `document.title`

### M1：采集（2–3 天）
- [ ] 城市映射表 + 搜索 URL 构造
- [ ] 列表 JS 抽 30 条
- [ ] 滚动伪翻页 + 新 ID 检测
- [ ] 详情 JS 抽 JD/HR/活跃度
- [ ] 薪资字体解码（先做静态表，再做动态 cmap）
- [ ] 风险检测 + 落库 + 锁
- [ ] 断点续采

**验收**：单关键词单城市采到 200 条，无重复，异常页面能停。

### M2：评分与预筛（2 天）
- [ ] 预筛规则 + 单测
- [ ] 评分 JSON schema 校验 + 程序算分 + cap
- [ ] 阈值/复核/失败重试
- [ ] 工作台展示证据链

**验收**：同 JD 反复评分方差可控；cap 生效；误杀率人工抽查 < 10%。

### M3：招呼语（2 天）
- [ ] 生成 prompt + 长度/事实约束
- [ ] 建议式质检（默认关闭，开启也只检查一次、不重写）
- [ ] 本地校验（URL、重复开头、问句偏好）
- [ ] 草稿入库 + 人工确认/编辑（`greeting_reviewed_at` 锁稿）

**验收**：20 条招呼语人工盲评，≥ 15 条"愿意回复"。

### M4：投递（3–5 天，最重）
- [ ] 四道闸 + 持久化额度
- [ ] 打开详情 → 关闭页检测 → 浏览 → 找按钮
- [ ] 三种弹窗处理
- [ ] 聊天 target 认领
- [ ] 后台 Vue 提交 + fill/click 兜底
- [ ] 送达校验（delivered/pending/failed）
- [ ] 聊天列表兜底验证
- [ ] 重复发送防护
- [ ] 失败分类 + 退避 + 风险锁

**验收**：连续 10 个真实岗位，成功 8 个以上，0 个假 `sent`，0 个重复发送。

### M5：监测与简历（3 天）
- [ ] 聊天列表抽取 + 岗位匹配
- [ ] 方向判定 + 系统消息过滤 + 去重
- [ ] 拒绝/要简历识别
- [ ] 回复建议（默认人工确认）
- [ ] 简历选择对话框 + 发送验证
- [ ] 二次跟进

### M6：工作台与观测
- [ ] 漏斗（采集→评分→确认→发送→回复→面试）
- [ ] 风险事件、失败原因、证据链
- [ ] 导出

---

## 16. 踩坑清单（血泪版）

| # | 坑 | 现象 | 解法 |
|---|---|---|---|
| 1 | Chrome 136+ 不加 `--user-data-dir` | `/json/version` 连不上 | 必须加独立目录 |
| 2 | 复用日常 Chrome profile | 启动失败/互相锁 | 专用 profile |
| 3 | 只做滚动或只做 `page` 分页 | 某种布局下永远拿第一页 | 先探测滚动容器，双模式都实现 |
| 4 | 薪资乱码 | 预筛批量误杀 | 字体 cmap 动态解码 |
| 5 | 解析失败当不匹配 | 静默丢岗位 | 单独标记，不参与筛选 |
| 6 | 单选择器找按钮 | 改版后全失败 | 8 候选 + 打分 + 坐标兜底 |
| 7 | `element.click()` 无效 | 有按钮但没反应 | CDP 真实鼠标坐标 |
| 8 | 直接设置 `input.value` | 输入框有字但发不出 | 真实聚焦 + 逐字键入 |
| 9 | 点了发送就记成功 | 大量假 `sent` | DOM 送达校验 |
| 10 | 只看会话内状态 | 偶发误判 | 聊天列表兜底（公司+全文） |
| 11 | 按最新 tab 认领 | 发到别的会话 | 用 job_id / 公司+职位校验 |
| 12 | 列表方向 `unknown` 当 HR | 自己消息触发回复 | 打开会话二次判定 |
| 13 | 系统消息当 HR | 反复生成回复 | 系统消息正则过滤 |
| 14 | 重试导致重复发送 | 同岗位两条招呼 | `already_present` 幂等 |
| 15 | 额度只存内存 | 重启后超额发送 | 落库 + 自然日统计 |
| 16 | 并发写 SQLite | `database is locked` | 单写线程 + WAL + 重试 |
| 17 | AI 并发过高 | 429/超时 | 并发 ≤ 2~3 + 重试 |
| 18 | 模型编 URL/经历 | 尴尬甚至违规 | 本地 URL 白名单 + 事实校验 |
| 19 | 把"关闭岗位"当失败 | 连续失败触发长退避 | `skip_backoff` 分类 |
| 20 | 验证码硬刚 | 封号 | 立即停 + 冷却 + 人工介入 |
| 21 | 后台 tab 滚动失效 | 永远只能看到首屏 | 必要时 `bringToFront` |
| 22 | 时区/跨天 | 日额度计算错 | 统一时区（参考实现实际按 UTC 统计） |
| 23 | 页面没加载完就抽 | 空列表 | `wait_for_load` + 重试 |
| 24 | 选择器无回归测试 | 每次改版靠猜 | 存 HTML fixture |
| 25 | 只做滚动不做 page 分页 | 某些列表布局永远采不到第 2 页 | 先探测滚动容器，双模式都实现 |
| 26 | 每条岗位新开一个详情标签 | 标签爆炸、内存高、易被检测 | 复用同一个 worker 标签 |
| 27 | 把质检当自动重写 | token 翻倍、文案越改越怪 | 参考实现只给建议，默认不质检 |
| 28 | 照搬"双版本二选一"设计 | 实际只有一份草稿，会做出空功能 | 改为"草稿 + 人工确认/编辑" |
| 29 | 只允许 `approved` 发送 | 大量 `ready` 岗位永远发不出去 | 发送条件用 `ready` + `approved` |
| 30 | 日额度按本地 0 点重置 | 实际 SQLite 用 UTC，北京 08:00 重置 | 显式统一时区 |
| 31 | 犹豫停顿设成几十秒 | 单次发送被无谓拖慢 | 5% 概率额外 +2~5 秒即可 |
| 32 | 风险事件字段命名不统一 | 查询/统计为空 | 统一用 `event_type` |

---

## 17. 参考文件索引

| 内容 | 文件 |
|---|---|
| 采集实现（43KB） | [boss.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/collection/platforms/boss.py) |
| 采集编排/冷却/断点 | [orchestrator.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/collection/orchestrator.py) |
| 投递实现（61KB） | [sender.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/executor/sender.py) |
| 回复监测（87KB） | [monitor.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/executor/monitor.py) |
| 评分 | [scorer.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/ai/scorer.py) |
| 招呼语 | [greeter.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/ai/greeter.py) |
| 定制简历 | [resume.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/ai/resume.py) |
| 硬预筛 | [prefilter.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/ai/prefilter.py) |
| 节流 | [throttle.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/throttle.py) |
| 风险锁 | [platform_safety.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/platform_safety.py) |
| 数据库 | [db.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/db.py) |
| 浏览器运行时 | [runtime/__init__.py](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/src/bosshunter/browser/runtime/__init__.py) |
| 项目说明 | [README.md](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/README.md) |
| 快速开始 | [QUICKSTART.md](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/docs/QUICKSTART.md) |
| Agent 接口 | [AGENT_API.md](file:///D:/APP/pyCharm/JupyterProject/goutoujunshi/BossHunter/docs/AGENT_API.md) |

---

## 附：一张图记住整条链路

```
[登录态 Chrome] ──CDP──> [Node Proxy] ──HTTP──> [Python 业务]
                                                   │
   ①采集：搜索URL → 列表JS → 滚动新ID → 详情JS → 工资解码 → 风险检测
                                                   │
   ②预筛：薪资/实习/排除词/黑名单/外包标签
                                                   │
   ③评分：五维结构JSON + 程序求和 + cap + 临界复核 → ready
                                                   │
   ④招呼语：简历+JD → 生成草稿 → 建议式质检 → 本地校验 → 人工确认/编辑 → ready
                                                   │
   ⑤投递：四道闸 → 开详情 → 浏览 → 找按钮(打分) → 弹窗三分支
           → 认领聊天页 → 后台提交 → 送达校验 → 列表兜底 → sent
                                                   │
   ⑥监测：聊天列表 JS → 岗位匹配 → 方向判定 → 去重
           → 拒绝/要简历/普通回复 → 人工确认 → replied/needs_resume
                                                   │
   ⑦简历：按JD改写母版 → 校验 → PDF → 选择简历 → 验证发送
```

---

> 最后一句：这套系统真正的护城河不是"能点按钮"，而是 **送达校验 + 幂等 + 风控落库 + 人工确认** 这四件事。先把这四件做对，再谈效率。
