# JobPilot 规格索引

本目录是 AGENTS.md 的展开：每个阶段一份 spec，需求编号 REQ-Sx-yy，验收以测试和证据为准。实现代码与测试一一对应。

| 阶段 | 主题 | 关键交付 | 测试文件 |
|---|---|---|---|
| S0 | 工程地基 | 配置优先级、迁移、网关重试、PII、trace、State 无死字段 | `tests/test_s0_foundation.py` |
| S1 | 建档与事实台账 | 9 份简历解析、六槽位、确认闸门、能力盘点 | `tests/test_s1_facts.py` |
| S2 | 渲染内核 | 模板 DSL、DOCX/PDF、五项几何校验、ATS、幂等 | `tests/test_s2_render.py` |
| S3 | 评分与筛选 | 五维分项、程序求和+封顶、零模型硬筛、并行 reducer | `tests/test_s3_scoring.py` |
| S4 | 定制简历 | 禁增事实、逐句校验、手改优先、版本链 | `tests/test_s4_tailor.py` |
| S5 | 采集与浏览器 | 200 条 0 重复、断点续采、风控两次确认、薪资解码 | `tests/test_s5_collect.py` |
| S6 | 批量投递 | 四道闸门、十步发送、DOM 送达校验、幂等、Saga | `tests/test_s6_send.py` |
| S7 | 回复监测 | HR+公司双校验、四分类、去重、待确认迁移、跟进≤2 | `tests/test_s7_monitor.py` |
| S8 | 面试闭环 | 准备包 10-15 题、内容追问、五维评分、复盘、多 Agent | `tests/test_s8_interview.py` |
| S9 | 运营与评测 | 今日任务、看板对账、周报、版本表、8 组评测 | `tests/test_s9_ops.py` |

## 通用验收口径

- 每个 REQ 至少一个测试；测试名带 `@pytest.mark.REQ_Sx_yy`。
- 单文件 ≤ 500 行、单函数 ≤ 50 行（`ruff` + 人工检查）。
- 新增分支覆盖率 ≥ 80%（当前 84%）。
- 任何外部副作用都必须有幂等键与事件流水。
- 评测门禁：P0 组（FACT / INJECT / REPLY）必须 100%，其余达阈值。

## 非目标

- 不做自动登录、不绕过验证码、不做简历造假、不提供真实面试实时答案。
- 不做多用户、多租户、云同步；首版只接 BOSS 直聘。
