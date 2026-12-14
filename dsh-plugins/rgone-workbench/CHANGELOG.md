# 变更日志 (@rgone/workbench)

## v1.0.23 (2026-12-14)

- 重构 `shareCollector.cjs` 的 `createChartRegistry()`，在精确指纹外新增归一化标题指纹与系列数据签名两层语义去重，彻底消除 `tool-call` 产出的 ECharts 与正文 ```` ```echarts ```` 代码块因字段精简/顺序差异导致的重复图表，并保留先注册工具图表的完整 `option` 与 `summary` 指标胶囊。

## v1.0.22 (2026-12-14)

- 修复多轮会话点击历史轮次「分享成果」串到最后一轮及单轮多步骤截断问题：`shareTrigger.cjs` 采集页面按钮序号 `buttonIndex` / `buttonCount`；`shareCollector.cjs` 新增 `buildOrderedTurns` 按 `location.turn` 或 `isUserRole` 完整切分轮次并按「ID/Turn 匹配 → 文本锚点 → DOM 按钮序号对齐 → 末轮兜底」4 级定位。
- 补齐 4 个多轮与多步骤场景自动化单测；联动修复前端 `shareExport.ts` 长图下载异步 `URL.revokeObjectURL`。

## v1.0.21 (2026-12-14)

- `shareCollector.cjs` 中 `extractAndStripChartsFromMarkdown` 提取内嵌图表后原地替换为 `[[RGONE_CHART:${chartId}]]` 占位标记，并与 `tool` / `tool-call` 产出的同款图表去重后复用同一 `id`，配合门户 `ShareRichContent.vue` 实现图文穿插还原。

## v1.0.20 (2026-12-14)

- 在 `shareCollector.cjs` 中新增 `SKIP_TEXT_KINDS` 与严格块类型过滤，彻底剔除 `context`（如 `Time sampled...`）、`system`、`thinking`、`reasoning` 与 `visibility: 'hidden'` 节点及思考块，仅保留可见助手回复的 `text` / `markdown` 正文。
- 优化 `buildSuggestedTitle` 优先级：当图表存在非泛称（非「交互式图表」）标题时优先作为默认分享标题，再依次回退至 Markdown 标题或用户提问。

## v1.0.19 (2026-12-14)

- 修复 `shareCollector.cjs` 对 DSH 实机节点结构（`kind: 'assistant-step'`、`blocks[].type: 'tool-call'`、`data.messageId`、`location.turn`、`visibility: 'hidden'` 占位节点）的识别与同轮采集逻辑，解决实机采集仍为空草稿的问题。
- 在 `client.cjs` 为内嵌工作台 iframe 追加 `sandbox="... allow-downloads"` 与 `allow="clipboard-write; clipboard-read"`，解除长图下载与剪贴板复制拦截。

## v1.0.18 (2026-12-14)

- 修复 `shareCollector.cjs` 在 DSH 真实 `ChatSnapshot` 结构下采集为空的问题：新增多路径 snapshot 规范化（`chatState` / `legacy` / `convState.views.get('chat')`）、`Map` + `order` 节点顺序读取、`kind`/`type`/`key`/`seq` 识别、`ChatNode` 常见嵌套包装层兼容，并在结果为空时仅输出字段名诊断日志。
- 修复 `shareTrigger.cjs` 点击「分享成果」无法切换主面板的问题：优先调用 `layout.selectPanel(pluginId)` 并修正回退链的 `this` 绑定；在 `client.cjs` 为 `conversation.chat.assistant-actions` 注册项补齐 `label: '分享成果'`。

## v1.0.17 (2026-12-14)

- 在对话回复操作栏（`conversation.chat.assistant-actions`）注册「分享成果」快捷按钮，通过 `shareCollector.cjs` 自动采集当前轮次的提问、Markdown 正文、ECharts 图表（兼容 `echarts-viz` 工具结果与 Markdown 代码块）及所用 MCP 服务清单。
- 新增 `RGONE_SHARE_DRAFT` / `RGONE_WORKBENCH_READY` 冷启动握手协议与 `shareTrigger.cjs`：点击分享自动打开 `One工作台` 并投递结构化草稿，支持在工作台生成行内短链、导出 2 倍高清长图并在「分享」Tab 统一管理历史短链。

## v1.0.16 (2026-12-14)

- 支持与宿主 `@deepseek-ai/dsh-mcp-manager` 联动零重启热重载 MCP 工具列表：个人工作台在切换服务开关后向宿主派发 `RGONE_MCP_TOOLS_CHANGED`，并监听宿主回传的 `RGONE_MCP_TOOLS_SYNCED` 提示自动刷新结果。
- 同步保留并增强「+N 新功能」未授权工具提示角标、原地预选申请流与明确错误提示。

## v1.0.15 (2026-12-03)

- 将 `CHANGELOG.md` 纳入插件发布包 `files` 清单，支持插件市场自动提取并展示真实版本变更说明。

## v1.0.14 (2026-12-03)

- 新增独立包装组件 `MainWorkbenchPanel` 与 `TilesWorkbenchPanel`，在 `main` 与 `sidebar.right.pane.tab` 槽位硬锁定 `mode`（`''` vs `'tiles'`），防止右侧业务磁贴栏串成完整工作台。
- 加强 `ensureEmbedRoute()` 路由与查询参数校验：除 `pathname` 外同时比对 `mode` 参数，丢失 `?mode=tiles` 时自动强拉回目标地址。
- 在 `notifyWorkbenchActivated` 激活消息中附带 `mode` 字段，配合前端 `App.vue` 兜底恢复 `mode=tiles`。

## v1.0.13 (2026-12-03)

- 修复侧边栏磁贴面板展开动画期间初始 `0x0` 布局导致的概率白屏问题：新增 `frameVisible` 状态与 `50ms / 150ms / 350ms / 600ms` 阶梯校准，并监听 `transitionend` / `animationend` 事件自动对齐。
- 优化常驻保活页面统计数据不更新问题：宿主窗口激活、可见或切回工作台面板时向内嵌 iframe 派发 `rgone:workbench:activated` 激活事件以触发静默刷新。
- 新增同源防偏航兜底 `ensureEmbedRoute()`：当嵌入态 iframe 偏离 `/embed/workbench` 且面板重新激活时自动拉回目标工作台地址。
