# S8 · 面试闭环

## 目标
围绕具体岗位形成「准备包 → 模拟面试 → 评分 → 复盘 → 训练任务」的闭环。

## 范围
- 准备包：10-15 题，每题必须关联 fact_id 或 JD 片段；含公司背景、要求复述、匹配点、反问清单。
- 模拟面试：开放对话用 LangGraph loop；每次追问必须引用上一轮回答；STAR 缺失优先追问。
- 评分：五维（表达/逻辑/深度/案例/应变），程序汇总；逐题点评与弱项清单。
- 复盘：输出可执行弱项清单，自动生成 1-2 个训练任务，可勾选完成。
- 题库：按公司/岗位/轮次/标签检索。
- 多 Agent：supervisor 分派 prep/grade/retro，handoff 卡携带 focus/tokens/latency。
- 严禁真实面试中的实时答案提示；只做练习。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S8-01 | 准备包 10-15 题且可溯源 | `test_prep_pack_questions_*` |
| REQ-S8-02 | 追问引用上轮回答 | `test_followup_references_*` / loop 测试 |
| REQ-S8-03 | STAR 分析 | 同上 |
| REQ-S8-04 | 五维评分程序汇总 | `test_grade_and_retro_*` |
| REQ-S8-05 | 复盘生成训练任务 | 同上 |
| REQ-S8-06 | 题库组合检索 | `test_question_bank_search` |
| REQ-S8-07 | 多 Agent 工单卡与成本 | `test_multiagent_handoff_cards` |
| REQ-S8-08 | 面试 loop interrupt 可恢复 | `test_interview_loop_*` |

## 接口
`build_prep_pack`；`next_question` / `analyze_answer` / `rule_report`；`grade_session`；`retro` / `toggle_task`；`search_questions`；`build_interview_loop`；`run_multiagent`。

## 风险
- 追问不贴上下文：规则强制拼接上一轮片段。
- 评分虚高：分项规则 + 证据要求，总分程序计算。
