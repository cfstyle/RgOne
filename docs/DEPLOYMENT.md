# 行内大模型自助接入与案例门户 (RgOne Portal) 部署与运行手册

## Docker 隔离内网部署

### 1. 在联网服务器打包

| 镜像 | 默认镜像引用 | 内容 |
| --- | --- | --- |
| Python | `python:3.11-slim-bookworm` | 通用 Python 3.11 运行时 |
| Nginx | `nginx:1.28-alpine` | 通用 Nginx |
| RgOne | `rgone-app:latest` | 后端源码、Python 依赖和编译好的前端 |

```bash
bash deploy/export-images.sh all   # 首次打包，一个离线包内含三个镜像
bash deploy/export-images.sh app   # 日常更新，只输出应用包
```

首次部署包在 `build/rgone-offline-amd64.tar.gz`。ARM64 使用 `bash deploy/export-images.sh all linux/arm64`，构建机须能运行目标架构的容器。构建脚本优先使用 Buildx。Buildx 不可用时，同架构可通过 Docker 的传统构建器打包，跨架构需要 Buildx。Python 和 Nginx 也可分别通过 `python`、`nginx` 参数单独导出。应用包内附 Compose、Nginx 配置、环境变量模板和部署手册。

如果构建机无法直连镜像仓库，可以先导入同架构的 Python、Nginx、`node:22-bookworm-slim` 和 `busybox:1.37.0` 镜像，再执行 `RGONE_USE_LOCAL_BASE_IMAGES=1 bash deploy/export-images.sh all`。此模式使用本地镜像和传统构建器，构建过程仍需访问 npm 和 Python 依赖源。

构建机可通过 `RGONE_PIP_INDEX_URL` 和 `RGONE_NPM_REGISTRY` 指定可访问的 Python 和 npm 镜像源。这些设置只用于当前 RgOne 镜像构建。

通过构建机环境变量 `RGONE_PYTHON_IMAGE` 和 `RGONE_NGINX_IMAGE` 可选择通用镜像，首次安装会将这些引用写入 `.env`。共享 Python 镜像须提供 Linux Python 3.11，在普通用户下可执行 `/bin/sh` 和 `python`，构建环境须支持 `pip`。

### 2. 在隔离内网首次部署

目标 Linux 服务器预装 Docker Engine 和支持 `up --wait` 的 Compose。安装脚本支持 `docker compose` 和独立的 `docker-compose`。将一个离线包传到目标服务器，在准备创建部署目录的位置执行：

```bash
tar --no-same-owner -xzf rgone-offline-amd64.tar.gz && bash rgone/install.sh
```

ARM64 使用对应文件名。离线包里的 `rgone/install.sh` 来自源码目录的 `deploy/install.sh`，只改变所在目录。首次安装时输入两次管理员密码，输入内容不会回显。密码确认后，脚本自动生成应用密钥和 JWT 密钥、导入镜像、启动 Compose 并验证首页和健康接口。重复执行会保留已有 `.env`、管理员密码、配置和数据。

如果旧版首次安装在 `app-release` 阶段出现 `mv: can't rename ... Is a directory`，将修正版 `install.sh` 放到现有部署目录并重新运行即可。脚本会备份旧的 `compose.yaml`，修正后端工作目录，并清理发布卷中的空 `current` 目录。遇到非空目录会停止并保留内容。镜像包和业务数据可继续沿用。

默认使用 `8000` 端口。安装脚本在导入镜像前检查端口，发现占用时会提示可用端口并等待确认。无人值守时可用 `RGONE_PORT=8001 sh install.sh` 显式指定端口。启动后按脚本显示的端口访问门户。

部署环境由 `.env` 中的 `APP_ENV` 控制。默认 `production` 使用真实网关和原有 `data/`。需要测试时设为 `test`，使用模拟网关，数据库和上传文件位于独立的 `data/test/`。修改后在部署目录执行 `docker compose up -d --wait`。生产环境在管理后台填写真实网关地址、服务账号令牌、用户 ID 和小秘书配置。管理员「测试网关连通性」始终发起真实探测。

SQLite、安装包和图片保存在宿主机 `data/`。迁移旧部署时，停掉旧进程，复制原数据库和整个存储目录，再授权目录。保留原 `APP_SECRET_KEY`，以便解密已有凭据。已有管理员继续使用数据库里的密码。

### 3. 已部署的环境更新应用

把 `rgone-app-amd64.tar.gz` 放在现有 `rgone/` 目录的同一级，然后执行：

