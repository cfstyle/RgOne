# 行内大模型自助接入与案例门户 (RgOne + AI Capability Hub) 部署与运维手册

本文档为离线整合版生产部署与运维的**唯一权威手册**（覆盖 `RgOne` 门户 + `Verdaccio` 离线插件仓 + `AI Capability Hub` 统一 MCP 网关）。

---

## 一、联网构建机离线打包

### 1. 离线镜像清单

- **RgOne（4 镜像）**

| 组件 | 默认镜像引用 | 用途说明 |
| --- | --- | --- |
| Python 运行时 | `python:3.11-slim-bookworm` | `RgOne` 后端运行环境 |
| Nginx 网关 | `nginx:1.28-alpine` | 统一入口（`/`、`/api/`、`/mcp`、`/mcp-api/`、`/npm/`、`/market/`） |
| Verdaccio 私有仓 | `verdaccio/verdaccio:5` | 离线 npm 插件市场仓库 |
| RgOne 应用载荷 | `rgone-app:latest` | 后端源码、Python 依赖、前端 `dist` 与 4 大内置插件 `.tgz` |

- **AI Capability Hub（2 镜像）**

| 组件 | 默认镜像引用 | 用途说明 |
| --- | --- | --- |
| 共享 Python 底座 | `mcp-runner:latest` | 预装 FastMCP / 数据分析等公共依赖 |
| Hub Core 网关 | `ai-capability-hub-hub-core:latest` | MCP 聚合网关、治理中间件、权限审批与 9 大内置 MCP |

### 2. 导出离线部署包

```bash
# 1) 打包 RgOne 全量离线包 -> build/rgone-offline-amd64.tar.gz (+ .sha256)
cd /path/to/RgOne
RGONE_USE_LOCAL_BASE_IMAGES=1 \
RGONE_PIP_INDEX_URL=https://mirrors.cloud.tencent.com/pypi/simple \
RGONE_NPM_REGISTRY=https://registry.npmmirror.com \
  bash deploy/export-images.sh all linux/amd64
# 日常增量仅更新应用载荷时使用：bash deploy/export-images.sh app linux/amd64

# 2) 打包 AI Capability Hub 单文件离线包 -> build/ach-offline-amd64.tar.gz (+ .sha256)
cd /path/to/ai-capability-hub
APT_MIRROR=http://mirrors.tencent.com \
PIP_INDEX_URL=https://mirrors.cloud.tencent.com/pypi/simple \
  bash scripts/export-offline.sh linux/amd64
```

> 离线包已内置 `install.sh`、`backup-sqlite.sh`、Compose/Nginx/Verdaccio 配置、清理后的 `services/` 与 `SHA256SUMS`。跨架构构建需 Docker Buildx 支持 `linux/arm64`。

---

## 二、内网生产升级与双仓首次联动部署

默认部署根目录统一为 `/home/projects`（即 `/home/projects/rgone` 与 `/home/projects/ai-capability-hub`）。请严格按以下 **4 步顺序**操作：

### 1. 备份 `data/` 与 `.env`

- **严禁执行 `docker compose down -v`**，避免清空已发布的 `app-release` 卷或持久化目录。
- **严禁修改现有密钥**：必须保留原 `RgOne/.env` 的 `APP_SECRET_KEY`（否则已有 API Key 密文无法解密）及 `ai-capability-hub/.env` 的 `HUB_CREDENTIAL_ENCRYPTION_KEY`（否则已托管的下游业务凭据无法解密）。
- 若宿主机已有旧版运行实例，升级前先执行 WAL 安全在线热备与目录快照：

```bash
mkdir -p /home/projects/backups/sqlite
RGONE_DB=/home/projects/rgone/data/app.db \
HUB_DB=/home/projects/ai-capability-hub/data/hub.db \
BACKUP_DIR=/home/projects/backups/sqlite \
  bash /home/projects/rgone/backup-sqlite.sh

# 额外完整备份旧版 data/ 与 .env
tar -czf /home/projects/backups/rgone-pre-upgrade-$(date +%Y%m%d_%H%M%S).tar.gz \
  -C /home/projects/rgone data .env
```

### 2. 解压离线包至 `/home/projects`

将 `rgone-offline-amd64.tar.gz` 与 `ach-offline-amd64.tar.gz` 上传至目标内网服务器（如 `/home/projects/`）后解压：

```bash
mkdir -p /home/projects
tar --no-same-owner -xzf /home/projects/rgone-offline-amd64.tar.gz -C /home/projects
tar --no-same-owner -xzf /home/projects/ach-offline-amd64.tar.gz -C /home/projects
```

