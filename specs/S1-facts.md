# S1 · 建档与事实台账

## 目标
把简历变成可追溯、可确认、可复用的结构化事实；所有对外产物只允许引用已确认事实。

## 范围
- 个人档案（联系方式、城市、目标岗位、期望薪资、到岗时间、学历）。
- 简历解析：PDF 文本层 / DOCX / 图片视觉兜底；逐块带页码与字符区间。
- 无法识别段落标记 `needs_manual`，保留原文，不静默丢弃。
- 六槽位追问：动作 / 对象 / 规模 / 周期 / 结果 / 量化；同一槽位 3 次未补齐 → `pending_fill`。
- 事实确认：`unconfirmed → confirmed`，重复确认幂等；引用未确认事实抛 `UnconfirmedFactError`。
- 能力盘点：每个能力项关联 fact_id 或显式 `no_fact`。
- 评测样本：9 份简历（3 内容 × pdf/docx/png）。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S1-01 | 事实唯一真源，禁止直接写简历 | 全链路引用 facts |
| REQ-S1-02 | 解析失败不丢段落 | `test_unparsed_paragraph_*` |
| REQ-S1-03 | 未确认事实拦截 | `test_unconfirmed_fact_is_rejected` |
| REQ-S1-04 | 六槽位状态机 | `test_slot_machine_skip_and_revise` |
| REQ-S1-05 | 改口不丢已填槽位 | 同上 |
| REQ-S1-06 | 能力项可追溯 | `test_capability_items_*` |
| REQ-S1-07 | 图片走视觉模型并标注 extraction=vision | `test_vision_extraction_marked` |
| REQ-S1-08 | 9 份样本字段成功率 ≥95% | `test_nine_resume_samples_parse` |

## 接口
`parse_resume(path, gateway) -> ParsedResume`；`FactDraft`；`SlotSession`；`confirm_fact` / `assert_citable`；`assess_capability(role_class, facts, jd_samples)`。

## 风险
- 扫描件可读性差时必须标记人工补录，不得猜测数字。
- 简历原件包含 PII，解析结果落库前不进入日志全文。
