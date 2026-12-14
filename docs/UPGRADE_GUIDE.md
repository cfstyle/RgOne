# RgOne & AI Capability Hub 增量打包与内网无损更新手册

> **适用场景**：内网服务器已完成首次全量离线部署，日常仅需升级应用代码、内置服务与 DSH 插件，**无需重新打包或传输基础底座镜像**（`mcp-runner` / `python` / `nginx` / `verdaccio`）。
> **零破坏承诺**：全流程严禁覆盖 `.env`、`./data/`（SQLite 与加密凭据）、`./logs/` 与 `verdaccio/config.yaml`；自动保留宿主机自定义端口（如 `RGONE_PORT=8001`、`HUB_PORT=8002`）并在重启前自动备份数据库与旧版 Compose/Nginx 配置。

---

## 一、打包机操作（联网/构建机）

- **AI Capability Hub 模式选择**：
  - **日常只改 Python 代码 / 内置 MCP 服务 / 文档（推荐）**：使用 `code` 纯代码模式（`< 300KB`，无需 Docker 构建与镜像导出，秒级完成）；若同时调整了服务 Python 依赖（`requirements.txt`），使用 `code --with-packages` 或单独导出 `packages` 增量包；
  - **仅当新增 Python 依赖或修改 `Dockerfile` 时**：使用 `app` 模式（构建并导出 `hub-core` 镜像）。

```bash
# 1A. 打包 AI Capability Hub 纯代码增量包（日常首选，< 300KB，与架构无关）
cd /path/to/ai-capability-hub
bash scripts/export-offline.sh code
# 产物: build/ach-code.tar.gz (+ .sha256)

# 若变更了内置服务依赖（requirements.txt），附加离线 wheel 包或单独打包 packages：
# bash scripts/export-offline.sh code --with-packages linux/amd64
# bash scripts/export-offline.sh packages linux/amd64

# 1B. 仅在新增依赖或修改 Dockerfile 时，打包 ACH 镜像增量包
bash scripts/export-offline.sh app linux/amd64
# 产物: build/ach-app-amd64.tar.gz (+ .sha256)

# 2. 打包 RgOne 增量包（仅构建 rgone-app，含前后端与最新内置 DSH 插件）
cd /path/to/RgOne
bash deploy/export-images.sh app linux/amd64
# 产物: build/rgone-app-amd64.tar.gz (+ .sha256)
```

将上述 `.tar.gz` 增量包上传至内网服务器 `/home/projects/` 目录（与两个服务目录同级）。

---

## 二、内网服务器一键更新顺序

> **严格顺序**：**先更新 AI Capability Hub，再更新 RgOne**。
> **自动自更新**：新版 `install.sh` 已内置 `code` / `app` 模式自更新能力，直接执行下方 1 条命令即可自动替换为包内最新 `install.sh` 并接力完成升级。

### Step 1：无损升级 AI Capability Hub

```bash
# 日常纯代码增量更新（对应 ach-code.tar.gz）
bash /home/projects/ai-capability-hub/install.sh code /home/projects/ach-code.tar.gz

# 若本次使用了镜像增量包（新增依赖/改 Dockerfile），则执行：
# bash /home/projects/ai-capability-hub/install.sh app /home/projects/ach-app-amd64.tar.gz

# 若仅补充了离线 Python 依赖包（packages 模式），则执行：
# bash /home/projects/ai-capability-hub/install.sh packages /home/projects/ach-packages-amd64.tar.gz
```

*(仅当首次从尚不支持自更新的极老版本升级时，先用带 `-C` 的绝对路径命令预解压覆盖新版 `install.sh`：)*
```bash
tar -xzf /home/projects/ach-code.tar.gz -C /home/projects/ai-capability-hub --strip-components=1 ach-code/install.sh
```

**脚本自动完成以下保护**：
- 保留现有 `.env`、`./data/`（含加密凭据）与 `./logs/`；
- 若 `.env` 未显式设置 `HUB_PORT` 但旧 `docker-compose.yml` 映射了自定义端口（如 `8002:8080`），自动提取并写入 `HUB_PORT=8002`，绝不回退为 `8080`；
- 自动备份旧 `docker-compose.yml` / `docker-compose.prod.yml` 为 `.bak.<timestamp>` 后更新（确保 `rgone-shared-net` 生效）；
- 增量同步官方内置 `./services/`（保留后台上传的自定义插件目录）；
- 停止 `hub-core` 后自动备份 `./data/hub.db` 为 `./data/hub.db.bak.<timestamp>`（保留份数由 `HUB_DB_BACKUP_KEEP` 控制，默认 `10`），再拉起新镜像完成表结构平滑迁移并探测 `/healthz`；同时核对 `.env` 中的 `HUB_IDE_TOKEN_EXPIRE_DAYS`（默认 `0` 表示长效永久）与 `RGONE_NOTIFY_WEBHOOK_URL`（同机默认 `http://backend:8000/api/v1/internal/mcp-notify`）。

