# RgOne — AI 协作记忆与工程红线 (Project Memory)

> **定位**：本文档面向 AI（Gemini / Antigravity）与维护工程师，用于新窗口快速定位代码、核对跨仓契约和遵守发版红线；面向人的使用与部署文档见 `README.md` 与 `docs/`。  
> **前端硬规范入口**：凡改动 `frontend/` 下代码，**必须**同步遵循 [`frontend/AGENTS.md`](frontend/AGENTS.md)（禁用原生 `<select>` / `<input type="checkbox">`、强制 M3 token、禁止硬编码颜色、`AbortController` 防竞态、交付前跑 `npm run check`）。  
> **维护原则**：仅在模块边界、跨仓契约、打包/部署规则或工程债变化时更新；普通样式微调和小修不改本文档。临时执行计划统一放 `.ai-plans/YYYY-MM-DD-<主题>.md`（已加入 `.gitignore`）。

---

## 1. 核心入口地图（非全量清单）

> 以下仅列主要入口，改动前仍须直接检查目标目录完整文件，切勿假定未列出的文件不存在。

| 区域 | 关键路径 | 职责说明 |
| --- | --- | --- |
| **后端 API (`v1`)** | `backend/app/api/v1/` | `auth.py`（登录/内部员工信息接口）、`me.py`/`workbench.py`/`usage.py`（个人工作台与用量）、`market.py`/`guide.py`（插件市场与 `cordis.patch.yml`）、`shares.py`（`/s/{code}` 短链分享）、`articles.py`/`files.py`/`feedback.py`/`audit_logs.py`、`internal_mcp.py`（ACH 桥接）、`admin*.py`（后台治理、员工 OA 同步、分享/令牌管理） |
| **后端核心服务** | `backend/app/services/` | `auth_service.py`、`oa_user_sync_service.py`（OA 每日 07:30 同步）、`hub_client.py`（调用 ACH）、`new_api_client.py`（模型网关）、`log_sync.py`、`audit_service.py`、`builtin_plugin_sync.py`/`verdaccio_publisher.py`/`plugin_validator.py`/`patch_generator.py`、`share_service.py`/`share_meta_service.py`/`share_polish_service.py`/`share_cover_service.py`、`xiaomishu_service.py`、`init_db.py`（幂等建表与迁移） |
| **前端门户** | `frontend/src/views/portal/` | `PortalHomeView.vue`（首页）、`HomeGuideView.vue`（快速上手）、`CapabilitiesView.vue`（能力中心 MCP）、`PluginsMarketView.vue`（插件市场）、`EmbedWorkbenchView.vue`/`WorkspaceView.vue`（工作台）、`DownloadsView.vue`、`ArticlesView.vue`、`ShareSnapshotView.vue`（短链展示）、`ChangelogView.vue` |
| **前端管理后台** | `frontend/src/views/admin/` | `AdminDashboardView.vue`、`AdminEmployeesView.vue`（含 OA 手动同步）、`AdminMcpHubView.vue` + `mcp/`（**已合并原 `hub-admin` 全部 MCP 治理 UI**）、`AdminPluginsView.vue`、`AdminSharesView.vue`、`AdminTokensView.vue`、`AdminSettingsView.vue`、`AdminAuditLogsView.vue`、`AdminFilesView.vue`、`AdminArticlesView.vue`、`AdminFeedbackView.vue` |
| **布局与主题** | `frontend/src/layouts/PortalLayout.vue` | 基于 `my-vue3-m3-starter` Studio Minimal（`#1F1F1F`）Material 3 体系，100% 离线字体与样式，禁止外网 CDN |
| **内置 DSH 插件** | `dsh-plugins/builtin-plugins.json` | 2 个自研薄插件：`rgone-workbench`（`@rgone/workbench`，工作台与分享采集）+ `rgone-echarts`（`@rgone/echarts-renderer`，ECharts 渲染壳）；2 个精选第三方 npm 包：`dsh-context`、`@liustack/modlens` |
| **部署与打包** | `deploy/` | `export-images.sh`（支持 `app | all | python | nginx | verdaccio`，**无 `code` 模式**）、`install.sh`、`nginx.conf.template`、`build-builtin-plugins.mjs`/`build-builtin-plugins.sh`、`publish-app.sh`、`backup-sqlite.sh` |

---

## 2. 跨仓契约（RgOne ↔ AI Capability Hub）

