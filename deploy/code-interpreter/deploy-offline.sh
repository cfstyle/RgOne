#!/usr/bin/env bash
# Code Interpreter 离线部署脚本（适用于 xiaochengxu / 内网 KVM 宿主机）
# 用法:
#   bash deploy-offline.sh --check          # 仅做环境与离线包检查（纯只读）
#   bash deploy-offline.sh                  # 先检查环境，全部通过后自动部署并启动
#   bash deploy-offline.sh --regen-secrets  # 强制重新生成 .env 与 Ed25519 JWT 密钥对
set -euo pipefail

# === 默认配置 ===
BASE_DIR="/home/projects/code-interpreter"
DIST_DIR=""
HOST_IP="32.14.26.119"
CHECK_ONLY=false
REGEN_SECRETS=false

SHA="sha-fd40d5052a788449236e51b411ee28e24b7f821f"
REG="ghcr.io/librechat-ai"
MINIO_IMAGE="pgsty/minio:RELEASE.2026-08-04T00-00-00Z"
REDIS_IMAGE="redis:7-alpine"
REPO_TAR="code-interpreter-repo-fd40d505.tar.gz"
KID="lc-codeapi-2026-12"
SCHEME="http"
LOOPBACK="127.0.0.1"

COMPOSE_CMD=()
REQUIRED_PORTS=(3112 13000 16379 19000 19001 3190 2000)
REQUIRED_SERVICES=(api service-worker sandbox-runner file_server egress_gateway tool_call_server redis minio)

# 镜像名与离线包映射
IMAGE_FILES=(
  "images/code-interpreter-api.tar.gz|${REG}/code-interpreter-api:${SHA}"
  "images/code-interpreter-worker.tar.gz|${REG}/code-interpreter-worker:${SHA}"
  "images/code-interpreter-file-server.tar.gz|${REG}/code-interpreter-file-server:${SHA}"
  "images/code-interpreter-egress-gateway.tar.gz|${REG}/code-interpreter-egress-gateway:${SHA}"
  "images/code-interpreter-tool-call-server.tar.gz|${REG}/code-interpreter-tool-call-server:${SHA}"
  "images/code-interpreter-sandbox-runner.tar.gz|${REG}/code-interpreter-sandbox-runner:${SHA}"
  "images/redis-7-alpine.tar.gz|${REDIS_IMAGE}"
  "images/minio.tar.gz|${MINIO_IMAGE}"
)

# === 参数解析 ===
while [ $# -gt 0 ]; do
  case "$1" in
    --check|--check-only)
      CHECK_ONLY=true
      shift
      ;;
    --regen-secrets)
      REGEN_SECRETS=true
      shift
      ;;
    --base-dir)
      BASE_DIR="$2"
      shift 2
      ;;
    --dist-dir)
      DIST_DIR="$2"
      shift 2
      ;;
    --host-ip)
      HOST_IP="$2"
      shift 2
      ;;
    -h|--help)
      sed -n '2,7p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *)
      echo "未知参数: $1" >&2
      exit 1
      ;;
  esac
done

[ -n "$DIST_DIR" ] || DIST_DIR="${BASE_DIR}/dist"

# === 日志与状态统计 ===
FAIL_COUNT=0
WARN_COUNT=0

ok()   { printf '\033[32m[OK]\033[0m   %s\n' "$*"; }
warn() { printf '\033[33m[WARN]\033[0m %s\n' "$*"; WARN_COUNT=$((WARN_COUNT + 1)); }
fail() { printf '\033[31m[FAIL]\033[0m %s\n' "$*"; FAIL_COUNT=$((FAIL_COUNT + 1)); }
step() { printf '\n\033[36m=== %s ===\033[0m\n' "$*"; }

