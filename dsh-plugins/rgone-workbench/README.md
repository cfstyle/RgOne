# RgOne 个人工作台

从 RgOne 插件市场安装并启用后，在 DeepSeek Harness 的会话输入区点击「工作台」。插件从 DSH 中配置的 RgOne 市场识别门户地址，并内嵌工作台登录、用量、MCP 和业务磁贴页面。无法确定唯一门户地址时，才显示地址设置。本地 Vite 门户可使用 `http://127.0.0.1:5173`。

提示词磁贴会把文本追加到当前会话草稿，由用户确认后发送。如果当前会话无法修改草稿，工作台会提供复制操作。

使用与当前客户端匹配的 RgOne 内网插件市场安装 `@rgone/workbench`。从仓库根目录运行 `node deploy/build-builtin-plugins.mjs build/builtin-plugins` 即可与其他白名单插件一起打包。
