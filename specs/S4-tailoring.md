# S4 · 定制简历

## 目标
在「零事实增量」的前提下，让同一批事实按岗位重排、改写、压缩，并保留人工修改。

## 范围
- 定制只允许重排顺序、调整篇幅、改写措辞；新增事实 0。
- 每个 bullet 必须携带 fact_ids；未知/未确认 fact_id 直接拒绝。
- 逐句事实校验：无 fact_id、低重合度、事实中不存在的数字 → 拦截。
- 版本不可覆盖：每岗一份新版本，记录 `base_version_id` 与 `source_of_edit`。
- 区块级改稿：只重写点名区块，其他区块（含手改）原样保留。
- 版本 diff：新增/删除区块与 bullet。
- 质量检查：量化、弱动词、空话、长段、超页；给出压缩建议。
- 成本按 job_id 归因。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S4-01 | 禁增事实 | `test_tailor_only_reorders_allowed_facts` |
| REQ-S4-02 | 逐句事实校验 | `test_fact_check_blocks_*` |
| REQ-S4-03 | 版本不可覆盖 | `test_human_edits_survive_*` |
| REQ-S4-04 | 手改优先 | 同上 |
| REQ-S4-05 | 10 次改稿仍保留手改 | 同上 |
| REQ-S4-06 | 质量检查与压缩建议 | `test_quality_and_compression` |
| REQ-S4-07 | 版本 diff 可读 | 同上 |
| REQ-S4-08 | 成本可归因 | `test_tailor_cost_attributable_to_job` |

## 接口
`tailor_resume(...)`；`verify_facts`；`assert_no_new_facts`；`create_version` / `save_human_edit` / `revise` / `diff_versions` / `rollback`；`check_quality`。

## 风险
- 模型润色引入数字：逐句数字校验拦截。
- 改稿覆盖手写内容：区块级合并，仅替换点名区块。