解压后生成 `/home/projects/rgone/` 与 `/home/projects/ai-capability-hub/`。

### 3. 核对双仓 `.env` 与密钥口诀

#### 3.1 `RgOne/.env`（`/home/projects/rgone/.env`）

首次部署可先执行 `cp incoming/app/.env.docker.example .env`（或直接运行 `sh install.sh` 由脚本引导生成基础 `.env` 后再补齐联动项）；老环境升级则**保留原 `APP_SECRET_KEY`、`JWT_SECRET`、`INIT_ADMIN_*`、`NEW_API_*`、`XIAOMISHU_*`、`APP_ENV`、`RGONE_PORT`**，新增/核对以下变量：

| 变量名 | 填写要求 | 示例 / 说明 |
| --- | --- | --- |
| `JWT_ISSUER` | 固定填 `rgone` | `JWT_ISSUER=rgone` |
| `JWT_EXPIRE_DAYS` | 设 `90`（员工 90 天免登，管理员保持 24 小时） | `JWT_EXPIRE_DAYS=90` |
| `RGONE_PUBLIC_URL` | 客户端可达的门户地址（**严禁填 `127.0.0.1`**） | `RGONE_PUBLIC_URL=http://10.20.30.40:8001` |
| `RGONE_SHARE_PUBLIC_URL` | 可选：分享短链与二维码专用对外基址 | 留空时回退 `RGONE_PUBLIC_URL` |
| `TRUSTED_PROXY_IPS` | 可选：可信反代来源（IP/CIDR，逗号分隔） | 默认 `127.0.0.1,::1,172.16.0.0/12` |
| `CAPABILITY_HUB_BASE_URL` | 固定填同网络内部地址 | `CAPABILITY_HUB_BASE_URL=http://hub-core:8080` |
| `CAPABILITY_HUB_INTERNAL_SECRET` | 32 位以上随机密钥 | 须与 Hub 侧 `HUB_INTERNAL_SERVICE_SECRET` 一致 |
| `VERDACCIO_URL` | 固定填内部仓库地址 | `VERDACCIO_URL=http://verdaccio:4873` |
| `AUTO_SYNC_BUILTIN_PLUGINS` | 固定填 `true` | 启动自动同步 4 大内置插件 |
| `VERDACCIO_AUTH_USERNAME` | **管理员自定机机发布账号** | `VERDACCIO_AUTH_USERNAME=rgone-publisher` |
| `VERDACCIO_AUTH_PASSWORD` | **管理员自定机机发布密码** | 脚本自动用容器 `bcrypt` 写入 `htpasswd` |
| `PLUGIN_REVIEWER_EMP_NOS` | 案例/插件审核员工号（逗号分隔） | `PLUGIN_REVIEWER_EMP_NOS=06700956,06701099` |
| `RGONE_VERDACCIO_IMAGE` | 指定离线 Verdaccio 镜像 | `RGONE_VERDACCIO_IMAGE=verdaccio/verdaccio:5` |

> **白话说明**：`VERDACCIO_AUTH_USERNAME` / `VERDACCIO_AUTH_PASSWORD` 是 **RgOne 后端**把内置或过审插件推送到 Verdaccio 私有仓时使用的**机机账号**；管理员在 `.env` 自定义即可，`install.sh` 会自动写入 `data/verdaccio/storage/htpasswd` 并修正 `10001:10001` 权限。**员工在 DSH 客户端下载、安装插件全程免密。**

#### 3.2 `ai-capability-hub/.env`（`/home/projects/ai-capability-hub/.env`）

首次部署先执行 `cp .env.example .env`，必填以下生产配置：

```ini
HUB_ENV=production
HUB_PORT=8080
HUB_PUBLIC_MCP_URL=http://10.20.30.40:8001/mcp
HUB_RGONE_JWT_SECRET=<与 RgOne/.env 的 JWT_SECRET 完全一致>
HUB_RGONE_JWT_ISSUER=rgone
HUB_MCP_JWT_SECRET=<独立生成的 32 位以上随机密钥，严禁与 HUB_RGONE_JWT_SECRET 相同>
HUB_INTERNAL_SERVICE_SECRET=<与 RgOne/.env 的 CAPABILITY_HUB_INTERNAL_SECRET 完全一致>
HUB_CREDENTIAL_ENCRYPTION_KEY=<已有则保留原值；首次部署独立生成 Fernet 或强随机密钥>
HUB_AUTO_SYNC_BUILTIN_SERVICES=true
```

