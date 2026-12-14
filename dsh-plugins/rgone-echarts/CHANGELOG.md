# 变更日志 (@rgone/echarts-renderer)

## v1.2.2 (2026-12-14)

- 优化图表卡片标题显示：当 `artifact.option.title`（对象或数组首项）已包含非空 `text` 且处于正常渲染视图时，顶部工具栏 `.rgone-chart-heading` 不再重复展示 `artifact.title`（仅保留图表类型徽标与右侧操作按钮），消除日常会话中的双标题问题；切换「查看 JSON」或渲染异常时自动恢复展示标题。

## v1.2.1 (2026-12-09)

- 修复点击「全屏 / 退出全屏」后图表白屏的问题：始终使用稳定的外层容器 `<div className={fullscreen ? 'rgone-chart-backdrop' : 'rgone-chart-wrap'}>` 包裹卡片，避免切换全屏时 React 卸载重建 `<section>` 与图表 DOM 导致原 canvas 丢失，并补充 `.rgone-chart-wrap` 样式及全屏切换后 `120ms` 延迟 `resize()` 兜底。

## v1.2.0 (2026-12-07)

- 在 `chart.mjs` 的 `attachChart` 控制对象中新增 `reset()` 与 `resize()` 方法，支持一键重置缩放/拖拽后的视图及外部容器尺寸变化后主动重绘。
- 在 `client.mjs` 工具栏新增「全屏 / 退出全屏」（支持 `Esc` 键及点击遮罩退出）和「重置视图」按钮；全屏模式采用固定定位遮罩层与自适应画布高度（`calc(100vh - 140px)`），并在切换全屏时自动触发 `resize()`，确保复杂图谱与股权树节点充分展开、导出 PNG 清晰完整。

## v1.1.0 (2026-12-07)

- 新增按需注册 ECharts 图表与组件：`GraphChart`、`TreeChart`、`TreemapChart`、`SunburstChart`、`SankeyChart`、`FunnelChart`、`GaugeChart`、`HeatmapChart` 及 `VisualMapComponent`，完整支持企业图谱、股权穿透树、桑基图、矩形树图、旭日图等关系与层级可视化。
- 在 `displayOption` 中增强 `graph` / `tree` / `sankey` 深色模式与交互护栏：自动补齐未显式设置的 `label.color`、`graph.edgeLabel.color` 为当前主题前景色 `colors.foreground`，并为 `graph` / `tree` 默认开启 `roam: true`（支持滚轮缩放与拖拽平移，同时保留用户显式 `roam: false` 与自定义颜色）。
- 在 `client.mjs` 中为包含 `graph`、`tree`、`sankey`、`treemap`、`sunburst` 系列的图表画布自动附加 `.rgone-chart-canvas--tall`（`clamp(460px, 56vh, 620px)`），避免复杂关系图被压缩。

## v1.0.5 (2026-12-03)

- 将 `CHANGELOG.md` 纳入插件发布包 `files` 清单，支持插件市场自动提取并展示真实版本变更说明。

## v1.0.4 (2026-12-03)

- 在 `displayOption` 中新增通用排版护栏：对直角坐标系图表强制开启 `grid.containLabel = true`，并依据 `title.subtext` 与 `yAxis.name` 兜底抬高 `grid.top` 下限，防止标题、副标题、轴名称撞字。
- 剥离冗余 `toolbox.feature.saveAsImage` 图标，并将饼图/环形图硬编码白色 `itemStyle.borderColor` 替换为当前主题背景色 `colors.background`。

## v1.0.3 (2026-12-03)

- 新增严格 JSON 围栏解析器 `parseJsonFenceChart(code, streaming)`，仅当载荷满足 `artifact_type === 'rgone.echarts.v1'` 或含合法 ECharts `series` 类型数组时渲染图表，普通 JSON 原样保留为代码块。
- 在 `client.mjs` 中额外注册 `conversation.chat.markdown.fence` 的 `json` 槽位（`@rgone/echarts-renderer/fence-json`），解决模型在对话正文输出 ```` ```json ```` 时不渲染图表的问题。

## v1.0.2 (2026-12-03)

- 修复聚合网关前缀（如 `mcp__rgone-hub__echarts-viz_build_echarts_chart`、`ai-capability-hub__` 等）与多格式包装载荷（纯 JSON 字符串、MCP `content` 数组、`structuredContent` 等）导致工具卡片未触发图表渲染的问题。
- 移除对 `phase === 'result'` 的强限制，改为优先基于 `artifact_type === 'rgone.echarts.v1'` 载荷内容触发渲染。
- 为 `.rgone-chart-canvas` 增加显式 `min-height: 360px` 与 0 宽高容器防护，挂载 `ResizeObserver` 与 `requestAnimationFrame` 在展开/排版完成后自动重绘。
- 当 ECharts 初始化或渲染异常时，在卡片内展示可读错误提示与可折叠原始 JSON 兜底视图。
