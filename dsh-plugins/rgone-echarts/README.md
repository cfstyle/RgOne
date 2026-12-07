# RgOne ECharts Renderer

DeepSeek Harness 客户端图表插件。ECharts 和 Canvas 渲染器打入单文件，React 由已安装的 DSH 客户端提供。

支持柱状图、折线图、饼图、散点图、雷达图，以及企业图谱（Graph）、股权穿透树（Tree）、矩形树图（Treemap）、旭日图（Sunburst）、桑基图（Sankey）、漏斗图（Funnel）、仪表盘（Gauge）、热力图（Heatmap + VisualMap）等；针对关系/层级图表内置深色模式标签适配、默认缩放平移（`roam: true`）及加高画布容器。

## 离线构建

在 RgOne 的 `dsh-plugins/rgone-echarts` 目录运行：

```powershell
npm test
npm run pack:tgz
```

构建复用已安装的 `RgOne/frontend/node_modules` 中的 esbuild、ECharts 和 ZRender。产物位于 RgOne 的 `build/dsh-plugins/`，文件名中的版本来自 `package.json`。打包期间依赖解析和 npm 打包都在本地完成。

## 安装与联调

1. 在 RgOne 管理后台确认 `echarts-viz` MCP 已上线并可发现 `build_echarts_chart` 和 `build_histogram`。未部署内置服务时，可在服务治理中发布 `echarts-viz` 的 MCP ZIP。
2. 启用内置插件同步的部署会按白名单发布 `@rgone/echarts-renderer`。手动发布时，可在 RgOne「插件市场」上传 `.tgz`，由管理员审核并发布到 Verdaccio。
3. 合并 RgOne 的个人 `cordis.patch.yml`，重启 DSH。在「插件 → 发现」搜索并安装 `@rgone/echarts-renderer`，同时确认 `rgone-hub` 的图表工具已注册。
4. 可先在 RgOne「在线调试」调用图表工具，校验返回数据，无需使用模型额度。若需验证 DSH 对话中的工具卡片，可发送「把 12、18、22、25、30 画成直方图」，再展开结果检查图形、统计摘要、JSON 切换及 PNG 下载。少量数据的图表可能没有缩放控件。
5. 在会话回复中输出一个闭合的 ```` ```echarts ```` 围栏，内容为纯 JSON ECharts option，即可验证 Markdown 通道。ACH 的 `ECHARTS_INCLUDE_MARKDOWN_BLOCK=true` 可让工具额外返回可直接引用的围栏副本。

客户端对接本机核对的 DSH `0.2.2-rc.3`。工具卡片使用 `tool.call.toolview`，处理 `rgone-hub` 的 wire 名和插件直连名。Markdown 使用 `conversation.chat.markdown.fence`。流式围栏及非法 JSON 使用 DSH 提供的源码视图。
