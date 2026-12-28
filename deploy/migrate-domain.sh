#!/usr/bin/env bash
# 三端一键域名迁移脚本（RgOne / OneChat / AI Capability Hub）
# 用法：
#   bash deploy/migrate-domain.sh --check [选项]   # 默认只读预演，不修改任何文件
#   bash deploy/migrate-domain.sh --apply [选项]   # 备份后幂等更新三端配置
#
# 常用选项：
#   --rgone-url <url>        One 工作台访问地址（默认 http://one.rg）
#   --onechat-url <url>      OneChat 访问地址（默认 http://chat.rg）
#   --host-ip <ip>           可选：生成 compose.extra-hosts.yaml 供容器内解析域名（如 32.13.26.153）
#   --keep-legacy-ip <host>  可选：过渡期保留旧回调，例如 32.13.26.153:3080
#   --rgone-env <path>       RgOne .env 路径（默认 /home/projects/rgone/.env）
#   --lc-dir <path>          OneChat 部署目录（默认 /home/projects/librechat）
#   --ach-env <path>         ACH .env 路径（默认 /home/projects/ai-capability-hub/.env）

set -euo pipefail

MODE="check"
RGONE_URL="http://one.rg"
ONECHAT_URL="http://chat.rg"
HOST_IP=""
KEEP_LEGACY_IP=""
RGONE_ENV="/home/projects/rgone/.env"
LC_DIR="/home/projects/librechat"
ACH_ENV="/home/projects/ai-capability-hub/.env"

usage() {
  sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
}

while (( $# > 0 )); do
  case "$1" in
    --check) MODE="check"; shift ;;
    --apply) MODE="apply"; shift ;;
    --rgone-url) RGONE_URL="${2:?--rgone-url 需要参数}"; shift 2 ;;
    --onechat-url) ONECHAT_URL="${2:?--onechat-url 需要参数}"; shift 2 ;;
    --host-ip) HOST_IP="${2:?--host-ip 需要参数}"; shift 2 ;;
    --keep-legacy-ip) KEEP_LEGACY_IP="${2:?--keep-legacy-ip 需要参数}"; shift 2 ;;
    --rgone-env) RGONE_ENV="${2:?--rgone-env 需要参数}"; shift 2 ;;
    --lc-dir) LC_DIR="${2:?--lc-dir 需要参数}"; shift 2 ;;
    --ach-env) ACH_ENV="${2:?--ach-env 需要参数}"; shift 2 ;;
    -h|--help) usage; exit 0 ;;
    *) echo "ERROR: 未知参数: $1" >&2; usage >&2; exit 2 ;;
  esac
done

strip_trailing_slash() {
  local v="$1"
  while [[ "$v" == */ ]]; do v="${v%/}"; done
  printf '%s' "$v"
}

extract_hostname() {
  local url="$1"
  local rest="${url#*://}"
  rest="${rest%%/*}"
  rest="${rest%%:*}"
  printf '%s' "$rest"
}

