# ADR-0003 · 渲染内核与 PDF 降级策略

- 状态：接受（冻结抽象）
- 日期：2026-12-03

## 背景
简历必须同时满足「Word 可编辑」「PDF 稳定」「ATS 可读」，且不同机器安装环境不同。

## 决策
- 模板以 DSL 描述（页面、边距、栅格、字号、行距、配色、块顺序）。
- 同源 JSON 生成 DOCX 与 PDF。
- PDF 导出顺序：Word COM → LibreOffice → reportlab。
- reportlab 路径标记 `fidelity=degraded`，不冒充 Word 原生导出。
- 五项几何校验 + 最多 3 次自动缩字号；仍失败标记 `needs_manual`。

## 后果
- 无 Office 也能产出可用 PDF，但视觉保真度下降且显式告知。
- ATS 检查独立于视觉，防止「看起来好但读不出」。