```bash
sh rgone/install.sh app
```

脚本根据 Docker 架构选择同级目录中的 `rgone-app-amd64.tar.gz` 或 `rgone-app-arm64.tar.gz`，也可以传入路径，例如 `sh rgone/install.sh app /tmp/rgone-app-amd64.tar.gz`。更新会校验包、发布前端、重启后端并验证首页和健康接口。已有的 `.env`、`data/`、Compose、Nginx 配置和两个通用镜像会继续使用。需要回滚时，把上一版 App 包作为参数再次执行。

如果现有 `install.sh` 来自旧首装包，首次更新时从新版 App 包安装入口脚本，再运行更新。ARM64 用对应文件名：

```bash
tar -xzf rgone-app-amd64.tar.gz -C rgone --strip-components=1 app/install.sh &&
sh rgone/install.sh app
```

若发布修改了部署配置，从新包复制对应配置文件再启动。Nginx 配置有变化时，执行 `docker compose up -d --no-deps --force-recreate --wait nginx` 重新加载。

## 一、 运行环境要求

* **操作系统**：Windows Server 2016+ / Linux (CentOS 7+, RHEL 8+, Ubuntu 20.04+)
* **Python 环境**：Python 3.9+ (本行内已适配 Python 3.9.7 `dev` Conda 环境)
* **Node.js 环境**：Node.js 18+ (用于前端本地打包，离线生产构建)
* **网络环境**：纯局域网环境（支持 100% 离线脱机运行）

---

## 二、 快速启动指南 (开发联调)

### 1. 激活 Python 环境并检查依赖
```powershell
# 激活 Conda 环境
conda activate dev

# 切换至项目根目录
cd c:\Users\chenfei\Desktop\workspace\aiprojects\RgOne

# 验证核心依赖
python -c "import fastapi, sqlalchemy, httpx, cryptography; print('环境就绪')"
```

### 2. 检查与调整配置文件 `.env`
系统在根目录下已提供预置好的 `.env` 配置，支持开箱即用：
```ini
# 应用模式与秘钥
APP_ENV=development
APP_SECRET_KEY=bW9ja19zZWNyZXRfa2V5X2Zvcl9kZXZlbG9wbWVudF8zMndpdGhfMDA=
JWT_SECRET=super_secret_jwt_key_for_rgone_portal_2026

# 初始化管理员凭证
INIT_ADMIN_USERNAME=admin
INIT_ADMIN_PASSWORD=Admin@RgOne2026

# new-api 聚合网关对接 (生产真实联调时设为 false，并配置 ACCESS_TOKEN)
NEW_API_BASE_URL=http://30.20.4.144:3001
NEW_API_ACCESS_TOKEN=
NEW_API_USER_ID=1
MOCK_NEW_API=true

# 小秘书推送接口配置 (行内即时通信)
XIAOMISHU_API=http://30.20.x.x/api/send_message
XIAOMISHU_SEND_USER=
XIAOMISHU_SOURCE=金融市场部RPA
# 生产模式下默认为 false（验证码严格直投给工号名下 touser=emp_no）
# 仅在联调演练与测试环境中设为 true，此时路由至 XIAOMISHU_SEND_USER
XIAOMISHU_TEST_MODE=false
```

### 3. 运行自动化测试与工程检查
在完全隔离的临时数据库环境与 Mock 服务下执行全套质量门禁（绝不写入现有 `data/app.db`）：
```powershell
# 1. 激活环境
conda activate dev

# 2. 运行后端全量测试套件 (覆盖 Phase 1 与 Phase 2 全量 16 项用例)
python -m pytest backend/tests -v

# 3. 运行前端类型检查、ESLint 代码规范与生产打包
Push-Location frontend
npm run check
npm run build
Pop-Location
```

### 4. 启动后端 API 服务 (多 Worker 支持与互斥保障)
SQLite 已开启 `PRAGMA journal_mode=WAL`，支持多进程并发读写与共享验证码/状态存储。全行日志增量拉取内置基于 DB 的 120 秒超时单例互斥锁，多 Worker 部署下依然安全互斥：
```powershell
python -m uvicorn backend.app.main:app --host 0.0.0.0 --port 8000 --workers 4
```
服务启动后，可在浏览器访问：
* API 交互文档 (Swagger)：`http://127.0.0.1:8000/docs`
* 健康检查：`http://127.0.0.1:8000/health`

---

## 三、 生产部署方案 (Nginx 反向代理模式)

