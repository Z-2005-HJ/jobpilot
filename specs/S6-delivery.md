# S6 · 批量投递

## 目标
把「确认过的岗位 + 版本 + 招呼语」安全送到 HR，且可审计、可重试、绝不重复。

## 范围
- 投递队列四态：pending / sending / sent / failed；整批启停、单条移除。
- 四道闸门固定顺序：风险锁 → 休息日 → 时间窗 → 日额度；任一未过立即停止。
- 官方日上限 100 不可突破；系统默认额度远低于此。
- 十步发送：幂等检查 → 状态 sending → 打开岗位 → 风控确认 → 发送 → DOM 校验 → 截图 → 回执 → 状态迁移。
- 送达校验：公司名 + 完整招呼语双匹配；结果 delivered / pending / failed / missing。
- 幂等键 `send:{job_id}:{resume_version_id}`；已有 delivered 绝不重发。
- 招呼语九条约束：公司名、岗位关键词、事实亮点、无编造数字、≤120 字、无敏感词、无占位符、无乱码、语气完整。
- 风控命中：风险事件、平台锁、失败落库。
- Saga：不可逆错误记录事故并转人工，不删除历史。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S6-01 | 四道闸门顺序固定 | `test_gate_order_*` / `test_quota_gate_*` |
| REQ-S6-02 | 未确认不得发送 | `test_unapproved_job_is_blocked` |
| REQ-S6-03 | 10 岗送达、0 假 sent、0 重复 | `test_ten_jobs_*` |
| REQ-S6-04 | 模糊 DOM 不得判成功 | `test_missing_delivery_*` |
| REQ-S6-05 | 风控即停加锁 | `test_risk_locks_and_stops` |
| REQ-S6-06 | 额度进程重启一致 | 同上额度测试 |
| REQ-S6-07 | 招呼语九约束 | `test_greeting_nine_constraints` |
| REQ-S6-08 | 失败可重试且不重发 | 幂等测试 |
| REQ-S6-09 | Saga 事故留痕 | `test_saga_compensation_*` |

## 接口
`build_queue` / `approve_batch` / `send_batch` / `send_one`；`gate`；`validate_greeting`；`verify_delivery`；`saga_compensate`；`lock_until_next_day`。

## 风险
- 页面发送成功但 DOM 未刷新：轮询 3 次，仍模糊则记为 error 并人工核对。
- 额度并发：单写线程 + 数据库计数，进程重启后仍一致。
