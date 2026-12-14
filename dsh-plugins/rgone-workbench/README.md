# RgOne 个人工作台 (@rgone/workbench)

从 RgOne 插件市场安装并启用后，在 DeepSeek Harness 左侧导航栏点击「One工作台」图标即可在右侧主区域全屏打开工作台面板；同时在会话输入框左侧提供「磁贴」快捷入口，并在右侧边栏挂载独立 `mode=tiles` 业务磁贴面板。

## 核心特性

1. **自动发现门户与保活挂载**：从 DSH 中配置的 RgOne 插件市场索引（`/market/index.json`）自动识别门户地址，采用固定浮层保活 iframe（`frameCache`），切换会话或面板零重载延迟；仅在无法确定唯一门户地址或点击「手动设置地址」时显示地址配置表单（本地联调可使用 `http://127.0.0.1:5173`）。
2. **提示词磁贴一键插槽**：点击提示词磁贴时，工作台优先通过 `uiWorkspace.startSession` / 活动会话草稿将文本追加到对话并切回输入；若当前宿主会话无法直接写入草稿，则自动复制剪贴板并提供手动复制兜底。
3. **MCP 工具零重启热重载**：配合新版 `cordis.patch.yml` 中的 `@deepseek-ai/dsh-mcp-manager`（`id: mcp-manager`），在工作台开启或关闭 MCP 服务开关后，iframe 会向宿主派发 `RGONE_MCP_TOOLS_CHANGED`，由插件调用 `remote.mcpManager.restart('rgone-hub')` 触发工具列表热刷新并回传 `RGONE_MCP_TOOLS_SYNCED` 提示结果，下一轮对话直接生效。
4. **AI 分析成果一键图文分享**：在每条 AI 回复底部「复制」旁挂载「分享成果」按钮，`shareCollector.cjs` 自动采集提问、Markdown 结论、交互式 ECharts 图表及调用过的 MCP 服务，通过 `RGONE_SHARE_DRAFT` 传给工作台弹窗，一键生成 `/s/:code` 短链或导出 2 倍高清长图。

## 构建与打包

在仓库根目录执行以下命令即可连同其他白名单内置插件一并打包至 `build/builtin-plugins`：

```bash
node deploy/build-builtin-plugins.mjs build/builtin-plugins
```

在插件目录 `dsh-plugins/rgone-workbench/` 内可运行单元测试与本地构建：

```bash
npm test
npm run build
```
