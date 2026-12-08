# 技术债清单

按 AGENTS.md：超出当前任务范围的重构不做，发现的债务记录在此。

| 编号 | 描述 | 影响 | 建议 |
|---|---|---|---|
| TD-001 | 未安装 Playwright 时真实浏览器路径不可用 | 仅影响真实采集/投递 | `pip install playwright && playwright install chromium` |
| TD-002 | Word COM 导出在 CI 环境不可用 | PDF 降级为 reportlab | 部署机安装 Office 或 LibreOffice |
| TD-003 | `alembic/versions/0001_initial.py` 使用 `metadata.create_all` | 迁移粒度粗 | 后续按表拆分版本 |
| TD-004 | `pil` 生成的图片简历无真实文本层 | 图片解析依赖视觉模型 | 真实扫描件样本补充 |
| TD-005 | Web 页面为最小工作台，未做移动端适配 | 移动端体验一般 | 后续加响应式布局 |
| TD-006 | 薪资动态 cmap 依赖调用方传入 | 新字体需要更新映射 | 建立字体样本回归集 |
| TD-007 | 评测 CLI 默认 executor 为离线自检 | 未接真实模型评测 | 增加真实模型执行器 |
