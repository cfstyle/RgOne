#!/usr/bin/env bash
# OneChat (LibreChat) 内网一键初始化与配置自检脚本（适用于无公网、HTTP 内网、仅支持 docker-compose 的服务器）
# 用法：
#   cd /home/projects/librechat
#   bash setup.sh               # 交互式生成 .env.librechat + 自动提取内网 HTTP OIDC 补丁 + 全量自检
#   bash setup.sh --check-only  # 仅执行配置与连通性自检（不修改任何文件）
#   bash setup.sh --disable-rag # 停用 --profile rag（注释 RAG_API_URL 并停止/移除 RAG 容器）

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

RGONE_ENV="${RGONE_ENV:-/home/projects/rgone/.env}"
ACH_ENV="${ACH_ENV:-/home/projects/ai-capability-hub/.env}"
LC_ENV="$SCRIPT_DIR/.env.librechat"
LC_IMG_DEFAULT="ghcr.io/librechat-ai/librechat:v0.8.9"
PROXY_CONTAINER="${RGONE_NGINX_CONTAINER:-rgone-nginx-1}"
PROXY_PORT="8089"

CHECK_ONLY=0
DISABLE_RAG=0
for arg in "$@"; do
  case "$arg" in
    --check-only) CHECK_ONLY=1 ;;
    --disable-rag) DISABLE_RAG=1 ;;
  esac
done

PASS=0; FAIL=0; WARN=0
ok()   { echo -e "\033[32m[OK]\033[0m   $*"; PASS=$((PASS+1)); }
fail() { echo -e "\033[31m[FAIL]\033[0m $*"; FAIL=$((FAIL+1)); }
warn() { echo -e "\033[33m[WARN]\033[0m $*"; WARN=$((WARN+1)); }

get_env() {
  { grep -E "^$2=" "$1" 2>/dev/null || true; } | tail -n1 | cut -d= -f2- \
    | sed -e 's/\r$//' -e 's/^"//' -e 's/"$//' -e "s/^'//" -e "s/'$//"
}
md5_of() { printf '%s' "$1" | md5sum | awk '{print $1}'; }

# 1. 清理 Windows 上传可能带来的 CRLF
disable_rag_profile() {
  echo "[INFO] 正在停用 OneChat --profile rag..."
  if [ -f "$LC_ENV" ]; then
    if grep -Eq '^[[:space:]]*RAG_API_URL=' "$LC_ENV"; then
      local bak="${LC_ENV}.bak.$(date +%Y%m%d-%H%M%S)"
      cp -p -- "$LC_ENV" "$bak"
      echo "[INFO] 已备份 ${LC_ENV} -> ${bak}"
      local tmp
      tmp="$(mktemp "${LC_ENV}.tmp.XXXXXX")"
      awk '
        /^[[:space:]]*RAG_API_URL=/ {
          if (!note_added) {
            print "# RAG disabled: compliance docs served via policy-query MCP"
            note_added = 1
          }
          print "# " $0
          next
        }
        { print }
      ' "$LC_ENV" > "$tmp"
      chmod --reference="$LC_ENV" "$tmp" 2>/dev/null || chmod 600 "$tmp"
      mv -f -- "$tmp" "$LC_ENV"
      echo "[OK]   已在 $LC_ENV 注释 RAG_API_URL"
    else
      echo "[INFO] $LC_ENV 中未发现启用的 RAG_API_URL，跳过注释"
    fi
  else
    echo "[WARN] 未找到 $LC_ENV，仅尝试停删 RAG 容器"
  fi

  if command -v docker >/dev/null 2>&1 && command -v docker-compose >/dev/null 2>&1; then
    local rag_running
    rag_running="$(docker ps -a --format '{{.Names}}' | grep -E 'librechat-rag-api|librechat-vectordb' || true)"
    if [ -n "$rag_running" ]; then
      docker-compose -f "$SCRIPT_DIR/compose.librechat.yaml" --profile rag stop librechat-rag-api librechat-vectordb || true
      docker-compose -f "$SCRIPT_DIR/compose.librechat.yaml" --profile rag rm -f librechat-rag-api librechat-vectordb || true
      echo "[OK]   已停止并移除 RAG 容器（释放约 1.5–2 GB 内存）"
    else
      echo "[INFO] 未检测到运行中或残留的 RAG 容器"
    fi
  else
    echo "[INFO] 当前环境未检测到 docker/docker-compose，已跳过容器操作"
  fi
  echo "[HINT] 请重启 librechat 容器使配置生效："
  echo "       docker-compose -f compose.librechat.yaml --env-file .env.librechat up -d --force-recreate librechat"
}

if [ "$DISABLE_RAG" -eq 1 ]; then
  disable_rag_profile
  exit 0
fi

if [ "$CHECK_ONLY" -eq 0 ]; then
  for f in compose.librechat.yaml librechat.yaml; do
    [ -f "$f" ] && sed -i 's/\r$//' "$f"
  done
fi

# 2. 自动从已导入镜像提取 openidStrategy.js 并注入 allowInsecureRequests（纯内网 HTTP OIDC 必需）
ensure_oidc_http_patch() {
  local img="$1"
  mkdir -p "$SCRIPT_DIR/patches"
  local target="$SCRIPT_DIR/patches/openidStrategy.js"
  local stamp="$SCRIPT_DIR/patches/.openidStrategy.image_id"
  if ! docker image inspect "$img" >/dev/null 2>&1; then
    echo "[ERROR] 本地尚未导入镜像 $img，请先执行离线包里的 import.sh" >&2
    exit 1
  fi
  local img_id saved_id=""
  img_id=$(docker image inspect --format '{{.Id}}' "$img")
  [ -f "$stamp" ] && saved_id=$(cat "$stamp" 2>/dev/null | tr -d '\r\n' || true)
  if [ -f "$target" ] && grep -q 'allowInsecureRequests' "$target" && [ "$saved_id" = "$img_id" ]; then
    echo "[INFO] 内网 HTTP OIDC 补丁已是当前镜像最新版本: $target"
    return 0
  fi
  if [ -f "$target" ] && [ "$saved_id" != "$img_id" ]; then
    echo "[INFO] 检测到 LibreChat 镜像已更新，正在从新镜像重新提取并生成 openidStrategy.js 补丁..."
  fi
  local cid
  cid=$(docker create "$img")
  trap 'docker rm -f "$cid" >/dev/null 2>&1 || true' RETURN
  docker cp "$cid:/app/api/strategies/openidStrategy.js" "$target"
  if ! grep -q '\[client\.customFetch\]: customFetch,' "$target"; then
    echo "[ERROR] openidStrategy.js 结构与预期不符（上游版本可能已重构），请人工检查 client.discovery 调用点" >&2
    exit 1
  fi
  sed -i 's|\[client\.customFetch\]: customFetch,|&\n        execute: [client.allowInsecureRequests],|' "$target"
  printf '%s\n' "$img_id" > "$stamp"
  echo "[INFO] 已生成内网 HTTP OIDC 补丁: $target"
}

