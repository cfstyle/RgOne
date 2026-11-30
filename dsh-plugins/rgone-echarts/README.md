# RgOne ECharts Renderer

DeepSeek Harness 客户端图表插件。ECharts 和 Canvas 渲染器打入单文件，React 由已安装的 DSH 客户端提供。

## 离线构建

在 RgOne 的 `dsh-plugins/rgone-echarts` 目录运行：

```powershell
npm test
npm run pack:tgz
```

构建复用已安装的 `RgOne/frontend/node_modules` 中的 esbuild、ECharts 和 ZRender。产物位于 RgOne 的 `build/dsh-plugins/rgone-echarts-renderer-1.0.0.tgz`。打包期间依赖解析和 npm 打包都在本地完成。

## 安装与联调

1. 在 ACH 服务治理中发布 `echarts-viz` MCP ZIP，确认可发现 `build_echarts_chart` 和 `build_histogram`。
2. 在 RgOne「插件市场」选择「发布 / 投稿插件」，上传上述 `.tgz`。管理员在「DSH 插件市场治理 → 待审核队列」审核通过并发布到 Verdaccio。
3. DSH 连接 RgOne 的内网市场和名为 `rgone-hub` 的 MCP 服务。在 DSH 的「插件 → 发现」安装 `@rgone/echarts-renderer`，或复制市场生成的内网安装命令。
4. 在 DSH 会话中调用图表工具，例如「把 12、18、22、25、30 画成直方图」。展开工具结果，验证图形、悬浮提示、统计摘要、JSON 切换及 PNG 下载。少量数据的图表可能未声明缩放控件，验证缩放时可传入更多类目或启用缩放选项。
5. 在会话回复中输出一个闭合的 ```` ```echarts ```` 围栏，内容为纯 JSON ECharts option，即可验证 Markdown 通道。ACH 的 `ECHARTS_INCLUDE_MARKDOWN_BLOCK=true` 可让工具额外返回可直接引用的围栏副本。

客户端对接本机核对的 DSH `0.2.2-rc.3`。工具卡片使用 `tool.call.toolview`，处理 `rgone-hub` 的 wire 名和插件直连名。Markdown 使用 `conversation.chat.markdown.fence`。流式围栏及非法 JSON 使用 DSH 提供的源码视图。
