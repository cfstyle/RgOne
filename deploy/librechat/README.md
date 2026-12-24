# LibreChat 内网离线一步部署与联调说明

本目录提供零魔改 LibreChat 源码的内网离线部署模板，与 `RgOne`（OIDC Provider）及 `ai-capability-hub`（统一 MCP 网关）通过共享 Docker 网络 `rgone-shared-net` 互通。

## 1. 外网机一键导出全套离线包（单文件摆渡）

在外网可访问镜像仓库的机器上执行（默认导出 `linux/amd64` 全套 5 镜像 + `tiktoken` 离线缓存，约 1.8–2.0 GB）：

```bash
bash deploy/librechat/export-librechat-images.sh all linux/amd64
```

产出位于 `build/librechat-offline-all-amd64.tar.gz`（含 `sha256` 校验文件与内网一键导入脚本 `import.sh`）。

## 2. 内网机导入镜像与初始化目录

将离线包传到内网服务器 `/data/offline-images/` 后执行：

```bash
cd /data/offline-images
sha256sum -c librechat-offline-all-amd64.tar.gz.sha256
tar -xzf librechat-offline-all-amd64.tar.gz
bash librechat-offline-all-amd64/import.sh
```

`import.sh` 会自动完成 `docker load`、创建 `/data/librechat/{uploads,images,logs,mongodb,meili_data,pgdata,tiktoken_cache}` 并写入离线 `tiktoken` 编码缓存。

## 3. 开启 RgOne 轻量 OIDC Provider

在 `RgOne/.env` 中配置并重启 `backend`：

```env
OIDC_ENABLED=true
OIDC_ISSUER_URL=http://<RGONE_HOST>:<RGONE_PORT>/api/v1/oidc
OIDC_CLIENT_ID=librechat
OIDC_CLIENT_SECRET=<与 .env.librechat 一致的强随机密钥>
OIDC_REDIRECT_URIS=http://<LIBRECHAT_HOST>:3080/oauth/openid/callback
OIDC_ACCESS_TOKEN_EXPIRE_HOURS=12
OIDC_CODE_EXPIRE_SECONDS=60
```

验证 Discovery 与 JWKS：
- `curl http://<RGONE_HOST>:<RGONE_PORT>/api/v1/oidc/.well-known/openid-configuration`
- `curl http://<RGONE_HOST>:<RGONE_PORT>/api/v1/oidc/jwks`

> 注意：`RgOne` 与 `ACH` 的 `JWT_SECRET` / `HUB_RGONE_JWT_SECRET` 必须一致，确保 LibreChat 透传的 `access_token` 可被 `ACH` 原生零信任验签。

## 4. 配置并启动 LibreChat

```bash
cd deploy/librechat
cp .env.librechat.example .env.librechat
# 编辑 .env.librechat：
# - 填入 OIDC_ISSUER / OIDC_CLIENT_SECRET / MEILI_MASTER_KEY / NEW_API_* / ACH_MCP_URL
# - 注意：容器间通过 rgone-shared-net 直连 ACH 时，端口为容器内 8080（非宿主机映射的 8002），
#   即 ACH_MCP_URL=http://ai-capability-hub-hub-core-1:8080/mcp

# 方式 A：基础对话 + 全文检索（3 容器：librechat + mongodb + meilisearch）
docker compose -f compose.librechat.yaml --env-file .env.librechat up -d

# 方式 B：全套 5 容器一起启（额外启用文档向量 RAG：pgvector + rag_api）
# 需在 .env.librechat 中配置 RAG_API_URL=http://librechat-rag-api:8000 与内网 Embedding 参数
docker compose -f compose.librechat.yaml --env-file .env.librechat --profile rag up -d
```

## 5. 端到端验收步骤

1. 浏览器先登录 One 工作台（确保同源下发 `rgone_emp_session` Cookie）。
2. 访问 `http://<LIBRECHAT_HOST>:3080` → 点击「使用 One 工作台统一登录」。
3. 已登录员工应无感静默完成登录（未登录则自动跳回 One 工作台并自动弹出 OTP 登录框，登录后通过 `oidc_next` 跳回）。
4. 在对话中选择 `ach-hub` 工具（如 `daas-biz` 业务数据分析助手）发起查询：
   - 核验 `daas-biz` 按该员工真实工号与部门执行行级隔离；
   - 核验 `ACH` 审计日志中 `client_id` 显示为 `librechat`，且请求头已携带 `X-Hub-Conversation-Id`。