# 2b. 自动将 zh-Hans-overrides.json 合并生成 Rolldown 兼容的简体中文三件套（保留原生「运行代码」等已有词条）
ensure_zh_locale_patch() {
  local img="$1"
  local patches_dir="$SCRIPT_DIR/patches"
  local overrides="$patches_dir/zh-Hans-overrides.json"
  local script="$patches_dir/apply-zh-locale-patch.mjs"
  local locale_dir="$patches_dir/locale"
  local stamp="$locale_dir/.zh-locale.image_id"

  if [ ! -f "$overrides" ] || [ ! -f "$script" ]; then
    echo "[INFO] 未检测到 zh-Hans-overrides.json 或 apply-zh-locale-patch.mjs，跳过简体中文语言包补丁生成"
    return 0
  fi
  if ! docker image inspect "$img" >/dev/null 2>&1; then
    echo "[WARN] 本地尚未导入镜像 $img，跳过简体中文语言包补丁生成"
    return 0
  fi

  mkdir -p "$locale_dir"
  # 若用户误在生成三件套前执行了 docker-compose up，清理 Docker 占位的空目录
  local maybe_dir
  for maybe_dir in "$locale_dir"/locale-zh-Hans.*.js "$locale_dir"/locale-zh-Hans.*.js.gz "$locale_dir"/locale-zh-Hans.*.js.br; do
    if [ -d "$maybe_dir" ]; then
      rmdir "$maybe_dir" 2>/dev/null || true
    fi
  done

  local img_id overrides_md5 script_md5 want_stamp saved_stamp=""
  img_id=$(docker image inspect --format '{{.Id}}' "$img")
  overrides_md5=$(md5sum "$overrides" | awk '{print $1}')
  script_md5=$(md5sum "$script" | awk '{print $1}')
  want_stamp="${img_id}|${overrides_md5}|${script_md5}"
  [ -f "$stamp" ] && saved_stamp=$(cat "$stamp" 2>/dev/null | tr -d '\r\n' || true)

  local existing_js=""
  existing_js=$(find "$locale_dir" -maxdepth 1 -type f -name 'locale-zh-Hans.*.js' | head -n1 || true)
  if [ -n "$existing_js" ] && [ -f "${existing_js}.gz" ] && [ -f "${existing_js}.br" ] && [ "$saved_stamp" = "$want_stamp" ]; then
    echo "[INFO] 简体中文语言包补丁已是当前镜像最新版本: $existing_js"
    return 0
  fi

  echo "[INFO] 正在生成 OneChat 简体中文语言包补丁三件套 (.js / .gz / .br)..."
  docker run --rm \
    --user "$(id -u):$(id -g)" \
    -v "$patches_dir:/work" \
    --entrypoint node \
    "$img" \
    /work/apply-zh-locale-patch.mjs \
    --overrides /work/zh-Hans-overrides.json \
    --out-dir /work/locale
  printf '%s\n' "$want_stamp" > "$stamp"

  local gen_js gen_name
  gen_js=$(find "$locale_dir" -maxdepth 1 -type f -name 'locale-zh-Hans.*.js' | sort | tail -n1 || true)
  if [ -n "$gen_js" ]; then
    gen_name=$(basename "$gen_js")
    if [ -f "$SCRIPT_DIR/compose.librechat.yaml" ] && ! grep -q "$gen_name" "$SCRIPT_DIR/compose.librechat.yaml"; then
      echo "[WARN] 生成的语言包文件名 $gen_name 与 compose.librechat.yaml 中的挂载名不一致，请同步更新 compose.librechat.yaml"
    fi
  fi
}

