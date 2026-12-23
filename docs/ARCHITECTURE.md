# 行内大模型自助接入与案例门户 (RgOne Portal / One工作台) 架构设计方案

## 一、 系统定位与目标
RgOne（对外品牌「One工作台」）面向银行纯内网离线环境，作为员工接入 `DeepSeek Harness` 客户端、`new-api` 算力网关、**AI Capability Hub (ACH)** MCP 业务能力中心与私有 DSH 插件市场的统一门户与治理后台，解决以下核心问题：

1. **纯 API 模式下的细颗粒度用量分析**：在不直连 `new-api` 数据库的前提下，利用轻量增量缓存与本地 SQLite 毫秒级输出多维用量报表与部门排行。
2. **统一身份认证与权限治理**：员工通过「工号 + 小秘书 6 位动态验证码」登录（默认 90 天免登），管理员支持工号 OTP 登录与 `super_admin / operator / auditor` 三角色 RBAC，关键操作全量入 `audit_logs`。
3. **跨仓整合与薄插件架构**：合并原 `hub-admin` 的全部 MCP 治理 UI 至 `/admin/mcp-hub`，与 ACH 通过内网共享网络（`rgone-shared-net`）和内部服务密钥联动；DSH 客户端采用「薄插件、厚服务」模式，业务逻辑下沉服务端。
4. **100% 离线脱机运行**：严禁外网 CDN、Google Fonts 或外部图标库，前端基于 `my-vue3-m3-starter` Studio Minimal（`#1F1F1F`）Material 3 体系，所有依赖与字体完全本地化。

---

## 二、 核心架构图

```text
[ 员工终端 / 管理员浏览器 / DSH 内嵌工作台 ]
        │  (纯本地打包资源，Vue 3 + Material 3，Nginx 反向代理)
        ▼
[ FastAPI 异步服务端 (RgOne Backend) ] ──┬── [ SQLite (WAL 模式, ./data/app.db) ]
        │                                │     ├─ 身份与组织: employees / admin_users / verification_codes / auth_lockouts
        │                                │     ├─ 算力与用量: user_tokens / usage_logs_cache
        │                                │     ├─ 内容与协作: articles / shared_files / shared_snapshots / workbench_tiles / user_feedbacks
        │                                │     └─ 治理与插件: plugins / plugin_versions / audit_logs / system_settings
        │                                │
        │                                ├── [ 本地持久化目录 ./data/storage/ ] (downloads / images / plugins)
        │                                │
        ├──(rgone-net)───────────────────┼── [ 离线 Verdaccio 私有仓 (容器内 :4873) ] (托管内置与过审 DSH 插件 .tgz)
        │                                │
        ├──(rgone-shared-net)────────────┼── [ AI Capability Hub (容器内 :8080) ] (MCP 治理、工具审批、X-Hub-User-Context 画像)
        │                                │
        ├──(HTTP REST + Bearer)──────────┼── [ new-api 统一算力网关 ] (Key 生命周期与消费日志增量拉取)
        │                                │
        └──(HTTP REST)───────────────────┴── [ 行内小秘书推送接口 & OA 人员组织同步接口 ]
```

---

## 三、 数据库表设计规范 (SQLite + WAL)

表结构与增量字段迁移由 `backend/app/services/init_db.py` 幂等维护：