在生产环境中，推荐使用 Nginx 托管前端构建产物 `frontend/dist`，并将 `/api/` 转发给 Uvicorn 服务进程。

### 1. Nginx 配置文件示例 (`/etc/nginx/conf.d/rgone_portal.conf`)
```nginx
server {
    listen 80;
    server_name rgone-ai.bank.local;

    # 客户端上传安装包大小限制 (允许 1GB)
    client_max_body_size 1024M;

    # 前端静态单页应用
    location / {
        root /opt/rgone/frontend/dist;
        index index.html;
        try_files $uri $uri/ /index.html;
    }

    # 后端 API 接口反向代理
    location /api/ {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;

        # 支持流式响应与长连接
        proxy_buffering off;
        proxy_read_timeout 300s;
    }

    # 静态上传资源托管
    location /api/v1/static/ {
        proxy_pass http://127.0.0.1:8000/api/v1/static/;
        proxy_buffering on;
        proxy_cache_valid 200 30d;
    }
}
```

### 2. 后端服务守护进程 (Linux systemd 示例)
创建文件 `/etc/systemd/system/rgone.service`：
```ini
[Unit]
Description=RgOne AI Onboarding Portal FastAPI Service
After=network.target

[Service]
Type=simple
User=appuser
WorkingDirectory=/opt/rgone
ExecStart=/opt/miniforge3/envs/dev/bin/uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --workers 4
Restart=always
RestartSec=5
EnvironmentFile=/opt/rgone/.env

[Install]
WantedBy=multi-user.target
```
启动并自启：
```bash
sudo systemctl daemon-reload
sudo systemctl enable --now rgone
```

## 官方内置 DSH 插件

应用镜像构建时按 `dsh-plugins/builtin-plugins.json` 打包，插件包和清单随应用载荷原子更新。Compose 默认启用 `AUTO_SYNC_BUILTIN_PLUGINS`。在目标环境设置有发布权限的 Verdaccio 令牌（`VERDACCIO_AUTH_TOKEN`）或账号（`VERDACCIO_AUTH_USERNAME`、`VERDACCIO_AUTH_PASSWORD`），并设置 `RGONE_PUBLIC_URL` 为 DSH 可达的门户地址。首次安装使用自带 Verdaccio 时，发布账号需要预先写入持久化的 `data/verdaccio/storage/htpasswd`，仓库配置禁用了自助注册。

本地先安装 `frontend` 的依赖，再从仓库根目录执行 `sh deploy/build-builtin-plugins.sh build/builtin-plugins`。Windows 可执行 `node deploy/build-builtin-plugins.mjs build/builtin-plugins`。启动后端前将 `BUILTIN_PLUGINS_DIR` 指向 `build/builtin-plugins`，并设置启动开关及仓库凭据。

启动同步在后台执行。新装或升级后，将 `RGONE_URL` 设为门户地址，再检查两个官方客户端插件是否已上架及入库。

```sh
for plugin in workbench echarts-renderer; do
  curl -fsS "${RGONE_URL%/}/api/v1/market/plugins?q=$plugin" | grep -F "@rgone/$plugin" &&
  curl -fsS "${RGONE_URL%/}/npm/@rgone%2F$plugin" | grep -F '"dist-tags"' || exit 1
done
```

Verdaccio 恢复后，可在「DSH 插件市场治理」点击「同步内置插件」，也可带管理员令牌调用 `POST /api/v1/admin/plugins/sync-builtin`。员工投稿与管理员审核仍可照常用于手动发布。已发布包的内容有变化时，请递增版本号再构建。

## DSH 接入验收

部署或升级后，从客户端实际访问的门户地址下载新补丁。基础补丁应指向门户的 `/market/index.json`。工号登录且 Hub 签发成功时，应包含单个 `mcp-rgone-hub` 条目，`config` 下直接声明 `serverName: rgone-hub`、`transport: streamable-http`、`url` 和 `headers.Authorization`。

从同一门户地址读取 `/market/index.json`，检查安装条目的 `versions[].source.registry` 指向客户端能访问的 `/npm`。对照 Verdaccio 的包元数据和 `dist-tags`，确认版本一致。源码投稿审核记录要等 `.tgz` 安装包发布后才会出现在安装索引。

用已授权的 MCP Token 验证 `initialize` 和 `tools/list`，再调用一个只读工具。验证数据库能力时，先由管理员在「环境变量」启用 `MOCK_MODE` 并保存重启，工具 `list_datasources` 应列出 `demo_bank`。这些检查无需发送模型会话。