# 2c. 自动生成纯 HTTP 内网离线静态/Office 预览补丁（仅短路 template==="static"，无 allow-same-origin）
ensure_offline_preview_patch() {
  local img="$1"
  local patches_dir="$SCRIPT_DIR/patches"
  local script="$patches_dir/apply-offline-preview-patch.mjs"
  local out_dir="$patches_dir/offline-preview"
  local stamp="$out_dir/.image_id"
  local static_dir="$SCRIPT_DIR/assets/offline-preview"

  mkdir -p "$static_dir"
  local missing_js=()
  local js_name
  for js_name in jszip.min.js docx-preview.min.js tailwindcss.min.js echarts.min.js chart.umd.min.js lucide.min.js monaco/vs/loader.js; do
    [ -f "$static_dir/$js_name" ] || missing_js+=("$js_name")
  done
  if [ ${#missing_js[@]} -gt 0 ]; then
    echo "[WARN] assets/offline-preview/ 缺少离线静态资源: ${missing_js[*]}（.xlsx/.csv/.pptx 预览不受影响，DOCX 高保真 / 图表图标 / Monaco 代码视图需补齐）"
  fi

  if [ ! -f "$script" ]; then
    echo "[INFO] 未检测到 apply-offline-preview-patch.mjs，跳过离线预览补丁生成"
    return 0
  fi
  if ! docker image inspect "$img" >/dev/null 2>&1; then
    echo "[WARN] 本地尚未导入镜像 $img，跳过离线预览补丁生成"
    return 0
  fi

  mkdir -p "$out_dir"
  # 清理在生成前误执行 docker-compose up 时创建的空目录占位
  local maybe_dir
  for maybe_dir in \
    "$out_dir"/SandboxArtifactTabs.*.js "$out_dir"/SandboxArtifactTabs.*.js.gz "$out_dir"/SandboxArtifactTabs.*.js.br \
    "$out_dir"/code-editor.*.js "$out_dir"/code-editor.*.js.gz "$out_dir"/code-editor.*.js.br; do
    if [ -d "$maybe_dir" ]; then
      rmdir "$maybe_dir" 2>/dev/null || true
    fi
  done

  local img_id script_md5 want_stamp saved_stamp=""
  img_id=$(docker image inspect --format '{{.Id}}' "$img")
  script_md5=$(md5sum "$script" | awk '{print $1}')
  want_stamp="${img_id}|${script_md5}"
  [ -f "$stamp" ] && saved_stamp=$(cat "$stamp" 2>/dev/null | tr -d '\r\n' || true)

  local existing_js="" existing_editor_js=""
  existing_js=$(find "$out_dir" -maxdepth 1 -type f -name 'SandboxArtifactTabs.*.js' | head -n1 || true)
  existing_editor_js=$(find "$out_dir" -maxdepth 1 -type f -name 'code-editor.*.js' | head -n1 || true)
  if [ -n "$existing_js" ] && [ -f "${existing_js}.gz" ] && [ -f "${existing_js}.br" ] \
    && [ -n "$existing_editor_js" ] && [ -f "${existing_editor_js}.gz" ] && [ -f "${existing_editor_js}.br" ] \
    && [ "$saved_stamp" = "$want_stamp" ]; then
    echo "[INFO] 离线预览与代码编辑器补丁已是当前镜像最新版本: $(basename "$existing_js"), $(basename "$existing_editor_js")"
    return 0
  fi

  echo "[INFO] 正在生成 OneChat 离线静态/Office 预览补丁三件套 (.js / .gz / .br)..."
  docker run --rm \
    --user "$(id -u):$(id -g)" \
    -v "$patches_dir:/work" \
    --entrypoint node \
    "$img" \
    /work/apply-offline-preview-patch.mjs \
    --out-dir /work/offline-preview
  printf '%s\n' "$want_stamp" > "$stamp"

  local gen_js gen_name
  for gen_js in \
    "$(find "$out_dir" -maxdepth 1 -type f -name 'SandboxArtifactTabs.*.js' | sort | tail -n1 || true)" \
    "$(find "$out_dir" -maxdepth 1 -type f -name 'code-editor.*.js' | sort | tail -n1 || true)"; do
    if [ -n "$gen_js" ]; then
      gen_name=$(basename "$gen_js")
      if [ -f "$SCRIPT_DIR/compose.librechat.yaml" ] && ! grep -q "$gen_name" "$SCRIPT_DIR/compose.librechat.yaml"; then
        echo "[WARN] 生成的离线补丁文件名 $gen_name 与 compose.librechat.yaml 中的挂载名不一致，请同步更新 compose.librechat.yaml"
      fi
    fi
  done
}

# 2d. 自动生成 OneChat index.html 品牌注入三件套（引入 onechat-brand.css / onechat-brand.js 并洗掉首屏标题）
ensure_brand_patch() {
  local img="$1"
  local patches_dir="$SCRIPT_DIR/patches"
  local script="$patches_dir/apply-brand-patch.mjs"
  local out_dir="$patches_dir/brand"
  local stamp="$out_dir/.image_id"

  if [ ! -f "$script" ]; then
    echo "[INFO] 未检测到 apply-brand-patch.mjs，跳过品牌 index.html 补丁生成"
    return 0
  fi
  if ! docker image inspect "$img" >/dev/null 2>&1; then
    echo "[WARN] 本地尚未导入镜像 $img，跳过品牌 index.html 补丁生成"
    return 0
  fi

  mkdir -p "$out_dir"
  local maybe_dir
  for maybe_dir in "$out_dir"/index.html "$out_dir"/index.html.gz "$out_dir"/index.html.br; do
    if [ -d "$maybe_dir" ]; then
      rmdir "$maybe_dir" 2>/dev/null || true
    fi
  done

  local img_id script_md5 want_stamp saved_stamp=""
  img_id=$(docker image inspect --format '{{.Id}}' "$img")
  script_md5=$(md5sum "$script" | awk '{print $1}')
  want_stamp="${img_id}|${script_md5}"
  [ -f "$stamp" ] && saved_stamp=$(cat "$stamp" 2>/dev/null | tr -d '\r\n' || true)

  if [ -f "$out_dir/index.html" ] && [ -f "$out_dir/index.html.gz" ] && [ -f "$out_dir/index.html.br" ] && [ "$saved_stamp" = "$want_stamp" ]; then
    echo "[INFO] OneChat 品牌 index.html 补丁已是当前镜像最新版本: $out_dir/index.html"
    return 0
  fi

  echo "[INFO] 正在生成 OneChat 品牌 index.html 注入三件套 (.html / .gz / .br)..."
  docker run --rm \
    --user "$(id -u):$(id -g)" \
    -v "$patches_dir:/work" \
    --entrypoint node \
    "$img" \
    /work/apply-brand-patch.mjs \
    --out-dir /work/brand
  printf '%s\n' "$want_stamp" > "$stamp"
}

# 3. 交互式生成 .env.librechat（如果不存在）
generate_env_if_missing() {
  if [ -f "$LC_ENV" ]; then
    echo "[INFO] 检测到已有 $LC_ENV，跳过生成（如需重新生成请先备份或删除该文件）。"
    return 0
  fi

  local default_host=""
  default_host=$(hostname -I 2>/dev/null | awk '{print $1}' || true)
  local default_secret=""
  if [ -f "$RGONE_ENV" ]; then
    default_secret=$(get_env "$RGONE_ENV" OIDC_CLIENT_SECRET || true)
  fi

  read -rp "请输入本机内网 IP（例如 ${default_host:-32.13.26.153}）: " INPUT_HOST
  INPUT_HOST="${INPUT_HOST:-$default_host}"
  read -rp "请输入 One 工作台访问端口（默认 8001，80端口请留空）: " RGONE_PORT
  RGONE_PORT="${RGONE_PORT:-8001}"
  local RGONE_BASE="http://${INPUT_HOST}"
  [ -n "$RGONE_PORT" ] && [ "$RGONE_PORT" != "80" ] && RGONE_BASE="http://${INPUT_HOST}:${RGONE_PORT}"

  echo "[INFO] 大模型推理已切换为 RgOne 内部代理 (${PROXY_CONTAINER}:${PROXY_PORT}) 一人一 Key 模式，无需填写共享 NEW_API_API_KEY。"
  if [ -n "$default_secret" ]; then
    echo "[INFO] 已自动读取 $RGONE_ENV 中的 OIDC_CLIENT_SECRET"
    OIDC_SECRET="$default_secret"
  else
    OIDC_SECRET="$(openssl rand -hex 24)"
    echo "[INFO] 已生成新的 OIDC_CLIENT_SECRET（请同步填入 $RGONE_ENV）"
  fi

  cat > "$LC_ENV" << ENVEOF
# OneChat (LibreChat) 内网离线部署配置（由 setup.sh 自动生成，严禁提交到 Git）

# ===== 品牌与界面 =====
APP_TITLE=OneChat
CUSTOM_FOOTER="OneChat · 如皋农商银行内部智能助手 · [使用指南](${RGONE_BASE}/docs/onechat) · [返回 One 工作台](${RGONE_BASE}) · [问题反馈](${RGONE_BASE}/?feedback=1&from=onechat) · [管理我的 MCP 能力](${RGONE_BASE}/capabilities)"
# 上线前请在 rwpt 核对 LibreChat v0.8.7 镜像内 .env.example 确认 Logo 变量名
APP_LOGO_URL=/assets/onechat-logo.svg
APP_LOGO_DARK_URL=/assets/onechat-logo.svg
APP_ICON_URL=/assets/onechat-logo.svg

# ===== 镜像与端口 =====
LIBRECHAT_IMAGE=ghcr.io/librechat-ai/librechat:v0.8.9
LIBRECHAT_MONGO_IMAGE=mongo:7.0
LIBRECHAT_MEILI_IMAGE=getmeili/meilisearch:v1.12.3
LIBRECHAT_PORT=3080
LIBRECHAT_DATA_DIR=/data/librechat

# ===== 基础安全密钥（自动随机生成） =====
CREDS_KEY=$(openssl rand -hex 32)
CREDS_IV=$(openssl rand -hex 16)
JWT_SECRET=$(openssl rand -hex 32)
JWT_REFRESH_SECRET=$(openssl rand -hex 32)
DOMAIN_CLIENT=http://${INPUT_HOST}:3080
DOMAIN_SERVER=http://${INPUT_HOST}:3080

# ===== 内网纯 HTTP 会话 Cookie 开关（切 HTTPS 后改为 true） =====
SESSION_COOKIE_SECURE=false
TRUST_PROXY=1

# ===== 登录策略：仅走 RgOne OIDC 单点登录 =====
ALLOW_EMAIL_LOGIN=false
ALLOW_REGISTRATION=false
ALLOW_SOCIAL_LOGIN=true
ALLOW_SOCIAL_REGISTRATION=true

# ===== RgOne OIDC Provider 对接 =====
OPENID_ISSUER=${RGONE_BASE}/api/v1/oidc
OPENID_CLIENT_ID=librechat
OPENID_CLIENT_SECRET=${OIDC_SECRET}
OPENID_CALLBACK_URL=/oauth/openid/callback
OPENID_SESSION_SECRET=$(openssl rand -hex 32)
OPENID_SCOPE="openid profile email"
OPENID_USERNAME_CLAIM=preferred_username
OPENID_NAME_CLAIM=name
OPENID_REUSE_TOKENS=true
OPENID_USE_END_SESSION_ENDPOINT=true
OPENID_AUTO_REDIRECT=true
SESSION_EXPIRY=43200000
REFRESH_TOKEN_EXPIRY=604800000
OPENID_REUSE_MAX_SESSION_AGE_MS=21600000
MCP_USER_CONNECTION_IDLE_TIMEOUT=60000
MCP_REGISTRY_CACHE_TTL=30000
OPENID_BUTTON_LABEL="使用 One 工作台统一登录"

# ===== 原生 RBAC 管理员自动映射 =====
OPENID_ADMIN_ROLE=ADMIN
OPENID_ADMIN_ROLE_PARAMETER_PATH=roles
OPENID_ADMIN_ROLE_TOKEN_KIND=id

# ===== 历史对话全文检索 (Meilisearch) =====
SEARCH=true
MEILI_HOST=http://librechat-meilisearch:7700
MEILI_MASTER_KEY=$(openssl rand -hex 16)

# ===== 启用 --profile rag（bge-m3 向量知识库）时取消注释 =====
# RAG_API_URL=http://librechat-rag-api:8000
# EMBEDDINGS_PROVIDER=openai
# RAG_OPENAI_BASEURL=http://30.20.4.144:3001/v1
# RAG_OPENAI_API_KEY=<行内 NewAPI 专用 Embedding Key>
# EMBEDDINGS_MODEL=bge-m3
# CHUNK_SIZE=1500
# CHUNK_OVERLAP=100
# RAG_USE_FULL_CONTEXT=false
# DEBUG_RAG_API=false
ENVEOF
  chmod 600 "$LC_ENV"
  echo "[INFO] 已生成 $LC_ENV"
}

ensure_librechat_env_defaults() {
  if [ ! -f "$LC_ENV" ]; then
    return 0
  fi
  if ! grep -q '^OPENID_USE_END_SESSION_ENDPOINT=' "$LC_ENV"; then
    printf '\n# ===== 双向单点登出 (RP-Initiated SLO) =====\nOPENID_USE_END_SESSION_ENDPOINT=true\n' >> "$LC_ENV"
    echo "[INFO] 已自动为 $LC_ENV 补齐 OPENID_USE_END_SESSION_ENDPOINT=true"
  fi
  if ! grep -q '^MCP_USER_CONNECTION_IDLE_TIMEOUT=' "$LC_ENV"; then
    printf '\n# ===== MCP 工具列表自动刷新托底（默认 15 分钟 -> 60 秒） =====\nMCP_USER_CONNECTION_IDLE_TIMEOUT=60000\n' >> "$LC_ENV"
    echo "[INFO] 已自动为 $LC_ENV 补齐 MCP_USER_CONNECTION_IDLE_TIMEOUT=60000"
  fi
  if ! grep -q '^MCP_REGISTRY_CACHE_TTL=' "$LC_ENV"; then
    printf 'MCP_REGISTRY_CACHE_TTL=30000\n' >> "$LC_ENV"
    echo "[INFO] 已自动为 $LC_ENV 补齐 MCP_REGISTRY_CACHE_TTL=30000"
  fi
  if ! grep -q '^SESSION_EXPIRY=' "$LC_ENV"; then
    printf '\n# ===== 会话生命周期对齐（消除默认 15 分钟边界中途 401） =====\nSESSION_EXPIRY=43200000\n' >> "$LC_ENV"
    echo "[INFO] 已自动为 $LC_ENV 补齐 SESSION_EXPIRY=43200000 (12h)"
  fi
  if ! grep -q '^REFRESH_TOKEN_EXPIRY=' "$LC_ENV"; then
    printf 'REFRESH_TOKEN_EXPIRY=604800000\n' >> "$LC_ENV"
    echo "[INFO] 已自动为 $LC_ENV 补齐 REFRESH_TOKEN_EXPIRY=604800000 (7d)"
  fi
  if ! grep -q '^OPENID_REUSE_MAX_SESSION_AGE_MS=' "$LC_ENV"; then
    printf 'OPENID_REUSE_MAX_SESSION_AGE_MS=21600000\n' >> "$LC_ENV"
    echo "[INFO] 已自动为 $LC_ENV 补齐 OPENID_REUSE_MAX_SESSION_AGE_MS=21600000 (6h)"
  fi
  if ! grep -q '^TRUST_PROXY=' "$LC_ENV"; then
    printf '\n# ===== 反向代理信任层数（LibreChat v0.8.8+ 默认改为 0，置于 Nginx 后必须设为 1） =====\nTRUST_PROXY=1\n' >> "$LC_ENV"
    echo "[INFO] 已自动为 $LC_ENV 补齐 TRUST_PROXY=1"
  fi
  if ! grep -q '^OPENID_AUTO_REDIRECT=' "$LC_ENV"; then
    printf '\n# ===== 首次访问自动跳转 One 工作台 SSO =====\nOPENID_AUTO_REDIRECT=true\n' >> "$LC_ENV"
    echo "[INFO] 已自动为 $LC_ENV 补齐 OPENID_AUTO_REDIRECT=true"
  fi
  # 平滑升级旧版默认 CUSTOM_FOOTER（补充使用指南与问题反馈入口）
  local cur_footer cur_issuer cur_base
  cur_footer=$(get_env "$LC_ENV" CUSTOM_FOOTER || true)
  cur_issuer=$(get_env "$LC_ENV" OPENID_ISSUER || true)
  cur_base="${cur_issuer%/api/v1/oidc}"
  if [ -n "$cur_base" ] && [ "$cur_footer" = "[返回 One 工作台](${cur_base}) · [管理我的 MCP 能力](${cur_base}/capabilities)" ]; then
    local new_footer="OneChat · 如皋农商银行内部智能助手 · [使用指南](${cur_base}/docs/onechat) · [返回 One 工作台](${cur_base}) · [问题反馈](${cur_base}/?feedback=1&from=onechat) · [管理我的 MCP 能力](${cur_base}/capabilities)"
    local tmp_env
    tmp_env="$(mktemp "${LC_ENV}.tmp.XXXXXX")"
    awk -v nf="CUSTOM_FOOTER=\"${new_footer}\"" '
      /^CUSTOM_FOOTER=/ { print nf; next }
      { print }
    ' "$LC_ENV" > "$tmp_env"
    chmod --reference="$LC_ENV" "$tmp_env" 2>/dev/null || chmod 600 "$tmp_env"
    mv -f -- "$tmp_env" "$LC_ENV"
    echo "[INFO] 已平滑升级 $LC_ENV 中的 CUSTOM_FOOTER（新增使用指南与问题反馈直达入口）"
  fi
  local data_dir
  data_dir=$(get_env "$LC_ENV" LIBRECHAT_DATA_DIR || true)
  data_dir="${data_dir:-/data/librechat}"
  mkdir -p "$data_dir/uploads" "$data_dir/images" "$data_dir/logs"
  chown -R 1000:1000 "$data_dir/uploads" "$data_dir/images" "$data_dir/logs" 2>/dev/null || true
}

disable_rag_profile() {
  echo "[INFO] 正在停用 OneChat --profile rag..."
  if [ -f "$LC_ENV" ]; then
    if grep -Eq '^[[:space:]]*RAG_API_URL=' "$LC_ENV"; then
      local bak="${LC_ENV}.bak.$(date +%Y%m%d-%H%M%S)"
      cp -p -- "$LC_ENV" "$bak"
      echo "[INFO] 已备份 ${LC_ENV} -> ${bak}"
      local tmp
      tmp="$(mktemp "${LC_ENV}.tmp.XXXXXX")"
      awk '
        /^[[:space:]]*RAG_API_URL=/ {
          if (!note_added) {
            print "# RAG disabled: compliance docs served via policy-query MCP"
            note_added = 1
          }
          print "# " $0
          next
        }
        { print }
      ' "$LC_ENV" > "$tmp"
      chmod --reference="$LC_ENV" "$tmp" 2>/dev/null || chmod 600 "$tmp"
      mv -f -- "$tmp" "$LC_ENV"
      echo "[OK]   已在 $LC_ENV 注释 RAG_API_URL"
    else
      echo "[INFO] $LC_ENV 中未发现启用的 RAG_API_URL，跳过注释"
    fi
  else
    echo "[WARN] 未找到 $LC_ENV，仅尝试停删 RAG 容器"
  fi

  if command -v docker >/dev/null 2>&1 && command -v docker-compose >/dev/null 2>&1; then
    local rag_running
    rag_running="$(docker ps -a --format '{{.Names}}' | grep -E 'librechat-rag-api|librechat-vectordb' || true)"
    if [ -n "$rag_running" ]; then
      docker-compose -f "$SCRIPT_DIR/compose.librechat.yaml" --profile rag stop librechat-rag-api librechat-vectordb || true
      docker-compose -f "$SCRIPT_DIR/compose.librechat.yaml" --profile rag rm -f librechat-rag-api librechat-vectordb || true
      echo "[OK]   已停止并移除 RAG 容器（释放约 1.5–2 GB 内存）"
    else
      echo "[INFO] 未检测到运行中或残留的 RAG 容器"
    fi
  else
    echo "[INFO] 当前环境未检测到 docker/docker-compose，已跳过容器操作"
  fi
  echo "[HINT] 请重启 librechat 容器使配置生效："
  echo "       docker-compose -f compose.librechat.yaml --env-file .env.librechat up -d --force-recreate librechat"
}

if [ "$DISABLE_RAG" -eq 1 ]; then
  disable_rag_profile
  exit 0
fi

if [ "$CHECK_ONLY" -eq 0 ]; then
  generate_env_if_missing
  ensure_librechat_env_defaults
  LC_IMG_CUR=$(get_env "$LC_ENV" LIBRECHAT_IMAGE || true)
  ensure_oidc_http_patch "${LC_IMG_CUR:-$LC_IMG_DEFAULT}"
  ensure_zh_locale_patch "${LC_IMG_CUR:-$LC_IMG_DEFAULT}"
  ensure_offline_preview_patch "${LC_IMG_CUR:-$LC_IMG_DEFAULT}"
  ensure_brand_patch "${LC_IMG_CUR:-$LC_IMG_DEFAULT}"
fi

# 4. 全量配置与连通性自检（脱敏，绝不打印明文密钥）
echo ""
echo "=== 1. 文件、补丁、品牌资源与 CRLF 检查 ==="
for f in "$SCRIPT_DIR/compose.librechat.yaml" "$SCRIPT_DIR/librechat.yaml" "$LC_ENV" "$SCRIPT_DIR/patches/openidStrategy.js" "$SCRIPT_DIR/assets/onechat-logo.svg" "$SCRIPT_DIR/assets/onechat-brand.css" "$SCRIPT_DIR/assets/onechat-brand.js"; do
  if [ ! -f "$f" ]; then
    fail "缺少文件: $f"
  elif grep -q $'\r' "$f"; then
    fail "存在 CRLF 换行符: $f（执行 sed -i 's/\r$//' $f）"
  else
    ok "文件正常: $f"
  fi
done
grep -q 'allowInsecureRequests' "$SCRIPT_DIR/patches/openidStrategy.js" 2>/dev/null \
  && ok "openidStrategy.js 已启用 allowInsecureRequests" \
  || fail "openidStrategy.js 缺少 allowInsecureRequests 补丁"
CUR_IMG_NAME=$(get_env "$LC_ENV" LIBRECHAT_IMAGE || true); CUR_IMG_NAME="${CUR_IMG_NAME:-$LC_IMG_DEFAULT}"
CUR_IMG_ID=$(docker image inspect --format '{{.Id}}' "$CUR_IMG_NAME" 2>/dev/null || true)
SAVED_PATCH_ID=$(cat "$SCRIPT_DIR/patches/.openidStrategy.image_id" 2>/dev/null | tr -d '\r\n' || true)
if [ -n "$CUR_IMG_ID" ] && [ "$SAVED_PATCH_ID" = "$CUR_IMG_ID" ]; then
  ok "openidStrategy.js 补丁与当前 LibreChat 镜像版本一致"
elif [ -n "$CUR_IMG_ID" ]; then
  fail "openidStrategy.js 补丁版本与当前镜像不一致（升级镜像后请执行 bash setup.sh 自动重打补丁）"
fi
ZH_LOCALE_JS=$(find "$SCRIPT_DIR/patches/locale" -maxdepth 1 -type f -name 'locale-zh-Hans.*.js' 2>/dev/null | head -n1 || true)
if [ -n "$ZH_LOCALE_JS" ] && [ -f "${ZH_LOCALE_JS}.gz" ] && [ -f "${ZH_LOCALE_JS}.br" ]; then
  ok "简体中文语言包三件套就绪: $(basename "$ZH_LOCALE_JS") (+ .gz / .br)"
elif [ -f "$SCRIPT_DIR/patches/zh-Hans-overrides.json" ]; then
  warn "检测到 zh-Hans-overrides.json 但缺少 patches/locale/ 三件套（请执行 bash setup.sh 自动生成）"
fi
OFFLINE_PREVIEW_JS=$(find "$SCRIPT_DIR/patches/offline-preview" -maxdepth 1 -type f -name 'SandboxArtifactTabs.*.js' 2>/dev/null | head -n1 || true)
OFFLINE_EDITOR_JS=$(find "$SCRIPT_DIR/patches/offline-preview" -maxdepth 1 -type f -name 'code-editor.*.js' 2>/dev/null | head -n1 || true)
if [ -n "$OFFLINE_PREVIEW_JS" ] && [ -f "${OFFLINE_PREVIEW_JS}.gz" ] && [ -f "${OFFLINE_PREVIEW_JS}.br" ]; then
  ok "离线静态/Office 预览补丁三件套就绪: $(basename "$OFFLINE_PREVIEW_JS") (+ .gz / .br)"
elif [ -f "$SCRIPT_DIR/patches/apply-offline-preview-patch.mjs" ]; then
  warn "检测到 apply-offline-preview-patch.mjs 但缺少 SandboxArtifactTabs 三件套（请执行 bash setup.sh 自动生成）"
fi
if [ -n "$OFFLINE_EDITOR_JS" ] && [ -f "${OFFLINE_EDITOR_JS}.gz" ] && [ -f "${OFFLINE_EDITOR_JS}.br" ]; then
  ok "Monaco 离线代码编辑器补丁三件套就绪: $(basename "$OFFLINE_EDITOR_JS") (+ .gz / .br)"
elif [ -f "$SCRIPT_DIR/patches/apply-offline-preview-patch.mjs" ]; then
  warn "检测到 apply-offline-preview-patch.mjs 但缺少 code-editor 三件套（请执行 bash setup.sh 自动生成）"
fi
if [ -f "$SCRIPT_DIR/patches/brand/index.html" ] && [ -f "$SCRIPT_DIR/patches/brand/index.html.gz" ] && [ -f "$SCRIPT_DIR/patches/brand/index.html.br" ]; then
  ok "OneChat 品牌 index.html 注入三件套就绪 (index.html + .gz / .br)"
elif [ -f "$SCRIPT_DIR/patches/apply-brand-patch.mjs" ]; then
  warn "检测到 apply-brand-patch.mjs 但缺少 patches/brand/index.html 三件套（请执行 bash setup.sh 自动生成）"
fi
if [ -f "$SCRIPT_DIR/assets/themes/avatars/winter/fast.png" ] && [ -f "$SCRIPT_DIR/assets/themes/ornaments/cny.png" ]; then
  ok "OneChat 四季/节日皮肤素材就绪 (assets/themes/)"
else
  warn "assets/themes/ 缺少四季/节日皮肤素材（如 avatars/winter/fast.png 或 ornaments/cny.png；运行期会自动回退基础头像）"
fi
grep -q "http://${PROXY_CONTAINER}:${PROXY_PORT}/v1" "$SCRIPT_DIR/librechat.yaml" 2>/dev/null \
  && ok "librechat.yaml 已切换至一人一 Key 代理 (${PROXY_CONTAINER}:${PROXY_PORT}/v1)" \
  || fail "librechat.yaml 未指向 http://${PROXY_CONTAINER}:${PROXY_PORT}/v1"
grep -q '/mcp/' "$SCRIPT_DIR/librechat.yaml" 2>/dev/null \
  && ok "librechat.yaml MCP URL 已带末尾斜杠 (/mcp/)" \
  || fail "librechat.yaml MCP URL 缺少末尾斜杠（会被 307 重定向拦截）"
grep -q 'allowedAddresses:' "$SCRIPT_DIR/librechat.yaml" 2>/dev/null \
  && ok "librechat.yaml 已配置 mcpSettings.allowedAddresses" \
  || fail "librechat.yaml 缺少 mcpSettings.allowedAddresses"
grep -q '^  ach:' "$SCRIPT_DIR/librechat.yaml" 2>/dev/null \
  && ok "librechat.yaml MCP 键名已精简为 ach" \
  || warn "librechat.yaml MCP 键名尚未重命名为 ach"
grep -q '^modelSpecs:' "$SCRIPT_DIR/librechat.yaml" 2>/dev/null \
  && ok "librechat.yaml 已配置默认 modelSpecs 预设" \
  || warn "librechat.yaml 缺少 modelSpecs 默认预设"
grep -q 'modelDisplayLabel:' "$SCRIPT_DIR/librechat.yaml" 2>/dev/null \
  && warn "librechat.yaml 仍保留写死的 modelDisplayLabel" \
  || ok "librechat.yaml 已移除写死的 modelDisplayLabel（动态显示真实模型名）"

echo "=== 2. 离线镜像与 tiktoken 缓存 ==="
LC_IMG=$(get_env "$LC_ENV" LIBRECHAT_IMAGE); LC_IMG=${LC_IMG:-$LC_IMG_DEFAULT}
MONGO_IMG=$(get_env "$LC_ENV" LIBRECHAT_MONGO_IMAGE); MONGO_IMG=${MONGO_IMG:-mongo:7.0}
MEILI_IMG=$(get_env "$LC_ENV" LIBRECHAT_MEILI_IMAGE); MEILI_IMG=${MEILI_IMG:-getmeili/meilisearch:v1.12.3}
for img in "$LC_IMG" "$MONGO_IMG" "$MEILI_IMG"; do
  docker image inspect "$img" >/dev/null 2>&1 && ok "镜像已导入: $img" || fail "缺少镜像: $img"
done
if [ -d /data/librechat/tiktoken_cache ] && [ "$(ls -A /data/librechat/tiktoken_cache 2>/dev/null | wc -l)" -gt 0 ]; then
  ok "tiktoken 离线缓存就绪 (/data/librechat/tiktoken_cache)"
else
  warn "tiktoken 缓存目录为空，请确认已执行离线包 import.sh"
fi

# 条件自检：启用 RAG 时校验离线镜像、bge-m3 参数与服务健康
L_RAG_URL=$(get_env "$LC_ENV" RAG_API_URL || true)
if [ -n "$L_RAG_URL" ]; then
  echo "=== 2b. RAG (bge-m3) 条件自检 ==="
  RAG_IMG=$(get_env "$LC_ENV" LIBRECHAT_RAG_IMAGE || true); RAG_IMG=${RAG_IMG:-ghcr.io/danny-avila/librechat-rag-api-dev-lite:latest}
  PGV_IMG=$(get_env "$LC_ENV" LIBRECHAT_PGVECTOR_IMAGE || true); PGV_IMG=${PGV_IMG:-pgvector/pgvector:0.8.0-pg15-trixie}
  for img in "$PGV_IMG" "$RAG_IMG"; do
    docker image inspect "$img" >/dev/null 2>&1 && ok "RAG 镜像已导入: $img" || fail "缺少 RAG 镜像: $img"
  done
  L_RAG_KEY=$(get_env "$LC_ENV" RAG_OPENAI_API_KEY || true)
  L_RAG_BASE=$(get_env "$LC_ENV" RAG_OPENAI_BASEURL || true)
  L_EMB_MODEL=$(get_env "$LC_ENV" EMBEDDINGS_MODEL || true)
  [ -n "$L_RAG_KEY" ] && [[ "$L_RAG_KEY" != *"<"* ]] && ok "RAG_OPENAI_API_KEY 已配置" || fail "RAG_OPENAI_API_KEY 为空或仍为占位符"
  [ -n "$L_RAG_BASE" ] && ok "RAG_OPENAI_BASEURL 已配置: $L_RAG_BASE" || fail "缺少 RAG_OPENAI_BASEURL"
  [ -n "$L_EMB_MODEL" ] && ok "EMBEDDINGS_MODEL 已配置: $L_EMB_MODEL" || fail "缺少 EMBEDDINGS_MODEL"
  RAG_CONTAINER=$(docker ps --format '{{.Names}}' | grep -E 'librechat-rag-api' | head -n1 || true)
  if [ -n "$RAG_CONTAINER" ]; then
    R_CODE=$(docker exec "$RAG_CONTAINER" python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/health', timeout=3).status)" 2>/dev/null || echo "000")
    [ "$R_CODE" = "200" ] && ok "RAG API /health 探活通过 (HTTP 200)" || fail "RAG API /health 异常 (HTTP $R_CODE)"
  else
    warn "RAG_API_URL 未注释但 RAG 容器未运行（如需停用执行 bash setup.sh --disable-rag；如需启动执行 docker-compose -f compose.librechat.yaml --env-file .env.librechat --profile rag up -d）"
  fi
fi

echo "=== 3. 三方 .env 对齐与密钥格式（脱敏） ==="
R_OIDC_ON=$(get_env "$RGONE_ENV" OIDC_ENABLED || true)
R_ISSUER=$(get_env "$RGONE_ENV" OIDC_ISSUER_URL || true)
R_CID=$(get_env "$RGONE_ENV" OIDC_CLIENT_ID || true)
R_CSEC=$(get_env "$RGONE_ENV" OIDC_CLIENT_SECRET || true)
R_REDIR=$(get_env "$RGONE_ENV" OIDC_REDIRECT_URIS || true)
R_JWT=$(get_env "$RGONE_ENV" JWT_SECRET || true)
R_PSEC=$(get_env "$RGONE_ENV" INTERNAL_PROXY_SECRET || true)
A_JWT=$(get_env "$ACH_ENV" HUB_RGONE_JWT_SECRET || true)

L_ISSUER=$(get_env "$LC_ENV" OPENID_ISSUER || true)
L_CID=$(get_env "$LC_ENV" OPENID_CLIENT_ID || true)
L_CSEC=$(get_env "$LC_ENV" OPENID_CLIENT_SECRET || true)
L_CB=$(get_env "$LC_ENV" OPENID_CALLBACK_URL || true)
L_DS=$(get_env "$LC_ENV" DOMAIN_SERVER || true)
L_SESS=$(get_env "$LC_ENV" OPENID_SESSION_SECRET || true)
L_CKEY=$(get_env "$LC_ENV" CREDS_KEY || true)
L_CIV=$(get_env "$LC_ENV" CREDS_IV || true)
L_MEILI=$(get_env "$LC_ENV" MEILI_MASTER_KEY || true)
L_COOKIE=$(get_env "$LC_ENV" SESSION_COOKIE_SECURE || true)
L_ADMIN_ROLE=$(get_env "$LC_ENV" OPENID_ADMIN_ROLE || true)
L_TITLE=$(get_env "$LC_ENV" APP_TITLE || true)
L_SLO=$(get_env "$LC_ENV" OPENID_USE_END_SESSION_ENDPOINT || true)
L_AUTO_REDIR=$(get_env "$LC_ENV" OPENID_AUTO_REDIRECT || true)
L_MCP_IDLE=$(get_env "$LC_ENV" MCP_USER_CONNECTION_IDLE_TIMEOUT || true)
L_MCP_TTL=$(get_env "$LC_ENV" MCP_REGISTRY_CACHE_TTL || true)
L_SESSION_EXP=$(get_env "$LC_ENV" SESSION_EXPIRY || true)
L_OIDC_MAX_AGE=$(get_env "$LC_ENV" OPENID_REUSE_MAX_SESSION_AGE_MS || true)

[ "$R_OIDC_ON" = "true" ] && ok "RgOne OIDC_ENABLED=true" || fail "RgOne OIDC_ENABLED 不是 true"
[ ${#R_PSEC} -ge 16 ] && ok "RgOne INTERNAL_PROXY_SECRET 已配置" || fail "RgOne .env 缺少或过短 INTERNAL_PROXY_SECRET"
[ -n "$R_ISSUER" ] && [ "$R_ISSUER" = "$L_ISSUER" ] && ok "OIDC Issuer 两端一致: $L_ISSUER" || fail "Issuer 不一致: RgOne='$R_ISSUER' vs LC='$L_ISSUER'"
[ -n "$R_CID" ] && [ "$R_CID" = "$L_CID" ] && ok "OIDC Client ID 两端一致: $L_CID" || fail "Client ID 不一致"
[ -n "$R_CSEC" ] && [ "$(md5_of "$R_CSEC")" = "$(md5_of "$L_CSEC")" ] && ok "OIDC Client Secret 两端一致" || fail "OIDC Client Secret 为空或不一致"
[ "$L_CB" = "/oauth/openid/callback" ] && ok "OPENID_CALLBACK_URL 为相对路径" || fail "OPENID_CALLBACK_URL 必须为 /oauth/openid/callback"
EXPECTED_CB="${L_DS%/}${L_CB}"
echo ",$R_REDIR," | grep -q ",$EXPECTED_CB," && ok "RgOne OIDC_REDIRECT_URIS 包含 $EXPECTED_CB" || fail "RgOne OIDC_REDIRECT_URIS 未包含 $EXPECTED_CB"
[ -n "$R_JWT" ] && [ "$(md5_of "$R_JWT")" = "$(md5_of "$A_JWT")" ] && ok "RgOne JWT_SECRET 与 ACH HUB_RGONE_JWT_SECRET 一致" || fail "RgOne 与 ACH 的 JWT_SECRET 不一致"
[[ "$L_DS" == http://* ]] && [ "$L_COOKIE" = "false" ] && ok "HTTP 模式已配置 SESSION_COOKIE_SECURE=false" || { [[ "$L_DS" == https://* ]] && ok "HTTPS 模式" || fail "HTTP 模式必须设置 SESSION_COOKIE_SECURE=false"; }
[[ "$L_CKEY" =~ ^[0-9a-fA-F]{64}$ ]] && ok "CREDS_KEY 格式正确 (64 hex)" || fail "CREDS_KEY 必须为 64 位 hex"
[[ "$L_CIV"  =~ ^[0-9a-fA-F]{32}$ ]] && ok "CREDS_IV 格式正确 (32 hex)"  || fail "CREDS_IV 必须为 32 位 hex"
[ ${#L_SESS} -ge 16 ] && ok "OPENID_SESSION_SECRET 已配置" || fail "缺少 OPENID_SESSION_SECRET"
[ ${#L_MEILI} -ge 16 ] && [[ "$L_MEILI" != *"<"* ]] && ok "MEILI_MASTER_KEY 已配置" || fail "MEILI_MASTER_KEY 无效"
[ "$L_ADMIN_ROLE" = "ADMIN" ] && ok "OPENID_ADMIN_ROLE=ADMIN 已配置（原生 RBAC）" || warn "建议配置 OPENID_ADMIN_ROLE=ADMIN"
[ "$L_SLO" = "true" ] && ok "OPENID_USE_END_SESSION_ENDPOINT=true 已配置（双向单点登出）" || warn "建议配置 OPENID_USE_END_SESSION_ENDPOINT=true 以启用双向单点登出"
[ "$L_AUTO_REDIR" = "true" ] && ok "OPENID_AUTO_REDIRECT=true 已配置（自动跳转 SSO 登录）" || warn "建议配置 OPENID_AUTO_REDIRECT=true 以开启首次访问自动跳转 One 工作台 SSO"
[ -n "$L_MCP_IDLE" ] && [ "$L_MCP_IDLE" -le 120000 ] 2>/dev/null && ok "MCP_USER_CONNECTION_IDLE_TIMEOUT=${L_MCP_IDLE}ms（工具列表快速刷新）" || warn "建议配置 MCP_USER_CONNECTION_IDLE_TIMEOUT=60000（默认 15 分钟过长）"
[ -n "$L_MCP_TTL" ] && [ "$L_MCP_TTL" -le 60000 ] 2>/dev/null && ok "MCP_REGISTRY_CACHE_TTL=${L_MCP_TTL}ms（注册表快速刷新）" || warn "建议配置 MCP_REGISTRY_CACHE_TTL=30000"
[ -n "$L_SESSION_EXP" ] && [ "$L_SESSION_EXP" -ge 3600000 ] 2>/dev/null && ok "SESSION_EXPIRY=${L_SESSION_EXP}ms（会话生命周期已对齐）" || warn "建议配置 SESSION_EXPIRY=43200000 (12h)"
[ -n "$L_OIDC_MAX_AGE" ] && [ "$L_OIDC_MAX_AGE" -ge 3600000 ] 2>/dev/null && ok "OPENID_REUSE_MAX_SESSION_AGE_MS=${L_OIDC_MAX_AGE}ms（避免 15 分钟中途 401）" || warn "建议配置 OPENID_REUSE_MAX_SESSION_AGE_MS=21600000 (6h)"
[ "$L_TITLE" = "OneChat" ] && ok "APP_TITLE=OneChat" || warn "APP_TITLE 当前为 '${L_TITLE:-未配置}'，建议设为 OneChat"

echo "=== 4. 活体接口、内网代理隔离与鉴权检查 ==="
docker network inspect rgone-shared-net >/dev/null 2>&1 && ok "共享网络 rgone-shared-net 存在" || fail "缺少网络 rgone-shared-net"
if curl -fsS --max-time 5 "${L_ISSUER}/.well-known/openid-configuration" | grep -q '"refresh_token"'; then
  ok "OIDC Discovery 可访问且支持 refresh_token"
else
  fail "OIDC Discovery 不可访问或 RgOne 版本未包含 refresh_token 支持"
fi
curl -fsS --max-time 5 "${L_ISSUER}/jwks" | grep -q '"keys"' && ok "OIDC JWKS 可访问" || fail "OIDC JWKS 不可访问"

# 宿主机不得直连内部代理端口 8089
HOST_PROXY_CODE=$(curl -s -o /dev/null -w "%{http_code}" --max-time 2 "http://127.0.0.1:${PROXY_PORT}/v1/models" 2>/dev/null || true)
HOST_PROXY_CODE="${HOST_PROXY_CODE:-000}"
if [ "$HOST_PROXY_CODE" = "000" ]; then
  ok "宿主机 127.0.0.1:${PROXY_PORT} 不可达（内部端口隔离正常）"
else
  fail "宿主机 127.0.0.1:${PROXY_PORT} 可达 (HTTP $HOST_PROXY_CODE)，请立即移除宿主机端口映射"
fi

# 内网容器无 Token 访问 rgone-nginx-1:8089 必须返回 401
LC_CONTAINER=$(docker ps --format '{{.Names}}' | grep -E 'librechat-librechat-1$|^librechat$' | head -n1 || true)
if [ -n "$LC_CONTAINER" ]; then
  P_CODE=$(docker exec "$LC_CONTAINER" node -e "fetch('http://${PROXY_CONTAINER}:${PROXY_PORT}/v1/models').then(r=>console.log(r.status)).catch(()=>console.log('000'))" 2>/dev/null || echo "000")
  if [ "$P_CODE" = "401" ]; then
    ok "内网 ${PROXY_CONTAINER}:${PROXY_PORT} 无 Token 返回 401（auth_request 生效）"
  else
    fail "内网 ${PROXY_CONTAINER}:${PROXY_PORT} 无 Token 返回 HTTP $P_CODE（预期 401）"
  fi
elif docker inspect "$PROXY_CONTAINER" >/dev/null 2>&1; then
  P_CODE=$({ docker exec "$PROXY_CONTAINER" wget -S -O /dev/null "http://127.0.0.1:${PROXY_PORT}/v1/models" 2>&1 || true; } | awk '/HTTP\//{print $2}' | tail -n1)
  if [ "$P_CODE" = "401" ]; then
    ok "${PROXY_CONTAINER} 本地 ${PROXY_PORT} 无 Token 返回 401（auth_request 生效）"
  else
    fail "${PROXY_CONTAINER} 本地 ${PROXY_PORT} 无 Token 返回 HTTP ${P_CODE:-000}（预期 401）"
  fi
else
  warn "未检测到 ${PROXY_CONTAINER} 或 LibreChat 运行容器，跳过 8089 活体鉴权探测"
fi

echo "==============================="
echo "检查完成: PASS=$PASS  WARN=$WARN  FAIL=$FAIL"
if [ "$FAIL" -eq 0 ]; then
  echo ""
  echo "全部通过！可直接启动："
  echo "  docker-compose -f compose.librechat.yaml --env-file .env.librechat up -d"
else
  exit 1
fi
