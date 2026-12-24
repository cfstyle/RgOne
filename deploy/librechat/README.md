# LibreChat Phase 1 内网 POC 部署与联调说明

本目录提供零魔改 LibreChat 源码的 Phase 1 内网 POC 部署模板，与 `RgOne`（OIDC Provider）及 `ai-capability-hub`（统一 MCP 网关）通过共享 Docker 网络 `rgone-shared-net` 互通。

## 1. 开启 RgOne 轻量 OIDC Provider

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

## 2. 配置并启动 LibreChat

```bash
cd deploy/librechat
cp .env.librechat.example .env.librechat
# 编辑 .env.librechat，填入内网离线镜像地址、密钥、OIDC_ISSUER、NEW_API_*、ACH_MCP_URL
mkdir -p data/uploads data/images data/logs data/mongodb
docker compose -f compose.librechat.yaml --env-file .env.librechat up -d
```

## 3. 端到端验收步骤

1. 浏览器先登录 One 工作台（确保同源下发 `rgone_emp_session` Cookie）。
2. 访问 `http://<LIBRECHAT_HOST>:3080` → 点击「使用 One 工作台统一登录」。
3. 已登录员工应无感静默完成登录（未登录则自动跳回 One 工作台 OTP 登录并在成功后通过 `oidc_next` 跳回）。
4. 在对话中选择 `ach-hub` 工具（如 `daas-biz` 业务数据分析助手）发起查询：
   - 核验 `daas-biz` 按该员工真实工号与部门执行行级隔离；
   - 核验 `ACH` 审计日志中 `client_id` 显示为 `librechat`，且请求头已携带 `X-Hub-Conversation-Id`。
