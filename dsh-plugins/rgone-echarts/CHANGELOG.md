# 变更日志 (@rgone/echarts-renderer)

## v1.0.2 (2026-12-03)

- 修复聚合网关前缀（如 `mcp__rgone-hub__echarts-viz_build_echarts_chart`、`ai-capability-hub__` 等）与多格式包装载荷（纯 JSON 字符串、MCP `content` 数组、`structuredContent` 等）导致工具卡片未触发图表渲染的问题。
- 移除对 `phase === 'result'` 的强限制，改为优先基于 `artifact_type === 'rgone.echarts.v1'` 载荷内容触发渲染。
- 为 `.rgone-chart-canvas` 增加显式 `min-height: 360px` 与 0 宽高容器防护，挂载 `ResizeObserver` 与 `requestAnimationFrame` 在展开/排版完成后自动重绘。
- 当 ECharts 初始化或渲染异常时，在卡片内展示可读错误提示与可折叠原始 JSON 兜底视图。
