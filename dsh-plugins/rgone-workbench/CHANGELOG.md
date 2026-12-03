# 变更日志 (@rgone/workbench)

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
