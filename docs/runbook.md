# JobPilot 运行手册（Runbook）

## 1. 启动失败排查顺序
1. `jobpilot doctor`：五项检查哪一项 FAIL。
2. `db_writable`：检查 `data/` 权限与 `db_url`。
3. `llm_key`：`provider=mock` 时无需密钥；真实模型需配置环境变量 `JOBPILOT_LLM__API_KEY`。
4. `chrome_9222`：Chrome 未以 `--remote-debugging-port=9222` 启动，或端口被占用。
5. `office`：无 Word/LibreOffice 时 PDF 会降级，报告 `fidelity=degraded`。

## 2. 投递未发出
- 查看 `deliveries` 状态与 `error_reason`；查看 `history` 的 `delivery_failed` 事件。
- 检查四道闸门：`risk_lock / rest_day / time_window / daily_quota`。
- `verify:missing`：DOM 未出现双匹配消息，需人工打开会话确认；不得直接重发。
- 幂等键冲突：查询 `deliveries.idem_key`，已 delivered 即视为成功。

## 3. 风控命中
- `risk_events` 出现 captcha/login_wall/rate_limit。
- `safety_state.locked_until` 为次日 00:00；当日不自动启动。
- 人工处理：在浏览器完成验证，再调用解锁（Web 或脚本 `unlock_platform`）。
- 严禁自动绕过验证码或模拟登录。

## 4. 看板数字异常
- 调用 `reconcile_dashboard()`；diff 非 0 时以 history 为准回放。
- 检查是否有绕过状态机直接改 `jobs.status` 的代码。

## 5. 模型输出 schema 失败
- `llm_calls.status=schema_error`，`raw_output` 保留原始输出。
- 按 `trace_id` 查看完整链路（`find_trace`）。
- 修复 prompt / schema 后必须跑对应评测组，未跑评测不得合并。

## 6. 告警分级
- P0：假 sent、重复发送、风险未停 → 立即停机并人工电话。
- P1：校验通过率跌破基线 → 15 分钟内处理。
- P2：成本/延迟偏离 → 次日处理。