> [!CAUTION]
> **双仓密钥防错口诀：3 对必须完全一致 + 1 对必须不同**
> 1. `ai-capability-hub/.env` 的 `HUB_RGONE_JWT_SECRET` **===** `RgOne/.env` 的 `JWT_SECRET`
> 2. `ai-capability-hub/.env` 的 `HUB_INTERNAL_SERVICE_SECRET` **===** `RgOne/.env` 的 `CAPABILITY_HUB_INTERNAL_SECRET`
> 3. `ai-capability-hub/.env` 的 `HUB_RGONE_JWT_ISSUER` **===** `RgOne/.env` 的 `JWT_ISSUER`（默认 `rgone`）
> - **1 对必须不同**：`HUB_MCP_JWT_SECRET` **!=** `HUB_RGONE_JWT_SECRET`（长期 MCP 凭证与门户登录态签名密钥必须隔离）

### 4. 先 `rgone` 后 `ai-capability-hub` 执行 `sh install.sh`

```bash
# 第一步：启动/升级 RgOne（自动创建内部 rgone-net 与跨仓 rgone-shared-net、备份并升级旧 compose.yaml/nginx.conf、初始化 10001 权限与 htpasswd、探测 / /health /market/index.json 返回 200）
cd /home/projects/rgone && sh install.sh

# 第二步：启动 AI Capability Hub（校验 .env 与跨仓 rgone-shared-net、加载 images.tar、创建 ./data 与 ./logs、离线 --no-build 拉起并探测 /healthz 返回 200）
cd /home/projects/ai-capability-hub && sh install.sh
```

> 默认生产宿主机端口建议通过 `RGONE_PORT=8001` 指定（避免占用 8000）；如需在保留 `8001` 的同时开启 `80` 端口配内网域名，见 [双端口与内网域名接入指南](dual_port_guide.md)。部署完成后，管理员登录 RgOne 后台配置真实 `NEW_API_*` 与 `XIAOMISHU_*`（或在 `.env` 中配置并重建），即可开放员工使用。

---

## 三、日常 `install.sh app` 升级回滚与每日 `crontab` 热备

### 1. 日常应用增量升级与回滚

将联网机导出的 `rgone-app-amd64.tar.gz` 放在 `/home/projects/`（即 `rgone/` 同级目录）后执行：

```bash
sh /home/projects/rgone/install.sh app
# 或显式指定版本包路径（回滚时传入上一版 rgone-app-*.tar.gz 即可）
sh /home/projects/rgone/install.sh app /home/projects/rgone-app-amd64.tar.gz
```

该命令保留已有 `.env`、`data/`、`compose.yaml`、`nginx.conf` 与通用镜像，仅校验更新 `rgone-app:latest`、原子切换前端/插件载荷、重启后端并验证 `/`、`/health`、`/market/index.json` 返回 200。

### 2. 每日凌晨 3:00 在线热备（`crontab`）

`backup-sqlite.sh` 基于 Python 标准库 `sqlite3.Connection.backup()` 实现，无需停服或宿主机安装 `sqlite3` CLI，WAL 模式下安全热备并自动清理超过 30 天的旧备份。执行 `crontab -e` 添加：

```cron
0 3 * * * RGONE_DB=/home/projects/rgone/data/app.db HUB_DB=/home/projects/ai-capability-hub/data/hub.db BACKUP_DIR=/home/projects/backups/sqlite /bin/bash /home/projects/rgone/backup-sqlite.sh >> /var/log/rgone-sqlite-backup.log 2>&1
```

### 3. 宿主机轻量系统监控（90 天留存 + 可选小秘书告警）

`collect-system-metrics.py` 基于纯 Python 标准库实现，每次采集后即退出（**零常驻内存**），自动写入独立 SQLite（`data/monitor/metrics.db`，`DELETE` 日志模式，自动保留最近 90 天数据，带文件锁防并发重入），由 RgOne 后台「系统监控」页面只读展示宿主机 CPU/内存/负载/磁盘及各 Docker 容器资源趋势。

1. **可选：开启阈值告警推送**（不配不影响本地采集与后台图表，仅跳过小秘书推送；告警接收人默认读取 `MCP_PERMISSION_REVIEWERS`）：
   ```bash
   cd /home/projects/rgone
   echo "RGONE_NOTIFY_API_KEY=$(openssl rand -hex 24)" >> .env
   docker-compose up -d --force-recreate backend
   ```
   > `RGONE_NOTIFY_API_KEY` 为宿主机采集脚本调用 `POST /api/v1/internal/system-alert` 时的自签内部鉴权密钥，本地随机生成即可。

