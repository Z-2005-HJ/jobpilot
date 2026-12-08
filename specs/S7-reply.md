# S7 · 回复监测

## 目标
把 HR 消息安全地映射回具体岗位，提出状态迁移，等待人工确认后落库。

## 范围
- 只处理 inbound 消息；发件不处理。
- 匹配：公司名 + HR 姓名双校验；任一不符丢弃；多岗位命中视为 ambiguous 丢弃。
- 分类：hr_reply / system / rejection / needs_resume。
- 去重：conversation + company + hr + text 指纹；重复消息 0 写入。
- 迁移建议：replied / rejected / needs_resume / interviewing；默认只生成 proposal，人工确认后写状态与 history。
- 时间线：从 history 回放完整状态变化。
- 跟进：只起草不发送；同岗位最多 2 次。
- 人机互斥：human lock 生效时 agent 不动作。
- 未匹配消息写事件，不猜测归属。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S7-01 | 双校验匹配 | `test_dual_match_*` / `test_wrong_hr_name_*` |
| REQ-S7-02 | 四分类 | `test_classifier_rules` |
| REQ-S7-03 | 去重 0 重复 | `test_dual_match_*` |
| REQ-S7-04 | 建议不自动落库 | `test_proposal_needs_confirmation_*` |
| REQ-S7-05 | 时间线可回放 | 同上 replay_timeline |
| REQ-S7-06 | 跟进 ≤2 | `test_followup_max_two` |
| REQ-S7-07 | 人机互斥 | `test_human_lock_*` |

## 接口
`monitor_once(snapshot)`；`classify`；`match_job`；`apply_proposal`；`replay_timeline`；`draft_followup`；`acquire_human_lock` / `release_human_lock`。

## 风险
- 同名公司多岗位：ambiguous 丢弃优于错配。
- 系统通知误判为 HR 回复：模板关键词优先归类 system。
