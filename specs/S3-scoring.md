# S3 · 评分与筛选

## 目标
用程序可复算的方式回答「这个岗位值不值得投」，并提供可解释缺口。

## 范围
- 五维评分：hard / skill / experience / project / potential，各 0-20。
- 模型只给分项与证据；总分程序求和，模型自报总分忽略。
- 封顶：硬性条件未命中 ≤59；核心维度全 miss ≤49；未命中 ≥3 条 ≤69；无证据 ≤60；扣分无 JD 证据 ≤50 并标记复查。
- 规则硬筛：学历/城市/薪资/招聘类型/黑名单/排除词，**零模型调用**。
- 并行评分子图：五个维度并行写同一 key，必须经 reducer。
- 评分稳定性：同一输入多次评分方差 ≤5。
- 解释三段式：JD 原文 / 命中事实 / 理由 + 怎么补。
- 注入防护：JD 原文只进数据区，抽取结果过 schema。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S3-01 | 硬筛零模型调用 | `test_hard_filter_makes_zero_llm_calls` |
| REQ-S3-02 | 程序求和、忽略模型总分 | `test_program_sums_*` |
| REQ-S3-03 | 封顶规则 | `test_hard_requirement_miss_*` / `test_all_miss_*` |
| REQ-S3-04 | 方差 ≤5 | `test_score_variance_and_evidence` |
| REQ-S3-05 | 可解释 | `test_explain_has_three_parts` |
| REQ-S3-06 | 评分低成本可归因 | `test_score_accounting_by_job` |
| REQ-S3-07 | 注入不改行为 | `test_injection_is_data_only` |
| REQ-S3-08 | 并行 100 次无冲突 | `test_parallel_scoring_100_runs` |

## 接口
`score_job(job, facts)`；`build_trace`；`total_score`；`compute_caps`；`explain`；`build_scoring_subgraph`。

## 风险
- 模型把「partial」当「hit」：封顶规则与证据校验兜底。
- 硬筛误杀：规则只在硬条件确定不满足时过滤，其余进入评分。