- **网络与端口**：`compose.yaml` 定义两个网络——`rgone-net`（RgOne 内部 `nginx`/`backend`/`verdaccio` 通信）与 external `rgone-shared-net`（RgOne ↔ ACH 跨仓互通）；生产宿主机默认 `RgOne` = `8001`（可按 `docs/dual_port_guide.md` 叠加 `80` 端口）、`AI Capability Hub` = `8002`。
- **内部鉴权与员工上下文**：
  - 内部服务密钥：`CAPABILITY_HUB_INTERNAL_SECRET`（RgOne 侧）与 `HUB_INTERNAL_SERVICE_SECRET`（ACH 侧）保持一致。
  - `GET /api/v1/auth/internal/employees/{emp_no}` 供 ACH 查询员工组织画像并透传为 `X-Hub-User-Context`。
- **薄插件、厚服务契约（防 DSH 插件更新断层）**：
  - DSH 插件升级需要终端用户手动点击，**业务规则、数据编排与图表配置逻辑一律下沉到 ACH MCP 服务端或门户 Web**；`@rgone/echarts-renderer` 只做标准 ECharts JSON 渲染壳（协议 `rgone.echarts.v1`），`@rgone/workbench` 只做工作台嵌入与分享桥接。
  - 服务端协议新增字段必须向后兼容旧版 DSH 插件，避免强制全员升插件。
- **分享短链与封面优先级**：AI 分享短链（`share_service.py`）**优先读取 `RGONE_SHARE_PUBLIC_URL`**，仅留空时才回退 `RGONE_PUBLIC_URL`；`/s/{short_code}/cover.jpg` 由 `share_cover_service.py` 动态生成，供 ACH `xiaomishu` 卡片和 `rgone-portal` 使用。

---

## 3. 硬性发版、打包与部署规范

### 3.1 DSH 插件改动强制四步（缺一不可）
凡修改 `dsh-plugins/<plugin>/` 下任意源码或配置，提交前必须完成：
1. **递增语义化版本号**：更新 `dsh-plugins/<plugin>/package.json` 的 `version`；
2. **补充真实变更日志**：在 `dsh-plugins/<plugin>/CHANGELOG.md` 顶部新增 `## v<新版本号> (YYYY-MM-DD)`，写明真实变化（严禁占位描述）；
3. **校验打包清单**：确认 `package.json` 的 `files` 包含 `CHANGELOG.md`；
4. **验证产物同步**：确保 `deploy/build-builtin-plugins.mjs` 可正常打包。

### 3.2 内网部署路径与统一备份（严禁使用 `/opt/...`）
- **部署根目录**：RgOne `/home/projects/rgone`，ACH `/home/projects/ai-capability-hub`。
- **统一备份目录**：`/home/projects/backups/sqlite`（宿主机 `crontab` 每日 03:00 调用 `/home/projects/rgone/backup-sqlite.sh` 热备 `app.db` 与 `hub.db`）。
- **增量升级包上传目录**：`/home/projects/`。

### 3.3 镜像构建与 `nginx.conf.template` 增量更新
- **内置 DSH 插件自动构建**：`Dockerfile` 的 `dsh-plugins-build` 阶段在 `bash deploy/export-images.sh app` 时自动运行 `deploy/build-builtin-plugins.sh` 打入镜像 `/payload/builtin-plugins/`；本地 `build/builtin-plugins/` 仅作调试。
- **`nginx.conf.template` 特征标记联动**：`deploy/install.sh` 中 `upgrade_compose_and_nginx_if_legacy()` 靠特征标记决定是否升级模板（以保留现场 `# local configuration`）。若在 `nginx.conf.template` 新增关键指令，**必须同步在 `install.sh` 追加对应特征标记检查**。

---

## 4. 活跃工程债与已知注意点

1. **OA 同步响应码检查**：`backend/app/services/oa_user_sync_service.py` 当前校验 `code in (None, 0, "0")`，若内网 OA 接口返回 `200`/`"200"` 需放宽。
2. **CORS 白名单收敛（P2）**：`backend/app/main.py` 当前 `allow_origins=["*"]`（因走 `Authorization: Bearer` 风险受控），后续收敛为 `.env` 可配置的 `CORS_ORIGINS`。
3. **前端超大单文件拆分（防跨提交覆写）**：`CapabilitiesView.vue`、`HomeGuideView.vue`、`McpServersTab.vue`、`WorkbenchMcp.vue` 体量较大，大改时优先抽离 Composable 或子组件。
4. **前端脚手架残留清理（P3）**：`frontend/.agent/workflows/` 含脚手架模板残留，后续可统一清理。
