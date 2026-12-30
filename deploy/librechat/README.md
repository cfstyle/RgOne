# OneChat（LibreChat）内网离线生产部署手册（零魔改镜像 + 一人一 Key 鉴权代理）

本目录用于在内网无公网服务器（如 `rwpt`，仅支持 `docker-compose` 命令）与 `RgOne`（OIDC Provider + `rgone-nginx-1:8089` 鉴权代理）及 `ai-capability-hub`（统一 MCP 网关）同机共网部署 OneChat，共享 Docker 网络 `rgone-shared-net`。

> **重要提醒**：`rwpt` 仅支持带连字符的 `docker-compose`（v5.0.0），请勿使用 `docker compose`。

---

## 0. 前置条件

1. `RgOne` 已升级到包含 OIDC Provider（含 `refresh_token`、`roles` 声明）及 `GET /api/v1/internal/resolve-sk` 的版本，且 `deploy/nginx.conf.template` 已启用 `8089` 内部鉴权代理。
2. `ai-capability-hub` 已升级到包含 `auth_resolvers` 的版本并运行健康。
3. 两者共享网络 `rgone-shared-net` 已存在，且 `RgOne/.env` 的 `JWT_SECRET` 与 `ai-capability-hub/.env` 的 `HUB_RGONE_JWT_SECRET` 一致。

---

## 1. 外网机打包全套离线镜像（仅首次或升级镜像时执行）

在外网可访问镜像仓库的 Linux 机器执行（导出 5 个镜像 + `tiktoken` 离线缓存，约 1.9 GB）：

```bash
bash deploy/librechat/export-librechat-images.sh all linux/amd64
```

产出 `build/librechat-offline-all-amd64.tar.gz`（内置 `import.sh`）。

---

## 2. 内网机导入镜像与初始化数据盘

```bash
mkdir -p /data/offline-images
mv librechat-offline-all-amd64.tar.gz /data/offline-images/
cd /data/offline-images
tar -xzf librechat-offline-all-amd64.tar.gz
bash librechat-offline-all-amd64/import.sh
```

---

## 3. 在 `RgOne` 开启 OIDC Provider 与内部代理密钥

在 `/home/projects/rgone/.env` 中追加（`<RWPT_IP>` 换成浏览器访问 One 工作台的真实内网 IP，**不要写 `127.0.0.1` 或容器名**）：

```env
OIDC_ENABLED=true
OIDC_ISSUER_URL=http://<RWPT_IP>:8001/api/v1/oidc
OIDC_CLIENT_ID=librechat
OIDC_CLIENT_SECRET=<用 openssl rand -hex 24 生成>
OIDC_REDIRECT_URIS=http://<RWPT_IP>:3080/oauth/openid/callback
OIDC_ACCESS_TOKEN_EXPIRE_HOURS=12
OIDC_CODE_EXPIRE_SECONDS=60
INTERNAL_PROXY_SECRET=<用 openssl rand -hex 32 生成>
```

执行 `bash install.sh app` 或重渲染 `nginx.conf` 并重启 `backend` 与 `nginx`（**切勿**在 `compose.yaml` 暴露 `8089` 到宿主机）。

上线前确认 Nginx 已编译 `auth_request` 模块：

```bash
docker exec rgone-nginx-1 nginx -V 2>&1 | grep auth_request
```

---

## 4. 上传部署文件并一键初始化 + 自检

将本目录以下文件上传到内网 `/home/projects/librechat/`：
- `compose.librechat.yaml`
- `librechat.yaml`
- `setup.sh`
- `assets/onechat-logo.svg`

执行一键初始化（无需再填写共享 `NEW_API_API_KEY`，大模型流量统一经 `http://rgone-nginx-1:8089/v1` 按个人 `sk-...` 转发）：

```bash
cd /home/projects/librechat
sed -i 's/\r$//' setup.sh
bash setup.sh
```

> **提示**：登录页与站内主 Logo 通过 `compose.librechat.yaml` 直接只读覆写 `/app/client/dist/assets/logo.svg:ro` 生效（无需重打镜像）；更新后需强刷浏览器清缓存。

如需单独复检配置：

```bash
bash setup.sh --check-only
```

---

## 5. 启动 OneChat

确认 `setup.sh` 输出 `FAIL=0` 后启动：

```bash
cd /home/projects/librechat

# 方式 A：基础 3 容器（librechat + mongodb + meilisearch，默认推荐）
docker-compose -f compose.librechat.yaml --env-file .env.librechat up -d

# 方式 B：全套 5 容器（额外启用长文档 RAG：pgvector + rag_api）
docker-compose -f compose.librechat.yaml --env-file .env.librechat --profile rag up -d
```