| 表名 | 作用说明 | 关键约束与设计 |
| :--- | :--- | :--- |
| `employees` | 员工白名单与组织画像 | `emp_no` 唯一索引；含姓名、部门、`dept_code`（9 位机构码索引）、`job_title`、`seclevel`、`is_active` 及 `hub_sync_status`（`synced / hub_revoke_pending / hub_restore_pending`）。 |
| `admin_users` | 后台管理员与 RBAC 角色 | `username` / `emp_no` 唯一索引；`role` 枚举 `super_admin / operator / auditor`；工号管理员 `password_hash` 为空串禁用密码登录，本地应急账号使用 bcrypt 哈希。 |
| `user_tokens` | 员工与网关 Token 映射 | `emp_no` 外键级联；`api_key_encrypted` 采用 `Fernet(APP_SECRET_KEY)` 对称加密。 |
| `usage_logs_cache` | 消费日志本地增量缓存 | `new_api_log_id` 唯一索引实现幂等去重；复合索引 `(emp_no, created_at)` 支持秒级聚合。 |
| `verification_codes` | 动态验证码多进程共享表 | 存加盐摘要 `SHA-256(APP_SECRET_KEY + emp_no + code)`，原子条件更新防并发重放。 |
| `auth_lockouts` | 防暴力枚举锁定表 | 记录连续错误次数与 `locked_until`，连续 5 次错误自动锁定 10 分钟。 |
| `plugins` / `plugin_versions` | DSH 插件市场与审核记录 | 维护插件元数据、`.tgz` SHA-256、`package.json` 快照、生命周期脚本检查与审核状态。 |
| `shared_snapshots` | AI 分析成果短链快照 | `short_code` 唯一索引；存结构化 Markdown/ECharts 载荷、`access_scope`（`intranet` / 登录可见）、有效期、撤销状态及浏览/点赞计数。 |
| `workbench_tiles` (+ `stars` / `usage_logs`) | 个人与公共业务磁贴 | 支持个人/公开业务入口磁贴、收藏去重与使用频次统计。 |
| `shared_files` | 资料与安装包管理 | 存储安全文件名与原始名映射，记录 SHA-256、版本号、下载计数与主推标记。 |
| `articles` | 案例实践文章库 | Markdown 存储，离线 XSS 净化，支持分类、标签、置顶与发布状态。 |
| `user_feedbacks` | 员工意见与需求反馈 | 记录提交员工、页面上下文 `page_context`、分类、处理状态与管理员备注。 |
| `audit_logs` | 全链路操作审计日志 | 记录 `actor_type / actor_id / actor_role / action / category / result / detail_json / ip / request_id`，覆盖认证、审批、安全、配置与内容变更。 |
| `system_settings` | 全局动态键值对 | 运行时热修改网关地址、加密 Service Token、小秘书与 OA 同步配置等。 |

---

## 四、 身份认证、RBAC 与 OA 组织同步架构

### 1. 员工门户唯一生产登录路径：「工号 + 小秘书 6 位动态验证码」
- **会话建立与 Key 申领解耦**：
  - 员工输入 8 位行内工号点击「获取验证码」，动态码由 `secrets` 安全生成，仅定向推送至该工号名下的小秘书客户端（`touser = emp_no`，60 秒冷却、5 分钟有效，连续输错 5 次锁定 10 分钟）；仅在显式开启 `XIAOMISHU_TEST_MODE=true` 时转发测试账号。
  - 验证通过后签发员工 JWT（`role: employee`，默认有效期 `JWT_EXPIRE_DAYS=90` 天），不阻断于算力网关连通性；若后台自动申领 API Key 失败，员工仍可进入门户并在当前会话内点击「重新申领」（`POST /api/v1/me/token/claim`）。
- **历史接口废弃**：`POST /api/v1/auth/emp/verify`（工号 + 姓名）已彻底关闭，统一返回 `HTTP 403 Forbidden`。

### 2. 管理员认证与三角色 RBAC
- **工号管理员（生产推荐）**：通过 `ADMIN_BOOTSTRAP_EMP_NOS` 启动引导或在后台授权绑定员工工号，统一通过小秘书 OTP 登录，禁用密码登录。每次请求均经 `is_admin_record_effective()` 实时校验 `AdminUser.is_active` 与对应 `Employee.is_active`，员工停用时管理权限立即失效。
- **本地应急账号（Break-Glass）**：`INIT_ADMIN_USERNAME` / `INIT_ADMIN_PASSWORD` 通过 bcrypt 校验，受 `ADMIN_PASSWORD_LOGIN_ENABLED` 开关控制，签发 24 小时管理员 JWT（`ADMIN_JWT_EXPIRE_HOURS=24`）。
- **角色分级**：
  - `super_admin`：全量治理权限（含系统配置、管理员授权与高危操作）；
  - `operator`：日常运营权限（员工、安装包、案例、插件/分享审核、MCP 运维）；
  - `auditor`：只读审计权限（看板统计、审计日志与 ACH 只读审计视图）。

