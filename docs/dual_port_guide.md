# RgOne 双端口与内网域名接入指南（80 + 8001 并存）

本指南用于在保留现有 `8001` 端口（确保老员工书签、DSH 插件与 MCP 配置零中断）的前提下，通过 `compose.override.yaml` 为 RgOne 增加 `80` 端口访问，配合行内域名（如 `http://one.rg`）提供无端口主站入口。

## 适用前提

- Docker Compose v2+（已验证 Docker 29.1.2 + Docker Compose v5.0.0，原生自动合并 `compose.override.yaml`）。
- 宿主机 `80` 端口空闲，且内网防火墙已放行 `80` 端口。
- 行内 DNS 已将域名（如 `one.rg`）解析至 RgOne 宿主机 IP。
- 无需修改原 `compose.yaml` 或 `nginx.conf`（现行 `nginx.conf` 已监听容器内 `80` 端口、`server_name _;` 且透传 `$http_host`）。
- 后续执行 `sh /home/projects/rgone/install.sh app` 进行应用升级时，`compose.override.yaml` 不会被覆盖，双端口配置持久保留。

## 一、三步开启双端口

### 1. 确认宿主机 80 端口未被占用

```bash
ss -ltnp | grep ':80 '
```

无输出说明空闲；若已有宿主机系统级 Nginx/Httpd 占用，请先停用该服务或改由宿主机反代转发至 `127.0.0.1:8001`。

### 2. 新增 `compose.override.yaml`

在部署目录 `/home/projects/rgone/` 下创建 `compose.override.yaml`，将 `80:80` 追加合并到现有 `nginx` 服务的 `${RGONE_PORT}:80`（即 `8001:80`）：

```bash
cat <<'EOF' > /home/projects/rgone/compose.override.yaml
services:
  nginx:
    ports:
      - "80:80"
EOF
```

### 3. 校验合并结果、重建 Nginx 并验证

```bash
cd /home/projects/rgone

# 确认合并后的 ports 同时包含 8001 与 80
docker compose config | grep -A 5 'ports:'

# 仅重建 nginx 容器使新端口生效（不影响 backend 与数据）
docker compose up -d nginx

# 验证双端口健康检查
curl -I http://one.rg/health
curl -I http://127.0.0.1:8001/health
```

## 二、切换公开访问地址 `RGONE_PUBLIC_URL`（按 DNS 覆盖情况）

`RgOne/.env` 中的 `RGONE_PUBLIC_URL` 决定以下外部链接：

1. **DSH 插件市场索引 `index.json`** 中的插件下载地址
2. **快速上手指南**中展示的 MCP 接入地址
3. **DSH 配置补丁**中生成的默认门户地址
4. **AI 分析成果分享短链**（`http://one.rg/s/xxxxxx`）——**注意**：`share_service.py` 会**优先读取 `RGONE_SHARE_PUBLIC_URL`**，仅在该项留空时才回退 `RGONE_PUBLIC_URL`。若生产 `.env` 已配置 `RGONE_SHARE_PUBLIC_URL`，只改 `RGONE_PUBLIC_URL` 不会切换短链域名，需按需同步调整或清空前者。

按行内 DNS 覆盖进度选择操作时机：

- **全行终端均已能解析 `one.rg`**：修改 `/home/projects/rgone/.env`：
  ```dotenv
  RGONE_PUBLIC_URL=http://one.rg
  ```
  然后重建 `backend` 生效：
  ```bash
  cd /home/projects/rgone && docker compose up -d backend
  ```
- **仅部分网段/电脑能解析 `one.rg`**：先只完成「一、三步开启双端口」，**暂不修改 `RGONE_PUBLIC_URL`**（保留旧 `http://<IP>:8001`），避免未通 DNS 的终端在 DSH 插件市场拉取插件失败；待全行 DNS 覆盖完成后再切换。

## 三、老用户兼容性与回滚

- **老用户无感**：原 `http://<IP>:8001` 保持正常访问，已配置的 DSH 插件与 MCP 无需重新配置；员工首次改用 `http://one.rg` 打开门户时，因浏览器按源（origin）隔离 `localStorage`，重新工号登录一次即可。
- **一键回滚**：如需关闭 80 端口，删除覆盖文件并重建 `nginx` 即可：
  ```bash
  cd /home/projects/rgone
  rm -f compose.override.yaml
  docker compose up -d nginx
  ```
