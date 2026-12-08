# S2 · 渲染内核

## 目标
同一份简历 JSON 稳定产出 DOCX + PDF；结构不被模板破坏，且 ATS 可读。

## 范围
- 模板 DSL：页面尺寸、四边距、单/双栏、字号阶梯、行距、配色、区块顺序。
- 三套模板：`classic-single`、`modern-double`、`fresh-grad`。
- 导出：Word COM（主）→ LibreOffice（降级）→ reportlab（显式标注保真度下降）。
- 五项几何校验：页数、每页行数、标题坐标、边距、字体白名单。
- 自动修正 ≤3 次（缩字号/行距），仍失败标 `needs_manual`，不静默放行。
- ATS 反解：文本可读、关键词命中率、乱码/PUA 检测、联系方式可识别。
- 渲染幂等：`render:{version_id}:{template_id}`，重复调用复用产物。
- 阻塞调用（Word COM/PDF 解析）全部进线程池。

## 需求
| 编号 | 需求 | 验收 |
|---|---|---|
| REQ-S2-01 | 10 次渲染逐页结构哈希一致 | `test_ten_renders_are_identical` |
| REQ-S2-02 | 五项几何校验 | 同上检查列表 |
| REQ-S2-03 | 三套模板可用 | 模板切换测试 |
| REQ-S2-04 | ATS 可读且关键词 ≥95% | `test_ats_no_garbled_and_keywords` |
| REQ-S2-05 | 换模板不丢数据 | `test_template_change_keeps_data` |
| REQ-S2-06 | 不阻塞事件循环 | `test_blocking_work_offloads_event_loop` |
| REQ-S2-07 | 预览与导出同源 | `test_preview_and_export_share_content` |
| REQ-S2-08 | 幂等复用产物 | `test_render_idempotency` |

## 接口
`render(spec, template_id, style, version_id, ...) -> RenderReport`；`render_preview(...)`；`verify_pdf(...)`；`ats_extract(...)`。

## 风险
- 字体缺失导致乱码：字体白名单 + 失败标记。
- 双栏在 Word 中可能溢出：几何校验自动缩字号，仍失败转人工。