---

## 6. 端到端验收清单（P0 灰度）

1. **端口隔离与 `auth_request`**：宿主机 `curl -i http://127.0.0.1:8089/v1/models` 不可达；容器内无 Token 请求 `http://rgone-nginx-1:8089/v1/models` 返回 `401`。
2. **一人一 Key 与静默签发**：
   - 已有 Key 员工登录 OneChat 对话 → NewAPI 日志命中本人 `sk-...`；
   - 未领 Key 的在职白名单员工登录并首条对话 → 自动静默签发并落库 `UserToken`；
   - One 工作台禁用该 Key 后再次对话 → 立刻返回 `403`，不会自动复活。
3. **Issue `#13861` 回归**：分别验证普通对话、`modelSpecs` 默认预设、Agent 模式三条路径均正确替换 `{{LIBRECHAT_OPENID_ACCESS_TOKEN}}`。
4. **体验与品牌**：浏览器标题/登录页/页脚均为 **OneChat** + One Logo；聊天回复头动态显示真实模型名；默认预设自动绑定 **One 能力中心**（`ach`）；管理员账号（`roles` 含 `ADMIN`）自动拥有原生管理权限；`Projects` 菜单正常可用。
5. **收尾清理**：全部通过后，在 NewAPI 删除临时共享 Key `SYS_librechat_poc`。

---

## 7. 已知内网生产避坑记录

| 现象 | 根因 | 已固化的解法 |
| :--- | :--- | :--- |
| `[openidStrategy] only requests to HTTPS are allowed` | `openid-client` 默认拒绝 `http://` Discovery | `setup.sh` 自动提取 `openidStrategy.js` 并加 `execute: [client.allowInsecureRequests]` 只读挂回 |
| `Unable to verify authorization request state` | 生产模式 HTTP 下 `Secure` Cookie 被浏览器丢弃 | `.env.librechat` 固定 `SESSION_COOKIE_SECURE=false` |
| `[setOpenIDAuthTokens] No refresh token available` | `OPENID_REUSE_TOKENS=true` 强依赖 `/token` 返回 `refresh_token` | `RgOne` `oidc.py` / `oidc_service.py` 已补齐 `refresh_token` 签发与刷新 |
| `[MCP][ach] URL: [invalid URL]` | LibreChat 0.8.4+ 不再在 MCP `url` 展开 `${ENV_VAR}` | `librechat.yaml` 直接写字面量 URL |
| `Domain "http://ai-capability-hub-hub-core-1:8080" is not allowed` | LibreChat 1.3.x SSRF 拦截内网容器域名 | `librechat.yaml` 已配 `mcpSettings.allowedAddresses` |
| `Blocked redirect to private/reserved address: .../mcp/` | ACH `/mcp` 返回 307 跳 `/mcp/` 被 SSRF 拦 | `librechat.yaml` URL 固定带末尾斜杠 `/mcp/` |
| `mongo:7` 找不到镜像 | 离线包导出的是 `mongo:7.0` | `setup.sh` 固定写 `LIBRECHAT_MONGO_IMAGE=mongo:7.0` |
| 反复登录触发 5 分钟限流 | LibreChat 内存登录限流 | `docker restart librechat-librechat-1` 立即清零 |

---

## 8. LibreChat 版本升级指南

本部署方案坚持“零魔改镜像”，95% 的定制位于外部（`RgOne` OIDC、`rgone-nginx-1:8089`、`librechat.yaml`、`.env.librechat`），真正只读挂载覆写进 LibreChat 容器的**仅有 2 处**：

1. **`patches/openidStrategy.js`**：纯内网 HTTP OIDC 必需的 1 行补丁（`execute: [client.allowInsecureRequests]`）。**二期全站切换 HTTPS 后可直接移除该挂载与补丁文件。**
2. **`assets/onechat-logo.svg`**：只读覆写 `/app/client/dist/assets/logo.svg:ro` 替换原生 Logo。

### 升级步骤

1. **外网导出并内网导入新版镜像**：按第 1～2 节重新导出并执行 `import.sh`。
2. **自动重打 OIDC 补丁与自检**：
   ```bash
   cd /home/projects/librechat
   bash setup.sh
   ```
   `setup.sh` 会自动比对 `patches/.openidStrategy.image_id` 与新镜像 ID：发现镜像已更新时自动从新镜像重新提取并注入 `allowInsecureRequests`（若新版重构了 `openidStrategy.js` 导致匹配失败，脚本会立即报错终止，防止把旧版 JS 挂进新版容器）。
