# ADR-0005 · LangGraph 编排与 checkpoint

- 状态：接受
- 日期：2026-12-03

## 背景
主流程是确定性 workflow，模拟面试是开放 loop，面试准备/评分/复盘可由多专员协作；同时需要跨天等待用户确认与改稿。

## 决策
- 统一用 LangGraph：
  - 主图：确定性 workflow（过滤→评分→改稿→确认→投递）。
  - 评分子图：并行 fan-out，写同一 key 必须配 reducer。
  - 模拟面试：loop + `interrupt` 收集回答。
  - 多 Agent：supervisor + handoff 卡。
- checkpoint 优先 SQLite；`thread_id = job_id`，跨天恢复用同一 thread。
- `interrupt` 之前的节点只读；副作用只在 resume 之后执行。

## 后果
- 用户确认是硬闸门，重执行不会重复发送。
- SQLite checkpointer 不可用时显式降级为内存并留日志（仅演示/测试）。
