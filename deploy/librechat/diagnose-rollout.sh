#!/usr/bin/env bash
set -euo pipefail

# OneChat（LibreChat）信贷管理部推广前只读一键体检脚本
# 严格只读 + 严格脱敏（绝不打印任何 Secret / Token / Password / API Key 原值）
# 用法：bash deploy/librechat/diagnose-rollout.sh [--emp <工号>] [--config /home/projects/librechat/librechat.yaml]

EMP_NO=""
LIBRECHAT_CONFIG="/home/projects/librechat/librechat.yaml"
NGINX_CONTAINER="rgone-nginx-1"
HUB_CORE_CONTAINER="ai-capability-hub-hub-core-1"
LIBRECHAT_CONTAINER="librechat-librechat-1"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --emp)
      EMP_NO="${2:-}"
      shift 2
      ;;
    --config)
      LIBRECHAT_CONFIG="${2:-}"
      shift 2
      ;;
    -h|--help)
      echo "用法: bash $0 [--emp <工号>] [--config <librechat.yaml路径>]"
      exit 0
      ;;
    *)
      echo "[WARN] 忽略未知参数: $1" >&2
      shift
      ;;
  esac
done

redact_stream() {
  # 屏蔽常见密钥/令牌/密码字段值，防止日志贴出时泄露凭据
  sed -E \
    -e 's/((api[_-]?key|secret|token|password|authorization|bearer)[[:space:]]*[:=][[:space:]]*)([^"'"'"' ,}]+)/\1***REDACTED***/Ig' \
    -e 's/(Bearer[[:space:]]+)[A-Za-z0-9._~+/-]+=*/\1***REDACTED***/Ig' \
    -e 's/(sk-[A-Za-z0-9_-]{6})[A-Za-z0-9_-]+/\1***REDACTED***/g'
}

section() {
  echo ""
  echo "======================================================================"
  echo "$1"
  echo "======================================================================"
}

section "1. 宿主机资源（CPU / Load / 内存 / Swap / 磁盘）"
uptime || true
free -h || true
df -h /data / 2>/dev/null || df -h / || true
swapon --show 2>/dev/null || echo "(no swap active)"

section "2. 容器实时水位与重启/OOM 状态"
if command -v docker >/dev/null 2>&1; then
  docker stats --no-stream --format "table {{.Name}}\t{{.CPUPerc}}\t{{.MemUsage}}\t{{.MemPerc}}" || true
  echo ""
  echo "--- RestartCount / OOMKilled / MemoryLimit ---"
  running_ids="$(docker ps -q || true)"
  if [[ -n "${running_ids}" ]]; then
    docker inspect --format '{{.Name}} | status={{.State.Status}} | restarts={{.RestartCount}} | oom={{.State.OOMKilled}} | mem_limit_bytes={{.HostConfig.Memory}}' ${running_ids} | sed 's|^/||' || true
  else
    echo "(no running containers)"
  fi
else
  echo "[WARN] docker 命令不可用"
fi

section "3. OneChat 当前配置核查（已脱敏）"
if [[ -f "${LIBRECHAT_CONFIG}" ]]; then
  echo "配置文件: ${LIBRECHAT_CONFIG}"
  redact_stream < "${LIBRECHAT_CONFIG}" | grep -nE '^(version|fileConfig|interface|endpoints|modelSpecs|mcpServers|mcpSettings):|^[[:space:]]+(fileLimit|fileSizeLimit|totalSizeLimit|agents|modelSelect|default|titleModel|name|label|mcpServers|url|startup|allowedAddresses):|^[[:space:]]+- ' | head -n 120 || true
else
  echo "[WARN] 未找到配置文件: ${LIBRECHAT_CONFIG}"
fi

section "4. Nginx 并发与超时核查（${NGINX_CONTAINER}）"
if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' | grep -qx "${NGINX_CONTAINER}"; then
  docker exec "${NGINX_CONTAINER}" sh -c '
    grep -rnE "worker_connections|proxy_read_timeout|proxy_send_timeout|client_max_body_size|listen[[:space:]]+8089" /etc/nginx/nginx.conf /etc/nginx/conf.d/ 2>/dev/null || true
  ' | redact_stream || true
else
  echo "[WARN] 容器未运行或不存在: ${NGINX_CONTAINER}"
fi

section "5. Skill 跨账号排查（${HUB_CORE_CONTAINER} 近 24h 日志）"
if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' | grep -qx "${HUB_CORE_CONTAINER}"; then
  if [[ -n "${EMP_NO}" ]]; then
    echo "按工号过滤: ${EMP_NO}"
    docker logs --since 24h "${HUB_CORE_CONTAINER}" 2>&1 \
      | grep -F "${EMP_NO}" \
      | grep -E "tools/list|tool_call|call_tool|403|denied|permission|拒绝|skill" -i \
      | redact_stream \
      | tail -n 80 || echo "(未命中该工号近 24h 相关日志)"
  else
    echo "提示：未传 --emp <工号>，仅展示近 24h 权限拒绝/异常摘要（最近 30 行）。"
    docker logs --since 24h "${HUB_CORE_CONTAINER}" 2>&1 \
      | grep -E "403|denied|permission|拒绝|error" -i \
      | redact_stream \
      | tail -n 30 || echo "(无相关日志)"
  fi
else
  echo "[WARN] 容器未运行或不存在: ${HUB_CORE_CONTAINER}"
fi

section "6. LibreChat 版本与 Skill / deferred_tools 能力探测"
if command -v docker >/dev/null 2>&1 && docker ps --format '{{.Names}}' | grep -qx "${LIBRECHAT_CONTAINER}"; then
  docker exec "${LIBRECHAT_CONTAINER}" sh -c '
    if [ -f /app/package.json ]; then
      grep -E "\"name\"|\"version\"" /app/package.json | head -n 4
    fi
    echo "--- 相关环境变量存在性（仅显示已配置/未配置，绝不打印值）---"
    for k in DEPLOYMENT_SKILLS_DIR OPENID_REUSE_TOKENS ALLOW_SOCIAL_LOGIN MCP_DEFERRED_TOOLS; do
      eval "val=\${$k-}"
      if [ -n "$val" ]; then
        echo "$k = [CONFIGURED]"
      else
        echo "$k = [UNSET]"
      fi
    done
  ' || true
else
  echo "[WARN] 容器未运行或不存在: ${LIBRECHAT_CONTAINER}"
fi

echo ""
echo "[DONE] 只读体检完成（无任何状态修改）。"
