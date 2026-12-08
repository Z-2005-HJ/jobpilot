# S9 · 运营、看板与评测

## 目标
让用户每天知道「现在该做什么」，让每个数字都能回到事件流水，让每次改动都有评测闸门。

## 范围
- 今日任务：投递确认 / 改简历 / 回复确认 / 面试准备 / 训练任务；每项带 source_type + source_id。
- 看板：精投与海投双漏斗，所有数字由 history 重算。
- 周报：双漏斗 + 简历修改次数 + 下周待办。
- 对账：看板口径 vs 明细回放，差异必须为 0。
- 演示种子：新环境三步启动；不依赖真实平台。
- Offer 对比：薪资 30% + 成长 25% + 稳定 15% + 通勤 10% + 团队 10% + 行业 10%。
- 失败分类：intent/slot/memory/retrieval/tool/generation。
- 三张版本表：prompt / model / kb 联动登记。
- 评测：EVAL-PARSE 9、SCORE 60、FACT 40、GREET 20、REPLY 30、RENDER 30、INJECT 20、INTERVIEW 30；pass^k 与 CI 门禁。
- 可观测：服务可用 / 结果可用 / 业务成功三层口径；P0/P1/P2 告警分级。
- Web 工作台与自由指令路由（未知意图先追问）。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S9-01 | 看板数字可由 history 重算 | `test_dashboard_reconciles_*` |
| REQ-S9-02 | 今日任务可回源 | `test_seed_and_tasks_have_sources` |
| REQ-S9-03 | 周报含双漏斗 | 同上 dashboard |
| REQ-S9-04 | 三步启动演示 | 同上 seed |
| REQ-S9-05 | Offer 多维对比 | `test_offer_compare_weighted` |
| REQ-S9-06 | 失败分类与版本表 | `test_failure_layers_and_versions` |
| REQ-S9-07 | 版本联动 | 同上 |
| REQ-S9-08 | 8 组评测与门禁 | `test_eval_groups_and_gate` |
| REQ-S9-09 | Web 工作台可用 | `test_web_pages` |
| REQ-S9-10 | trace 全链路可查 | `test_trace_id_links_*` + `find_trace` |

## 接口
`today_tasks`；`funnel` / `weekly_report` / `reconcile_dashboard`；`offer_compare`；`record_failure` / `failure_trend`；`register_versions`；`run_group` / `ci_gate`；`route_intent`。

## 风险
- 看板与明细不一致：以 history 为唯一口径，附对账接口。
- 评测用例失真：fixture + 规则/Judge 双评分，P0 组必须 100%。
