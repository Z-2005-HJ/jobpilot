# S5 · 采集与浏览器底座

## 目标
在用户已登录的 Chrome 上低频、串行、可恢复地采集岗位；任何风控信号立即停机。

## 范围
- 只 `connect_over_cdp`，不代管账号密码，不自动登录。
- 页面操作统一「注入 JS → 返回 JSON」；业务层不持有 element handle。
- 多选择器打分 + 坐标兜底；结构未知时记录并停止。
- 薪资 PUA 解码：静态映射 → 动态 cmap → 失败标记（不得判为薪资不匹配）。
- 采集流水线：严格串行、可配间隔、200 条 0 重复、页码检查点断点续采。
- 风控检测：验证码 / 登录墙 / 频率限制需连续两次确认；命中 → 风险事件 + 锁到次日 00:00。
- 详情补全与 JD 快照。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S5-01 | 200 条 0 重复 | `test_200_records_no_duplicates` |
| REQ-S5-02 | 薪资三层解码 | `test_salary_decode_*` |
| REQ-S5-03 | 风控两次确认即停并加锁 | `test_risk_stops_and_locks` |
| REQ-S5-04 | 断点续采 | `test_resume_from_checkpoint` |
| REQ-S5-05 | 选择器兜底 | `test_locator_falls_back_to_coordinate` |
| REQ-S5-06 | 数据来源可追溯 | 采集写入 source/batch_id |
| REQ-S5-07 | fixture 回归 | `test_fixture_extractors` |

## 接口
`collect_batch(fetch_page, batch_id, keyword, city, ...)`；`FixturePage` / `PlaywrightPage`；`RiskDetector`；`decode_salary`；`locate`。

## 风险
- 页面改版：多选择器 + 坐标 + 未知结构停机；fixture 先行验证。
- 采集过快：默认串行，间隔可配，上限由外部配置约束。