### Step 2：无损升级 RgOne

```bash
sh /home/projects/rgone/install.sh app /home/projects/rgone-app-amd64.tar.gz
```

*(仅当首次从尚不支持自更新的极老版本升级时，先用带 `-C` 的绝对路径命令预解压覆盖新版 `install.sh`：)*
```bash
tar -xzf /home/projects/rgone-app-amd64.tar.gz -C /home/projects/rgone --strip-components=1 app/install.sh
```

**脚本自动完成以下保护**：
- 保留现有 `.env`、`RGONE_PORT`（如 `8001`）、`./data/` 与 `verdaccio/config.yaml`；
- 停止 `backend` 后自动调用 `backup-sqlite.sh` 备份 `./data/app.db` 至 `./data/backups/rgone-app-<timestamp>.db`（无 Python 时退化为 `./data/app.db.bak.<timestamp>`）；宿主机每日凌晨 3:00 另通过 `crontab` 调用 `/home/projects/rgone/backup-sqlite.sh` 统一热备 `app.db` 与 `hub.db` 至 `/home/projects/backups/sqlite`；
- 若检测到旧版 `compose.yaml` 缺少 `rgone-shared-net` 或 `nginx.conf.template` 缺失/过旧，自动备份为 `.bak.<timestamp>` 并按 `.env` 中的 `CAPABILITY_HUB_UPSTREAM` 重新渲染 `nginx.conf`；
- 重建 `app-release` 与 `backend`（`nginx.conf` 有更新时同步重建 `nginx`），自动发布并同步最新内置 DSH 插件（如 `@rgone/workbench@1.0.16`、`@rgone/echarts-renderer@1.2.1`）及真实 `CHANGELOG.md`。

---

## 三、更新后 30 秒快速验收清单

1. **ACH 健康检查（确认端口仍为 8002 且服务就绪）**：
   ```bash
   curl -sf http://127.0.0.1:8002/healthz && echo "ACH OK"
   ```
2. **RgOne 页面与插件市场 CHANGELOG**：
   - 浏览器打开 RgOne 门户（如 `http://<内网IP>:8001`），确认页面正常加载且已有用户/任务数据完整；
   - 进入「插件市场」，核验 `@rgone/workbench`（`1.0.16`）与 `@rgone/echarts-renderer`（`1.2.1`）已同步，且「更新日志 / CHANGELOG」展示真实版本变更内容。
3. **工作台 MCP 状态对齐**：
   - 打开工作台 / DSH 会话面板，确认 MCP 工具列表与 AI Capability Hub 实际启用状态一致。
4. **审计日志响应摘要**：
   - 在 AI Capability Hub 管理端查看审计日志，确认新请求正常记录且包含 `response_summary` 响应摘要字段。

---

## 四、异常一键回滚方法

若升级后发现异常，使用自动留存的数据库与配置备份回退：

### 1. 回滚 AI Capability Hub
```bash
cd /home/projects/ai-capability-hub
docker compose -f docker-compose.yml -f docker-compose.prod.yml stop hub-core
# 恢复数据库与旧配置（将 <timestamp> 替换为实际备份文件名）
cp -p data/hub.db.bak.<timestamp> data/hub.db
cp -p docker-compose.yml.bak.<timestamp> docker-compose.yml   # 若有生成
# 重新导入上一版本增量包或离线包中的镜像后拉起
docker load -i /home/projects/prev-ach-image.tar
docker compose -f docker-compose.yml -f docker-compose.prod.yml up -d --no-build --force-recreate hub-core
```

### 2. 回滚 RgOne
```bash
cd /home/projects/rgone
docker compose stop backend
# 恢复数据库与旧配置（将 <timestamp> 替换为实际备份文件名）
cp -p data/backups/rgone-app-<timestamp>.db data/app.db
cp -p compose.yaml.bak.<timestamp> compose.yaml               # 若有生成
cp -p nginx.conf.bak.<timestamp> nginx.conf                   # 若有生成
# 导入上一版本 rgone-app 镜像后重建
docker load -i /home/projects/prev-rgone-app-image.tar
docker compose up -d --wait --force-recreate app-release backend nginx
```
