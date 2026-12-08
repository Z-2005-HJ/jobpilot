# ADR-0004 · 投递状态机与幂等键

- 状态：接受（冻结抽象）
- 日期：2026-12-03

## 背景
重复投递会直接伤害求职者信誉；进程重启、重试、并发都可能造成重复发送。

## 决策
- 状态机唯一实现于 `domain/state_machine.py`，禁止旁路写 `jobs.status`。
- 幂等键 `send:{job_id}:{resume_version_id}`，`deliveries.idem_key` 唯一约束。
- 已有 `delivered` 记录视为成功，绝不重发。
- 发送前置四道闸门，顺序固定；额度以数据库当日计数为准。
- 风控命中写风险事件并锁到次日 00:00。
- 副作用后置到 LangGraph `interrupt` resume 之后。

## 后果
- 崩溃恢复安全，重试不会产生第二条 sent。
- 状态迁移必须写 history，便于回放和对账。