## SQLite 每日在线热备

使用内置 Python 标准库 `sqlite3.Connection.backup()` 的热备脚本 [`deploy/backup-sqlite.sh`](../deploy/backup-sqlite.sh)，无需停服或安装 `sqlite3` 命令行工具，可安全备份 WAL 模式下的 `app.db` 与 `hub.db` 并自动清理超过 30 天的旧备份。

在宿主机执行 `crontab -e` 添加每日凌晨 3:00 定时任务（按实际数据卷路径调整环境变量）：

```cron
0 3 * * * RGONE_DB=/opt/rgone/data/app.db HUB_DB=/opt/ai-capability-hub/data/hub.db BACKUP_DIR=/opt/backups/sqlite /bin/bash /opt/rgone/deploy/backup-sqlite.sh >> /var/log/rgone-sqlite-backup.log 2>&1
```

---

## 从初版平滑升级与双仓联动部署手册

本手册面向从**初版 RgOne**平滑升级至**整合版（RgOne + Verdaccio 离线插件市场 + AI Capability Hub 双仓联动）**的生产运维操作，所有命令均可在目标 Linux 宿主机直接复制执行。

### 1. 升级前 3 条必守铁律与数据热备

1. **严禁执行 `docker compose down -v`**：升级全程必须保留原有 `./data` 持久卷与命名卷；停服仅允许使用 `docker compose down` 或直接 `docker compose up -d --wait` 滚动重建容器。
2. **保留双仓核心加密密钥**：
   - 必须保留原 `RgOne/.env` 中的 `APP_SECRET_KEY`，否则旧库中员工已申领的 API Key 密文将无法解密；
   - 若 `ai-capability-hub/.env` 已存在，必须保留其中的 `HUB_CREDENTIAL_ENCRYPTION_KEY`，否则已托管的下游凭证无法解密。
3. **升级前立即执行在线热备**：在停服或更新镜像前，先对 `app.db`（及已部署的 `hub.db`）执行 WAL 安全在线热备：

```bash
cd /opt/rgone
RGONE_DB=/opt/rgone/data/app.db \
HUB_DB=/opt/ai-capability-hub/data/hub.db \
BACKUP_DIR=/opt/backups/sqlite \
  bash deploy/backup-sqlite.sh
```

> 确认 `/opt/backups/sqlite/` 下已生成带当前时间戳的 `rgone-app-*.db`（及 `hub-*.db`）后再继续后续操作。

---

### 2. 双仓 `.env` 升级对照清单

#### 2.1 `RgOne/.env` 对照清单

| 分类 | 变量名 | 升级处理要求 | 示例 / 说明 |
| --- | --- | --- | --- |
| **保留原值** | `APP_SECRET_KEY` | **严禁修改** | 沿用初版 `.env` 原值 |
| **保留原值** | `JWT_SECRET` | **保持原值**（若无则生成 32 位以上随机串） | 需与 Hub 侧 `HUB_RGONE_JWT_SECRET` 一致 |
| **保留原值** | `INIT_ADMIN_USERNAME` / `INIT_ADMIN_PASSWORD` | 保持原值 | 已有管理员继续使用库内密码 |
| **保留原值** | `NEW_API_*` / `XIAOMISHU_*` / `APP_ENV` / `RGONE_PORT` | 保持原值 | 沿用初版网关与端口配置 |
| **新增/修改** | `JWT_ISSUER` | 固定设为 `rgone` | `JWT_ISSUER=rgone` |
| **新增/修改** | `JWT_EXPIRE_DAYS` | 设为 `90`（员工 90 天免重登） | `JWT_EXPIRE_DAYS=90` |
| **新增/修改** | `RGONE_PUBLIC_URL` | 填客户端可达的门户地址（勿填 `127.0.0.1`） | `RGONE_PUBLIC_URL=http://10.20.30.40:8000` |
| **新增/修改** | `CAPABILITY_HUB_BASE_URL` | 固定填同网络内部地址 | `CAPABILITY_HUB_BASE_URL=http://hub-core:8080` |
| **新增/修改** | `CAPABILITY_HUB_INTERNAL_SECRET` | 填 32 位以上随机密钥 | `CAPABILITY_HUB_INTERNAL_SECRET=<随机密钥>` |
| **新增/修改** | `VERDACCIO_URL` | 固定填内部服务地址 | `VERDACCIO_URL=http://verdaccio:4873` |
| **新增/修改** | `AUTO_SYNC_BUILTIN_PLUGINS` | 固定开启 | `AUTO_SYNC_BUILTIN_PLUGINS=true` |
| **新增/修改** | `VERDACCIO_AUTH_USERNAME` | 自定发布账号（与 `htpasswd` 一致） | `VERDACCIO_AUTH_USERNAME=rgone-publisher` |
| **新增/修改** | `VERDACCIO_AUTH_PASSWORD` | 自定发布密码（与 `htpasswd` 一致） | `VERDACCIO_AUTH_PASSWORD=<强密码>` |
| **新增/修改** | `PLUGIN_REVIEWER_EMP_NOS` | 案例/插件审核员工号（逗号分隔） | `PLUGIN_REVIEWER_EMP_NOS=10001,10002` |
| **新增/修改** | `RGONE_VERDACCIO_IMAGE` | 指定离线 Verdaccio 镜像 | `RGONE_VERDACCIO_IMAGE=verdaccio/verdaccio:5` |