3. **核对配置兼容性**：
   - 对照新版 LibreChat Changelog 检查 `librechat.yaml` 的 `version`、`tokenConfig`、`modelSpecs`、`mcpSettings.allowedAddresses` 是否存在破坏性变更；
   - 确认新镜像内 `/app/client/dist/assets/logo.svg` 路径未变更；
   - 若新版已修复 Issue `#13861`（Agent 模式 OIDC header 占位符），可按需对开发者角色放开 `agents` 功能。
4. **重建容器并验收**：
   ```bash
   docker-compose -f compose.librechat.yaml --env-file .env.librechat up -d --force-recreate librechat
   ```
   完成后按第 6 节核心链路抽检一次即可。

---

## 9. 域名迁移、停用 RAG 与上传清理

### 9.1 一键切换 `one.rg` / `chat.rg` 域名

```bash
# 先只读预演（可选 --host-ip 生成容器内域名映射，--keep-legacy-ip 保留过渡期旧回调）
bash /home/projects/rgone/deploy/migrate-domain.sh --check \
  --rgone-url http://one.rg --onechat-url http://chat.rg \
  --host-ip 32.13.26.153 --keep-legacy-ip 32.13.26.153:3080

# 确认无误后执行备份与写入
bash /home/projects/rgone/deploy/migrate-domain.sh --apply \
  --rgone-url http://one.rg --onechat-url http://chat.rg \
  --host-ip 32.13.26.153 --keep-legacy-ip 32.13.26.153:3080
```

如生成了 `compose.extra-hosts.yaml`，启动 OneChat 时叠加 `-f compose.extra-hosts.yaml`：

```bash
docker-compose -f compose.librechat.yaml -f compose.extra-hosts.yaml --env-file .env.librechat up -d --force-recreate librechat
```

### 9.2 停用 `--profile rag`（释放约 1.5–2 GB 内存）

合规制度检索统一走 `policy-query` MCP 后，可一键注释 `RAG_API_URL` 并停删 `librechat-rag-api` / `librechat-vectordb`：

```bash
cd /home/projects/librechat
bash setup.sh --disable-rag
docker-compose -f compose.librechat.yaml --env-file .env.librechat up -d --force-recreate librechat
```

### 9.3 上传文件定期清理（默认保留 7 天）

`librechat.yaml` 已限制单对话最多 10 个文件、单文件 20 MB、总计 50 MB。可通过 `crontab` 每日清理旧上传与生成图片：

```bash
# 预演
bash /home/projects/librechat/cleanup-uploads.sh --dry-run

# 示例 crontab（每天凌晨 3:30 执行）
30 3 * * * LIBRECHAT_DATA_DIR=/data/librechat RETENTION_DAYS=7 bash /home/projects/librechat/cleanup-uploads.sh >> /var/log/onechat-cleanup.log 2>&1
```

---

## 10. 信贷管理部推广前核查清单

1. **只读一键体检与跨账号排查**：
   ```bash
   bash /home/projects/rgone/deploy/librechat/diagnose-rollout.sh --emp <第二测试工号>
   ```
   输出已自动脱敏（不含密钥/Token 原值），重点确认 `hub-core` 日志中第二账号未触发 Skill 的根因（默认模型 / 工具权限 / `SKILL.md` `description`）。
2. **核查共享 Skill 默认激活方式**：确认管理后台默认启用、`SKILL.md` `always-apply: true` 或 `DEPLOYMENT_SKILLS_DIR` 只读下发状态，保持 `interface.agents: false`。
3. **模型收敛为双模式（先预览再落盘）**：
   ```bash
   python3 /home/projects/rgone/deploy/librechat/converge-models.py \
     --config /home/projects/librechat/librechat.yaml --dry-run
   # 核对线上真实 3.8 / 3.6 模型 ID 无误后执行：
   python3 /home/projects/rgone/deploy/librechat/converge-models.py \
     --config /home/projects/librechat/librechat.yaml --apply
   docker-compose -f /home/projects/librechat/compose.librechat.yaml --env-file /home/projects/librechat/.env.librechat restart librechat
   ```
4. **真实押品 Excel 端到端实测**：使用信贷部样本测试「上传 → `office-doc` 解析 → 筛查 → 写回 → 下载」完整链路，对比 `专业模式（推荐）` 与 `轻量模式（更快）` 通过率、摸清安全行数红线，并在 `RgOne` 后台「系统监控」页观察宿主机与容器内存峰值。
