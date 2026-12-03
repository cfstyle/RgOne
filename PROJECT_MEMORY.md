# RgOne — 项目记忆与发布规范 (Project Memory)

## 1. DSH 插件改动强制升级版本号与重建规范

> **硬性约束**：凡修改 `dsh-plugins/<plugin>/` 下任意源码或配置，提交前**必须**完成以下四项动作，否则严禁提交：

1. **递增插件版本号**：更新 `dsh-plugins/<plugin>/package.json` 中的 `version` 字段（遵循语义化版本，如 `1.0.4 -> 1.0.5`）；
2. **补充真实变更日志**：在 `dsh-plugins/<plugin>/CHANGELOG.md` 顶部新增 `## v<新版本号> (YYYY-MM-DD)`，用简洁中文写明本次真实功能或修复变化（严禁使用“标准版本发布”等泛泛描述）；
3. **校验打包清单**：确保 `dsh-plugins/<plugin>/package.json` 的 `files` 字段包含 `CHANGELOG.md`，保证发布产物携带完整变更记录；
4. **重建并同步内置产物**：运行对应插件的构建/打包脚本同步 `builtin-plugins` 产物与清单，避免 `builtin_plugin_sync` 触发 `version_conflict` 或继续保留旧缓存。