#### 2.2 `ai-capability-hub/.env` 生产必填清单

```ini
HUB_ENV=production
HUB_PUBLIC_MCP_URL=http://10.20.30.40:8000/mcp
HUB_RGONE_JWT_SECRET=<与 RgOne/.env 的 JWT_SECRET 完全一致>
HUB_RGONE_JWT_ISSUER=rgone
HUB_MCP_JWT_SECRET=<独立生成的 32 位以上随机密钥，严禁与 HUB_RGONE_JWT_SECRET 相同>
HUB_INTERNAL_SERVICE_SECRET=<与 RgOne/.env 的 CAPABILITY_HUB_INTERNAL_SECRET 完全一致>
HUB_CREDENTIAL_ENCRYPTION_KEY=<已有则保留原值；首次部署独立生成>
HUB_AUTO_SYNC_BUILTIN_SERVICES=true
```

> [!CAUTION]
> **双仓密钥防错口诀：3 对必须完全一致 + 1 对必须不同**
> - **3 对必须完全一致**：
>   1. `ai-capability-hub/.env` 的 `HUB_RGONE_JWT_SECRET` **===** `RgOne/.env` 的 `JWT_SECRET`
>   2. `ai-capability-hub/.env` 的 `HUB_INTERNAL_SERVICE_SECRET` **===** `RgOne/.env` 的 `CAPABILITY_HUB_INTERNAL_SECRET`
>   3. `ai-capability-hub/.env` 的 `HUB_RGONE_JWT_ISSUER` **===** `RgOne/.env` 的 `JWT_ISSUER`（默认 `rgone`）
> - **1 对必须不同**：
>   - `ai-capability-hub/.env` 的 `HUB_MCP_JWT_SECRET` **!=** `HUB_RGONE_JWT_SECRET`（两者分别为 MCP 长期凭证与门户登录态签名密钥，混用会导致验签边界失效）

---

### 3. 首次启用 Verdaccio 私有仓库的 `htpasswd` 发布账号初始化

**白话说明**：这里的发布账号是 **RgOne 后端** 把内置/审核通过的插件 `.tgz` 包推送到 Verdaccio 私有仓库时使用的**机机账号**；**员工在 DSH 客户端下载、安装插件全程免密**。账号和密码由管理员自行指定，只需确保 `RgOne/.env` 中的 `VERDACCIO_AUTH_USERNAME` / `VERDACCIO_AUTH_PASSWORD` 与 `data/verdaccio/storage/htpasswd` 文件内容一致即可。

#### 零额外依赖生成命令（使用 `RgOne` 容器内置 `bcrypt`）

在已导入新版 `RgOne` 镜像后、启动服务前，于 `/opt/rgone` 目录执行（将示例密码 `ChangeMe_RgOne_2026` 替换为与 `RgOne/.env` 中 `VERDACCIO_AUTH_PASSWORD` 一致的密码）：

```bash
cd /opt/rgone
mkdir -p data/verdaccio/storage

# 先释放应用代码与内置 Python bcrypt 依赖到 app-release 卷
docker compose up -d app-release

# 使用容器内置 bcrypt 写入 htpasswd，并修正目录属主为容器 UID/GID 10001:10001
docker compose run --rm --no-deps --user 0 -T --entrypoint /bin/sh backend -ec '
  PYTHONPATH=/srv/rgone/current/deps python -c "
import bcrypt
user = \"rgone-publisher\"
pw = b\"ChangeMe_RgOne_2026\"
hashed = bcrypt.hashpw(pw, bcrypt.gensalt(rounds=10)).decode()
with open(\"/app/data/verdaccio/storage/htpasswd\", \"w\", encoding=\"utf-8\") as f:
    f.write(f\"{user}:{hashed}\n\")
" && chown -R 10001:10001 /app/data/verdaccio
'
```