2. **一键安装定时任务并验证落库**（幂等，可重复执行）：
   ```bash
   cd /home/projects/rgone
   bash install-monitor-cron.sh
   ```
   该脚本会依次完成：
   - 创建 `data/monitor`（`0755`，确保 `backend` 容器 UID `10001` 只读可读）并赋予 `collect-system-metrics.py` 执行权限；
   - 写入 `/etc/cron.d/rgone-system-monitor`（每 1 分钟采集一次，日志输出至 `/var/log/rgone-monitor.log`）；
   - 立即试跑一次并校验 `data/monitor/metrics.db` 生成且权限为 `0644`。

3. **停用 / 卸载**：
   ```bash
   rm -f /etc/cron.d/rgone-system-monitor
   ```

---

## 四、上线后 10 项端到端验收清单

1. **90 天免登**：使用员工工号 + 小秘书验证码登录门户，解析签发 JWT 确认 `iss=rgone` 且 `exp - iat = 90 天`（管理员仍为 24 小时）。
2. **四合一 `cordis.patch.yml` 无 `127.0.0.1`**：在门户下载客户端补丁 `cordis.patch.yml`，确认插件市场 `index.json`、`/npm` 与 `mcp-manager`（`@deepseek-ai/dsh-mcp-manager`）下 `config.servers.rgone-hub`（`transport: streamable-http`）的 `url` 均为对外可达地址，无 `127.0.0.1`。
3. **4 大内置插件落库与离线安装**：先用下方 `curl` 确认 4 个内置插件已发布到市场索引与 Verdaccio，再在 DSH 客户端纯离线安装启用：
   ```bash
   RGONE_URL="http://10.20.30.40:8001"
   for pkg in "@rgone/workbench" "@rgone/echarts-renderer" "dsh-context" "@liustack/modlens"; do
     encoded="$(printf '%s' "$pkg" | sed 's|/|%2F|g')"
     curl -fsS "${RGONE_URL%/}/market/index.json" | grep -F "\"$pkg\"" &&
     curl -fsS "${RGONE_URL%/}/api/v1/market/plugins?q=${encoded}" | grep -F "$pkg" &&
     curl -fsS "${RGONE_URL%/}/npm/${encoded}" | grep -F '"dist-tags"' || exit 1
   done
   ```
4. **`One工作台` 0ms 真保活与右侧边栏全屏**：打开 `One工作台` 插件，切换会话或面板无白屏重载延迟，右侧边栏与全屏切换交互正常。
5. **20 条磁贴与用户反馈闭环**：工作台 20 条快捷磁贴展示完整，员工提交问题反馈后管理员后台可见并可完成状态流转闭环。
6. **9 个内置 MCP 就绪**：管理端与 Capability Hub 确认 `xiaomishu`、`echarts-viz`、`db-query`、`daas-query`、`daas-hr`、`rgone-portal`、`ruyicha`、`ticm-query`、`policy-query` 全部自动注册且可编辑运行配置。
7. **查数画图联动**：在 DSH 对话中调用 `db-query`（或 `daas-query`）取数，并联动 `echarts-viz` / `@rgone/echarts-renderer` 正常渲染交互式图表。
8. **对话投稿案例广场审核**：员工从对话一键投稿案例，使用 `PLUGIN_REVIEWER_EMP_NOS` 中配置的审核员账号在后台过审后，案例广场正常展示该案例。
9. **停用员工 401 即时吊销**：在 RgOne 后台停用测试员工账号，其持有的门户会话及 DSH 内 `rgone-hub` MCP 调用立即返回 `401 Unauthorized`。
10. **热备脚本与定时任务试跑**：手动执行一次 `bash /home/projects/rgone/backup-sqlite.sh`，确认 `/home/projects/backups/sqlite/` 成功产出 `rgone-app-*.db` 与 `hub-*.db`。
11. **AI 分析成果分享与长图导出**：在 DSH 对话回复下点击「分享成果」唤起工作台分享弹窗，确认可成功生成 `/s/{code}` 短链、导出 2 倍高清长图 PNG，在未登录浏览器打开行内免登短链能正常交互渲染图表并点赞，在「工作台 → 分享」Tab 可完成编辑、撤销与删除。
12. **宿主机轻量系统监控**：执行 `bash /home/projects/rgone/install-monitor-cron.sh` 确认 `data/monitor/metrics.db` 生成，进入管理后台「系统监控」页面确认宿主机 CPU/内存/磁盘与容器资源曲线正常展示。

---

## 附录：本地开发测试命令

```bash
conda activate py311
cd /path/to/RgOne && python -m pytest backend/tests -q
bash deploy/tests/test-offline-install.sh
cd /path/to/RgOne/frontend && npm run check && npm run build
cd /path/to/ai-capability-hub/hub-core && python -m pytest tests -q
```