# ==============================================================================
# 第一阶段：全量环境与离线包预检（纯只读）
# ==============================================================================
preflight_check() {
  step "1/2 环境与离线包预检"

  # 1. 系统架构
  local arch
  arch=$(uname -m)
  if [ "$arch" = "x86_64" ]; then
    ok "架构: $arch ($(uname -r))"
  else
    fail "架构不匹配: 需要 x86_64，当前为 $arch"
  fi

  # 2. 基础命令
  local missing_cmds=()
  for cmd in docker openssl gzip tar sha256sum curl base64; do
    command -v "$cmd" >/dev/null 2>&1 || missing_cmds+=("$cmd")
  done
  if [ ${#missing_cmds[@]} -eq 0 ]; then
    ok "基础命令齐全 (docker / openssl / gzip / tar / sha256sum / curl / base64)"
  else
    fail "缺少基础命令: ${missing_cmds[*]}"
  fi

  # 3. OpenSSL ED25519 支持
  if command -v openssl >/dev/null 2>&1; then
    if openssl genpkey -algorithm ED25519 2>/dev/null | grep -q "BEGIN PRIVATE KEY"; then
      ok "OpenSSL 支持 ED25519 ($(openssl version))"
    else
      fail "当前 OpenSSL 不支持 ED25519: $(openssl version)"
    fi
  fi

  # 4. Docker 与 Compose v2
  if docker info >/dev/null 2>&1; then
    local docker_ver compose_ver
    docker_ver=$(docker version --format '{{.Server.Version}}' 2>/dev/null || echo "unknown")
    if compose_ver=$(docker compose version --short 2>/dev/null); then
      COMPOSE_CMD=(docker compose)
      ok "Docker ${docker_ver} / Docker Compose ${compose_ver} (docker compose)"
    elif command -v docker-compose >/dev/null 2>&1 && compose_ver=$(docker-compose version --short 2>/dev/null); then
      COMPOSE_CMD=(docker-compose)
      ok "Docker ${docker_ver} / Docker Compose ${compose_ver} (docker-compose)"
    else
      fail "未检测到 Docker Compose v2+（docker compose / docker-compose 均不可用，需要 >= 2.24.4 以支持 !reset）"
    fi
  else
    fail "Docker 服务未运行或当前用户无权访问 Docker"
  fi

  # 5. /dev/kvm 检查（MicroVM 必需）
  if [ -e /dev/kvm ]; then
    if [ -r /dev/kvm ] && [ -w /dev/kvm ]; then
      ok "/dev/kvm 可用 ($(ls -l /dev/kvm | awk '{print $1, $3, $4}'))"
    else
      warn "/dev/kvm 存在但当前用户非读写权限，容器 root/kvm 权限可能仍可用，请留意"
    fi
  else
    fail "未检测到 /dev/kvm（当前导出的是 KVM MicroVM 版 sandbox-runner）"
  fi

  # 6. 磁盘空间检查（Docker Root >= 10G，BASE_DIR 所在分区 >= 5G）
  if docker info >/dev/null 2>&1; then
    local docker_root docker_avail_kb docker_avail_gb
    docker_root=$(docker info --format '{{.DockerRootDir}}' 2>/dev/null || echo "/var/lib/docker")
    docker_avail_kb=$(df -Pk "$docker_root" | awk 'NR==2 {print $4}')
    docker_avail_gb=$((docker_avail_kb / 1024 / 1024))
    if [ "$docker_avail_gb" -ge 10 ]; then
      ok "Docker 存储目录 ${docker_root} 剩余 ${docker_avail_gb}G (>= 10G)"
    else
      fail "Docker 存储目录 ${docker_root} 仅剩 ${docker_avail_gb}G，建议至少 10G"
    fi
  fi

  local base_parent="$BASE_DIR"
  while [ ! -e "$base_parent" ] && [ "$base_parent" != "/" ]; do
    base_parent=$(dirname "$base_parent")
  done
  local base_avail_kb base_avail_gb
  base_avail_kb=$(df -Pk "$base_parent" | awk 'NR==2 {print $4}')
  base_avail_gb=$((base_avail_kb / 1024 / 1024))
  if [ "$base_avail_gb" -ge 5 ]; then
    ok "部署目录分区 (${base_parent}) 剩余 ${base_avail_gb}G (>= 5G)"
  else
    fail "部署目录分区 (${base_parent}) 仅剩 ${base_avail_gb}G，建议至少 5G"
  fi

  # 7. 容器名冲突检查（排除已部署在同一 BASE_DIR 下的本栈容器）
  if docker info >/dev/null 2>&1; then
    local conflicts=()
    for cname in "${REQUIRED_SERVICES[@]}"; do
      if docker ps -a --format '{{.Names}}' | grep -qx "$cname"; then
        local cdir
        cdir=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$cname" 2>/dev/null || true)
        if [[ "$cdir" == "${BASE_DIR}"* ]]; then
          ok "容器 $cname 已存在且归属本部署目录（支持原地升级）"
        else
          conflicts+=("$cname")
        fi
      fi
    done
    if [ ${#conflicts[@]} -eq 0 ]; then
      ok "无无关容器名冲突"
    else
      fail "存在同名容器冲突: ${conflicts[*]}"
    fi
  fi

  # 8. 端口占用检查
  if command -v ss >/dev/null 2>&1; then
    local busy_ports=()
    for port in "${REQUIRED_PORTS[@]}"; do
      if ss -tln | awk '{print $4}' | grep -qE "(:|\])${port}$"; then
        if docker ps --format '{{.Names}} {{.Ports}}' 2>/dev/null | grep -qE ":(${port})->"; then
          local holder hdir
          holder=$(docker ps --format '{{.Names}} {{.Ports}}' | grep -E ":(${port})->" | awk '{print $1}' | head -n 1)
          hdir=$(docker inspect --format '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$holder" 2>/dev/null || true)
          if [[ "$hdir" == "${BASE_DIR}"* ]]; then
            ok "端口 ${port} 已被本栈容器 ${holder} 监听"
            continue
          fi
        fi
        busy_ports+=("$port")
      fi
    done
    if [ ${#busy_ports[@]} -eq 0 ]; then
      ok "所需端口全部空闲 (${REQUIRED_PORTS[*]})"
    else
      fail "以下端口已被其他进程占用: ${busy_ports[*]}"
    fi
  else
    warn "系统无 ss 命令，跳过端口占用检查"
  fi

  # 9. 离线包目录与 SHA256 校验
  if [ ! -d "$DIST_DIR" ]; then
    fail "离线包目录不存在: ${DIST_DIR}（请先通过堡垒机上传 dist 目录）"
  else
    local missing_files=()
    for req in "SHA256SUMS" "${REPO_TAR}"; do
      [ -s "${DIST_DIR}/${req}" ] || missing_files+=("$req")
    done
    for entry in "${IMAGE_FILES[@]}"; do
      local rel="${entry%%|*}"
      [ -s "${DIST_DIR}/${rel}" ] || missing_files+=("$rel")
    done

    if [ ${#missing_files[@]} -gt 0 ]; then
      fail "离线包缺失或为 0 字节: ${missing_files[*]}"
    else
      ok "离线包文件齐全（8 个镜像 + 源码包 + SHA256SUMS）"
      echo "正在执行 SHA256 完整性校验..."
      if (cd "$DIST_DIR" && sha256sum -c SHA256SUMS); then
        ok "SHA256SUMS 全部校验通过"
      else
        fail "SHA256SUMS 校验失败，请重新上传损坏文件"
      fi
    fi
  fi

  echo ""
  if [ "$FAIL_COUNT" -gt 0 ]; then
    printf '\033[31m预检未通过: %d 项失败, %d 项警告。已终止，未做任何修改。\033[0m\n' "$FAIL_COUNT" "$WARN_COUNT"
    exit 1
  fi
  printf '\033[32m预检全部通过 (%d 项警告)。\033[0m\n' "$WARN_COUNT"
}

# ==============================================================================
# 第二阶段：离线导入镜像、生成配置并启动服务
# ==============================================================================
set_env() {
  local k="$1" v="$2" f="$3"
  grep -v "^${k}=" "$f" > "${f}.tmp" || true
  printf '%s=%s\n' "$k" "$v" >> "${f}.tmp"
  mv "${f}.tmp" "$f"
}

deploy() {
  step "2/2 执行离线部署"

  # 1. 批量导入镜像（已存在相同 tag 自动跳过）
  echo "--- [1/5] 导入离线 Docker 镜像 ---"
  for entry in "${IMAGE_FILES[@]}"; do
    local rel="${entry%%|*}"
    local img="${entry#*|}"
    if docker image inspect "$img" >/dev/null 2>&1; then
      ok "镜像已存在，跳过导入: ${img}"
    else
      echo "正在导入: ${rel} -> ${img}"
      gzip -dc "${DIST_DIR}/${rel}" | docker load
      docker image inspect "$img" >/dev/null 2>&1 || { fail "导入后未找到预期镜像: ${img}"; exit 1; }
      ok "导入成功: ${img}"
    fi
  done

  # 2. 解压源码并定位 docker-compose.yaml
  echo "--- [2/5] 解压源码并核对 compose 服务名 ---"
  rm -rf "${BASE_DIR}/src"
  mkdir -p "${BASE_DIR}/src"
  tar -xzf "${DIST_DIR}/${REPO_TAR}" -C "${BASE_DIR}/src"

  local compose_file repo_dir
  compose_file=$(find "${BASE_DIR}/src" -maxdepth 3 -name 'docker-compose.yaml' | head -n 1)
  [ -n "$compose_file" ] || { fail "源码包内未找到 docker-compose.yaml"; exit 1; }
  repo_dir=$(dirname "$compose_file")
  cd "$repo_dir"
  ok "工作目录: ${repo_dir}"

  local actual_services
  actual_services=$("${COMPOSE_CMD[@]}" -f docker-compose.yaml config --services)
  for svc in "${REQUIRED_SERVICES[@]}"; do
    if ! echo "$actual_services" | grep -qx "$svc"; then
      fail "docker-compose.yaml 缺少预期服务: ${svc}"
      echo "实际服务列表:"
      echo "$actual_services"
      exit 1
    fi
  done
  ok "8 个 Compose 服务名全部匹配"

  # 3. 生成离线镜像覆盖文件
  echo "--- [3/5] 生成 docker-compose.images.yml ---"
  cat > docker-compose.images.yml <<EOF
services:
  api:
    image: ${REG}/code-interpreter-api:${SHA}
    build: !reset null
    pull_policy: never
    ports: !override
      - "0.0.0.0:3112:3112"
  service-worker:
    image: ${REG}/code-interpreter-worker:${SHA}
    build: !reset null
    pull_policy: never
  sandbox-runner:
    image: ${REG}/code-interpreter-sandbox-runner:${SHA}
    build: !reset null
    pull_policy: never
  file_server:
    image: ${REG}/code-interpreter-file-server:${SHA}
    build: !reset null
    pull_policy: never
  egress_gateway:
    image: ${REG}/code-interpreter-egress-gateway:${SHA}
    build: !reset null
    pull_policy: never
  tool_call_server:
    image: ${REG}/code-interpreter-tool-call-server:${SHA}
    build: !reset null
    pull_policy: never
  redis:
    image: ${REDIS_IMAGE}
    pull_policy: never
  minio:
    image: ${MINIO_IMAGE}
    pull_policy: never
EOF
  ok "已写入 ${repo_dir}/docker-compose.images.yml"

  # 4. 生成或复用持久化 .env 与 Ed25519 JWT 密钥对
  echo "--- [4/5] 配置生产 .env 与 Ed25519 JWT 密钥 ---"
  local persist_env="${BASE_DIR}/.env"
  local rwpt_snippet="${BASE_DIR}/rwpt-env-snippet.txt"

  if [ -f "$persist_env" ] && grep -q '^CODEAPI_JWT_JWKS_JSON=' "$persist_env" && [ "$REGEN_SECRETS" = false ]; then
    ok "检测到已有生产密钥配置 (${persist_env})，直接复用（如需重生成请加 --regen-secrets）"
  else
    [ -f "$persist_env" ] && cp "$persist_env" "${persist_env}.bak.$(date +%s)"
    if [ -f .env.example ]; then
      cp .env.example "$persist_env"
    else
      : > "$persist_env"
    fi

    local redis_pass minio_pass internal_tok bridge_tok tmp_key priv_b64 pub_x jwks_json
    redis_pass=$(openssl rand -hex 24)
    minio_pass=$(openssl rand -hex 24)
    internal_tok=$(openssl rand -hex 32)
    bridge_tok=$(openssl rand -hex 32)

    tmp_key=$(mktemp)
    trap 'rm -f "${tmp_key:-}"' EXIT
    openssl genpkey -algorithm ED25519 -out "$tmp_key"
    priv_b64=$(base64 -w 0 "$tmp_key")
    pub_x=$(openssl pkey -in "$tmp_key" -pubout -outform DER | tail -c 32 | base64 -w 0 | tr '+/' '-_' | tr -d '=')
    rm -f "$tmp_key"
    [ "${#pub_x}" -eq 43 ] || { fail "Ed25519 公钥提取长度异常: ${#pub_x}"; exit 1; }

    jwks_json="{\"keys\":[{\"kty\":\"OKP\",\"crv\":\"Ed25519\",\"x\":\"${pub_x}\",\"kid\":\"${KID}\",\"alg\":\"EdDSA\"}]}"

    set_env "LOCAL_MODE" "false" "$persist_env"
    set_env "CODEAPI_REDIS_PASSWORD" "$redis_pass" "$persist_env"
    set_env "CODEAPI_MINIO_ROOT_USER" "codeapi_minio" "$persist_env"
    set_env "CODEAPI_MINIO_ROOT_PASSWORD" "$minio_pass" "$persist_env"
    set_env "CODEAPI_INTERNAL_SERVICE_TOKEN" "$internal_tok" "$persist_env"
    set_env "CODEAPI_BRIDGE_TOKEN" "$bridge_tok" "$persist_env"
    set_env "CODEAPI_AUTH_PROVIDER" "librechat-jwt" "$persist_env"
    set_env "CODEAPI_JWT_ISSUER" "librechat" "$persist_env"
    set_env "CODEAPI_JWT_AUDIENCE" "codeapi" "$persist_env"
    set_env "CODEAPI_JWT_ALLOWED_ALGS" "EdDSA" "$persist_env"
    set_env "CODEAPI_JWT_SINGLE_TENANT_ID" "legacy" "$persist_env"
    set_env "CODEAPI_JWT_JWKS_JSON" "'${jwks_json}'" "$persist_env"
    chmod 600 "$persist_env"

    cat > "$rwpt_snippet" <<EOF
# === 追加到 rwpt:/home/projects/librechat/.env.librechat ===
LIBRECHAT_CODE_BASEURL=${SCHEME}://${HOST_IP}:3112/v1
CODEAPI_AUTH_PROVIDER=librechat-jwt
CODEAPI_JWT_PRIVATE_KEY_BASE64=${priv_b64}
CODEAPI_JWT_ALGORITHM=EdDSA
CODEAPI_JWT_KID=${KID}
CODEAPI_JWT_ISSUER=librechat
CODEAPI_JWT_AUDIENCE=codeapi
CODEAPI_JWT_TTL_SECONDS=300
CODEAPI_JWT_MINT_CACHE_SECONDS=30
CODEAPI_JWT_SINGLE_TENANT_ID=legacy
EOF
    chmod 600 "$rwpt_snippet"
    ok "已生成生产 .env 与 Ed25519 JWT 密钥对"
  fi

  cp -p "$persist_env" "${repo_dir}/.env"
  chmod 600 "${repo_dir}/.env"

  # 5. 启动全部 8 个容器并做健康检查
  echo "--- [5/5] 启动全部 8 个容器 ---"
  "${COMPOSE_CMD[@]}" -f docker-compose.yaml -f docker-compose.images.yml up -d

  local health_url="${SCHEME}://${LOOPBACK}:3112/health"
  echo "等待 API 端口 3112 就绪（最多 30s）..."
  local ready=false
  for _ in $(seq 1 15); do
    if curl -sS -o /dev/null --max-time 2 "$health_url" 2>/dev/null; then
      ready=true
      break
    fi
    sleep 2
  done

  echo ""
  "${COMPOSE_CMD[@]}" -f docker-compose.yaml -f docker-compose.images.yml ps
  echo ""
  if [ "$ready" = true ]; then
    ok "API (3112) 已响应:"
    curl -sS -i "$health_url" || true
  else
    warn "30s 内未检测到 3112 /health 响应，请检查日志: ${COMPOSE_CMD[*]} -f ${repo_dir}/docker-compose.yaml -f ${repo_dir}/docker-compose.images.yml logs --tail=50 api"
  fi

  echo ""
  echo "============================================================"
  echo "部署完成！"
  echo "  Compose 目录 : ${repo_dir}"
  echo "  持久化 .env  : ${persist_env}"
  echo "  rwpt 侧配置  : ${rwpt_snippet}"
  echo "============================================================"
}

# === 主流程 ===
preflight_check
if [ "$CHECK_ONLY" = true ]; then
  echo "当前为 --check 纯检查模式，未执行部署。"
  exit 0
fi
deploy