validate_http_url() {
  local label="$1" url="$2"
  if [[ ! "$url" =~ ^https?://[A-Za-z0-9._-]+(:[0-9]{1,5})?$ ]]; then
    echo "ERROR: ${label} 格式非法（仅允许 http(s)://host[:port]）: $url" >&2
    exit 2
  fi
}

RGONE_URL="$(strip_trailing_slash "$RGONE_URL")"
ONECHAT_URL="$(strip_trailing_slash "$ONECHAT_URL")"
validate_http_url "--rgone-url" "$RGONE_URL"
validate_http_url "--onechat-url" "$ONECHAT_URL"

RGONE_HOST="$(extract_hostname "$RGONE_URL")"
ONECHAT_HOST="$(extract_hostname "$ONECHAT_URL")"
OIDC_ISSUER="${RGONE_URL}/api/v1/oidc"
OIDC_REDIRECT="${ONECHAT_URL}/oauth/openid/callback"
if [[ -n "$KEEP_LEGACY_IP" ]]; then
  LEGACY_CLEAN="$(strip_trailing_slash "$KEEP_LEGACY_IP")"
  if [[ "$LEGACY_CLEAN" =~ ^https?:// ]]; then
    LEGACY_CB="${LEGACY_CLEAN}/oauth/openid/callback"
  else
    LEGACY_CB="http://${LEGACY_CLEAN}/oauth/openid/callback"
  fi
  if [[ "$LEGACY_CB" != "$OIDC_REDIRECT" ]]; then
    OIDC_REDIRECT="${OIDC_REDIRECT},${LEGACY_CB}"
  fi
fi

if [[ -n "$HOST_IP" && ! "$HOST_IP" =~ ^[0-9]{1,3}(\.[0-9]{1,3}){3}$ ]]; then
  echo "ERROR: --host-ip 必须是合法 IPv4 地址: $HOST_IP" >&2
  exit 2
fi

STAMP="$(date +%Y%m%d-%H%M%S)"
CHANGES_COUNT=0

get_env_val() {
  local file="$1" key="$2"
  awk -v k="$key" '
    /^[[:space:]]*(#|$)/ { next }
    {
      line = $0
      sub(/\r$/, "", line)
      idx = index(line, "=")
      if (idx == 0) next
      name = substr(line, 1, idx - 1)
      gsub(/[[:space:]]+$/, "", name)
      if (name != k) next
      val = substr(line, idx + 1)
      found = val
    }
    END { printf "%s", found }
  ' "$file"
}

has_env_key() {
  local file="$1" key="$2"
  grep -Eq "^[[:space:]]*${key}=" "$file"
}

backup_once() {
  local file="$1"
  local bak="${file}.bak.${STAMP}"
  if [[ ! -e "$bak" ]]; then
    cp -p -- "$file" "$bak"
    echo "  [BACKUP] $bak"
  fi
}

upsert_env_key() {
  local file="$1" key="$2" new_val="$3"
  local old_val=""
  local existed=0
  if has_env_key "$file" "$key"; then
    existed=1
    old_val="$(get_env_val "$file" "$key")"
  fi
  if (( existed == 1 )) && [[ "$old_val" == "$new_val" ]]; then
    echo "  [KEEP]   ${key}=${new_val}"
    return 0
  fi
  CHANGES_COUNT=$((CHANGES_COUNT + 1))
  if (( existed == 1 )); then
    echo "  [UPDATE] ${key}: ${old_val}  -->  ${new_val}"
  else
    echo "  [ADD]    ${key}=${new_val}"
  fi
  if [[ "$MODE" != "apply" ]]; then
    return 0
  fi
  local tmp
  tmp="$(mktemp "${file}.tmp.XXXXXX")"
  awk -v k="$key" -v v="$new_val" '
    {
      sub(/\r$/, "", $0)
      idx = index($0, "=")
      if (idx > 0 && $0 !~ /^[[:space:]]*#/) {
        name = substr($0, 1, idx - 1)
        gsub(/[[:space:]]+$/, "", name)
        if (name == k) {
          if (!written) {
            print k "=" v
            written = 1
          }
          next
        }
      }
      print $0
    }
    END {
      if (!written) print k "=" v
    }
  ' "$file" > "$tmp"
  chmod --reference="$file" "$tmp" 2>/dev/null || chmod 600 "$tmp"
  mv -f -- "$tmp" "$file"
}

echo "=== 域名迁移脚本 (模式: ${MODE}) ==="
echo "  RgOne URL   : ${RGONE_URL}"
echo "  OneChat URL : ${ONECHAT_URL}"
echo "  OIDC Issuer : ${OIDC_ISSUER}"
echo "  RedirectURI : ${OIDC_REDIRECT}"
[[ -n "$HOST_IP" ]] && echo "  Host IP 映射: ${RGONE_HOST} / ${ONECHAT_HOST} -> ${HOST_IP}"
echo ""

# 1. RgOne .env
echo "--- [1/3] RgOne: ${RGONE_ENV} ---"
if [[ -f "$RGONE_ENV" ]]; then
  [[ "$MODE" == "apply" ]] && backup_once "$RGONE_ENV"
  upsert_env_key "$RGONE_ENV" "RGONE_PUBLIC_URL" "$RGONE_URL"
  upsert_env_key "$RGONE_ENV" "ONECHAT_PUBLIC_URL" "$ONECHAT_URL"
  upsert_env_key "$RGONE_ENV" "ONECHAT_SERVER_NAME" "$ONECHAT_HOST"
  upsert_env_key "$RGONE_ENV" "OIDC_ISSUER_URL" "$OIDC_ISSUER"
  upsert_env_key "$RGONE_ENV" "OIDC_REDIRECT_URIS" "$OIDC_REDIRECT"

  RGONE_DIR="$(dirname "$RGONE_ENV")"
  NGINX_TPL="${RGONE_DIR}/nginx.conf.template"
  NGINX_CONF="${RGONE_DIR}/nginx.conf"
  if [[ -f "$NGINX_TPL" ]]; then
    if [[ "$MODE" == "check" ]]; then
      echo "  [RENDER] 将基于 ${NGINX_TPL} 安全重渲染 ${NGINX_CONF}（CAPABILITY_HUB_UPSTREAM / INTERNAL_PROXY_SECRET / ONECHAT_SERVER_NAME）"
    elif command -v envsubst >/dev/null 2>&1; then
      CAP_UPSTREAM="$(get_env_val "$RGONE_ENV" "CAPABILITY_HUB_UPSTREAM")"
      CAP_UPSTREAM="${CAP_UPSTREAM:-hub-core:8080}"
      PROXY_SECRET="$(get_env_val "$RGONE_ENV" "INTERNAL_PROXY_SECRET")"
      OC_SERVER_NAME="$(get_env_val "$RGONE_ENV" "ONECHAT_SERVER_NAME")"
      OC_SERVER_NAME="${OC_SERVER_NAME:-$ONECHAT_HOST}"
      if [[ -z "$PROXY_SECRET" ]]; then
        echo "  [WARN]   INTERNAL_PROXY_SECRET 为空，渲染后 OneChat 一人一 Key 内部代理将无法鉴权，请检查 ${RGONE_ENV}"
      fi
      [[ -f "$NGINX_CONF" ]] && backup_once "$NGINX_CONF"
      tmp_nginx="$(mktemp "${NGINX_CONF}.tmp.XXXXXX")"
      CAPABILITY_HUB_UPSTREAM="$CAP_UPSTREAM" \
      INTERNAL_PROXY_SECRET="$PROXY_SECRET" \
      ONECHAT_SERVER_NAME="$OC_SERVER_NAME" \
        envsubst '${CAPABILITY_HUB_UPSTREAM} ${INTERNAL_PROXY_SECRET} ${ONECHAT_SERVER_NAME}' \
        < "$NGINX_TPL" > "$tmp_nginx"
      chmod 600 "$tmp_nginx"
      mv -f -- "$tmp_nginx" "$NGINX_CONF"
      echo "  [RENDER] 已安全重渲染 ${NGINX_CONF} (chmod 600, ONECHAT_SERVER_NAME=${OC_SERVER_NAME}, CAPABILITY_HUB_UPSTREAM=${CAP_UPSTREAM})"
    else
      echo "  [WARN]   未检测到 envsubst，跳过自动重渲染 ${NGINX_CONF}，请手动执行 bash install.sh app"
    fi
  fi
else
  echo "  [SKIP] 文件不存在: ${RGONE_ENV}"
fi

# 2. OneChat .env.librechat + 可选 compose.extra-hosts.yaml
LC_ENV="${LC_DIR}/.env.librechat"
EXTRA_HOSTS_FILE="${LC_DIR}/compose.extra-hosts.yaml"
OLD_OPENID_ISSUER=""
echo ""
echo "--- [2/3] OneChat: ${LC_ENV} ---"
if [[ -f "$LC_ENV" ]]; then
  if has_env_key "$LC_ENV" "OPENID_ISSUER"; then
    OLD_OPENID_ISSUER="$(get_env_val "$LC_ENV" "OPENID_ISSUER")"
  fi
  [[ "$MODE" == "apply" ]] && backup_once "$LC_ENV"
  upsert_env_key "$LC_ENV" "DOMAIN_CLIENT" "$ONECHAT_URL"
  upsert_env_key "$LC_ENV" "DOMAIN_SERVER" "$ONECHAT_URL"
  upsert_env_key "$LC_ENV" "OPENID_ISSUER" "$OIDC_ISSUER"
  upsert_env_key "$LC_ENV" "CUSTOM_FOOTER" "\"[返回 One 工作台](${RGONE_URL}) · [管理我的 MCP 能力](${RGONE_URL}/capabilities)\""
  if [[ -n "$HOST_IP" ]]; then
    upsert_env_key "$LC_ENV" "RGONE_EXTRA_HOST" "${RGONE_HOST}:${HOST_IP}"
    upsert_env_key "$LC_ENV" "ONECHAT_EXTRA_HOST" "${ONECHAT_HOST}:${HOST_IP}"
    echo "  [EXTRA]  将生成 ${EXTRA_HOSTS_FILE} (${RGONE_HOST}:${HOST_IP}, ${ONECHAT_HOST}:${HOST_IP})"
    if [[ "$MODE" == "apply" ]]; then
      [[ -f "$EXTRA_HOSTS_FILE" ]] && backup_once "$EXTRA_HOSTS_FILE"
      cat > "$EXTRA_HOSTS_FILE" <<EOF
# 由 RgOne deploy/migrate-domain.sh 自动生成：容器内静态域名映射
services:
  librechat:
    extra_hosts:
      - "${RGONE_HOST}:${HOST_IP}"
      - "${ONECHAT_HOST}:${HOST_IP}"
EOF
    fi
  fi
else
  echo "  [SKIP] 文件不存在: ${LC_ENV}"
fi

# 3. ACH .env
echo ""
echo "--- [3/3] AI Capability Hub: ${ACH_ENV} ---"
if [[ -f "$ACH_ENV" ]]; then
  [[ "$MODE" == "apply" ]] && backup_once "$ACH_ENV"
  upsert_env_key "$ACH_ENV" "HUB_PUBLIC_MCP_URL" "${RGONE_URL}/mcp"
  if has_env_key "$ACH_ENV" "HUB_PUBLIC_ARTIFACTS_URL"; then
    upsert_env_key "$ACH_ENV" "HUB_PUBLIC_ARTIFACTS_URL" "${RGONE_URL}/mcp-artifacts"
  fi
  if has_env_key "$ACH_ENV" "RGONE_OIDC_ISSUER"; then
    upsert_env_key "$ACH_ENV" "RGONE_OIDC_ISSUER" "$OIDC_ISSUER"
  fi
else
  echo "  [SKIP] 文件不存在: ${ACH_ENV}"
fi

echo ""
if [[ "$MODE" == "check" ]]; then
  echo "预演完成：检测到 ${CHANGES_COUNT} 处待更新（未写入任何文件）。确认无误后加 --apply 执行。"
  if [[ -n "$OLD_OPENID_ISSUER" && "$OLD_OPENID_ISSUER" != "$OIDC_ISSUER" ]]; then
    echo ""
    echo "  4) 迁移后请同步更新 OneChat MongoDB 存量用户 openidIssuer（避免 stored openidIssuer does not match token issuer）:"
    echo "     cd \"${LC_DIR}\" && docker-compose -f compose.librechat.yaml --env-file .env.librechat exec -T librechat-mongodb mongosh LibreChat --eval 'db.users.updateMany({openidIssuer: \"${OLD_OPENID_ISSUER}\"}, {\$set: {openidIssuer: \"${OIDC_ISSUER}\"}})'"
  fi
else
  echo "更新完成：共写入 ${CHANGES_COUNT} 处变更。"
  echo ""
  echo "请按以下步骤依次重启生效（注意使用带连字符的 docker-compose）："
  echo "  1) RgOne:"
  echo "     cd \"$(dirname "$RGONE_ENV")\" && docker-compose up -d --force-recreate backend nginx"
  echo "  2) AI Capability Hub:"
  echo "     cd \"$(dirname "$ACH_ENV")\" && docker-compose -f docker-compose.yml -f docker-compose.prod.yml up -d --force-recreate hub-core"
  if [[ -n "$HOST_IP" ]]; then
    echo "  3) OneChat (含 extra_hosts 覆盖):"
    echo "     cd \"${LC_DIR}\" && docker-compose -f compose.librechat.yaml -f compose.extra-hosts.yaml --env-file .env.librechat up -d --force-recreate librechat"
  else
    echo "  3) OneChat:"
    echo "     cd \"${LC_DIR}\" && docker-compose -f compose.librechat.yaml --env-file .env.librechat up -d --force-recreate librechat"
  fi
  if [[ -n "$OLD_OPENID_ISSUER" && "$OLD_OPENID_ISSUER" != "$OIDC_ISSUER" ]]; then
    echo "  4) OneChat MongoDB 存量用户 openidIssuer 迁移（避免 stored openidIssuer does not match token issuer）:"
    echo "     cd \"${LC_DIR}\" && docker-compose -f compose.librechat.yaml --env-file .env.librechat exec -T librechat-mongodb mongosh LibreChat --eval 'db.users.updateMany({openidIssuer: \"${OLD_OPENID_ISSUER}\"}, {\$set: {openidIssuer: \"${OIDC_ISSUER}\"}})'"
  fi
fi