### 3. OA 人员组织同步与内部画像接口
- **定时与手动同步**：`oa_user_sync_service.py` 每日北京时间 `07:30` 自动执行（亦支持后台 `POST /api/v1/admin/employees/sync-oa` 手动触发），按 `workcode -> emp_no` 仅更新白名单内员工的部门、`dept_code`、`job_title`、`seclevel` 与在职状态；离职停用时联动级联吊销，**绝不自动复职已停用账号**。
- **ACH 组织画像查询**：提供内部接口 `GET /api/v1/auth/internal/employees/{emp_no}`（校验 `CAPABILITY_HUB_INTERNAL_SECRET`），供 ACH 解析并向下游 MCP 服务透传 `X-Hub-User-Context`。

---

## 五、 跨仓能力整合、DSH 插件市场与 AI 分享体系

### 1. MCP 能力治理整合（RgOne ↔ AI Capability Hub）
- `AdminMcpHubView.vue`（`/admin/mcp-hub`）及 `hub_client.py` 承接 ACH 全部管理界面：服务注册/启停、环境变量管理、工具风险分级审批、个人凭据状态与部门/工具调用分析。
- 停用员工时联动通知 ACH 吊销其 MCP 长期凭据；若 ACH 暂时不可达，在 `employees.hub_sync_status` 标记 `hub_revoke_pending` 支持后台一键重试。

### 2. 离线 DSH 插件市场与「薄插件、厚服务」原则
- 内置离线 Verdaccio 私有仓与 `dsh-plugins/builtin-plugins.json`，自动同步 2 个自研薄插件（`@rgone/workbench`、`@rgone/echarts-renderer`）及 2 个精选第三方包（`dsh-context`、`@liustack/modlens`）。
- 坚持**薄插件、厚服务**：业务逻辑、数据脱敏与 ECharts 配置编译全部放在 ACH 服务端（如 `echarts-viz`）或门户 Web，客户端插件仅做渲染壳与工作台桥接，降低终端手动升级插件的断层风险。
- 员工投稿 `.tgz` 需经 `plugin_validator.py` 校验（含生命周期脚本检测）并由管理员审核通过后发布至 Verdaccio。

### 3. AI 分享短链、动态封面与润色流水线
- `share_service.py` 持久化结构化对话快照（含 Markdown 结论、交互式 ECharts 图表和 MCP 来源），生成 `/s/{short_code}` 短链。
- 短链基址**优先读取 `RGONE_SHARE_PUBLIC_URL`**，留空时回退 `RGONE_PUBLIC_URL`。
- `share_cover_service.py` 动态渲染 `/s/{short_code}/cover.jpg` 供企微小秘书卡片预览；`share_polish_service.py` 支持图文混排润色；前端 `shareExport.ts` 支持高清长图自适应导出。

---

## 六、 `NewApiClient` 网关适配与严格状态机

1. **请求鉴权与双重核验**：请求头携带 `Authorization: Bearer <NEW_API_ACCESS_TOKEN>` 与 `New-Api-User: <NEW_API_USER_ID>`，所有读写操作同时校验 HTTP 200 与 JSON `success`/`errcode`，失败立即抛错防止本地状态漂移。
2. **原子互斥与可恢复重置状态机**：
   - 进入 Key 重置前先通过原子 CAS 置为 `resetting`（并发请求返回 HTTP 409）；
   - 若旧 Key 已删而新 Key 签发失败，标记为 `pending_reset`（`new_api_token_id = None`），再次重置时自动跳过删旧步骤直接恢复；
   - 已被停用的员工或 Token 发起自助重置返回 HTTP 403。
3. **全功能 Mock 模式**：内置 `MOCK_NEW_API=true`，支持本地离线研发与自动化测试。

---

## 七、 日志增量同步与安全基线

- **单例互斥锁**：全行日志增量拉取基于 SQLite `system_settings` 原子互斥锁（120 秒超时接管），并发触发返回 HTTP 409；趋势聚合直接在 SQLite 层 `strftime` + `GROUP BY` 完成，O(1) 内存开销。
- **凭证落库加密与展示掩码**：员工 API Key 与网关访问令牌均经 `Fernet(APP_SECRET_KEY)` 加密落库；前台默认掩码展示并兼容内网 HTTP 剪贴板降级复制。
- **可信代理与审计防伪**：客户端 IP 仅信任 `TRUSTED_PROXY_IPS` 白名单内的反代转发头，防止伪造 `X-Forwarded-For` 绕过限流或污染审计日志；前端路由守卫拦截 `javascript:` / `data:` / `vbscript:` 伪协议重定向。