> [!IMPORTANT]
> `verdaccio/verdaccio:5` 与 `rgone` 后端容器均以非 root UID `10001:10001` 运行，务必保证 `data/verdaccio` 目录及其下 `htpasswd` 属主为 `10001:10001`，否则 Verdaccio 启动会报权限错误导致内置插件无法同步。

---

### 4. 离线镜像导入、启动顺序与每日定时热备

#### 4.1 导入离线镜像包

在联网机打包并传输离线镜像包到目标服务器后，分别导入双仓镜像：

```bash
# 1. 导入 RgOne 离线包（或按组件包分别 docker image load）
cd /opt/rgone
docker load -i rgone-offline-amd64.tar.gz

# 2. 导入 AI Capability Hub 离线包
cd /opt/ai-capability-hub
docker load -i ai-capability-hub-offline-amd64.tar.gz
```

#### 4.2 严格按顺序启动双仓

```bash
# 第一步：先启动 RgOne
# 自动创建共享网络 rgone-net、执行 SQLite 无损增量迁移，并同步 4 个内置插件 + 3 个离线依赖到 Verdaccio
cd /opt/rgone
docker compose up -d --wait

# 第二步：再启动 ai-capability-hub
# 自动接入 rgone-net 网络，并拉起同步 5 个内置 MCP 服务
cd /opt/ai-capability-hub
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d
```

#### 4.3 配置宿主机每日凌晨 3:00 自动热备

执行 `crontab -e` 添加以下定时任务：

```cron
0 3 * * * RGONE_DB=/opt/rgone/data/app.db HUB_DB=/opt/ai-capability-hub/data/hub.db BACKUP_DIR=/opt/backups/sqlite /bin/bash /opt/rgone/deploy/backup-sqlite.sh >> /var/log/rgone-sqlite-backup.log 2>&1
```

---

### 5. 上线后 10 项端到端验收清单

1. **门户登录 90 天有效期**：使用员工工号 + 小秘书验证码登录门户，解析签发 JWT 确认 `iss` 为 `rgone`、`exp - iat` 为 90 天（管理员仍为 24 小时）。
2. **四合一 `cordis.patch.yml` 无 `127.0.0.1`**：在门户下载客户端补丁 `cordis.patch.yml`，核对插件市场 `index.json` 与 `mcp-rgone-hub` 的 `url` 均为 `RGONE_PUBLIC_URL` / `HUB_PUBLIC_MCP_URL` 对外可达地址，不存在 `127.0.0.1`。
3. **DSH 离线安装 4 大首发插件**：在纯离线内网环境下，通过 DSH 客户端成功安装并启用 `@rgone/workbench`、`@rgone/echarts-renderer`、`dsh-context`、`@liustack/modlens`。
4. **`One工作台` 0ms 真保活与右侧边栏全屏**：打开 `One工作台` 插件，切换面板或会话无白屏重载延迟，右侧边栏与全屏切换交互正常。
5. **20 条磁贴与用户反馈闭环**：工作台 20 条快捷磁贴展示完整，员工提交一条问题反馈后，管理员在后台可见并可完成状态流转闭环。
6. **后台配置 5 个内置 MCP**：在管理后台与 Capability Hub 中确认 `xiaomishu`、`echarts-viz`、`db-query`、`daas-query`、`rgone-portal` 5 个内置 MCP 均已自动注册且可编辑运行配置。
7. **查数画图联动**：在 DSH 对话中调用 `db-query`（或 `daas-query`）查询数据，并联动 `echarts-viz` / `echarts-renderer` 正常渲染交互式图表。
8. **对话投稿案例广场审核**：员工从对话一键投稿案例，使用 `PLUGIN_REVIEWER_EMP_NOS` 中配置的审核员工号在后台审核通过后，案例广场列表正常展示该案例。
9. **员工停用即时 401 吊销**：在 RgOne 后台停用某测试员工账号，该员工持有的门户会话及 DSH 内的 `rgone-hub` MCP 调用应立即返回 `401 Unauthorized`。
10. **热备脚本与定时任务试跑**：手动执行一次 `bash /opt/rgone/deploy/backup-sqlite.sh`，确认 `/opt/backups/sqlite` 下成功产出 `rgone-app-*.db` 与 `hub-*.db` 且无报错。
