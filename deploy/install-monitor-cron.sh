#!/usr/bin/env bash
set -euo pipefail

# RgOne 宿主机轻量级系统监控定时任务安装脚本（幂等）
# 用法：bash deploy/install-monitor-cron.sh [部署根目录，默认脚本上级目录]

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [[ -f "${SCRIPT_DIR}/collect-system-metrics.py" && ( -f "${SCRIPT_DIR}/compose.yaml" || -f "${SCRIPT_DIR}/.env" ) ]]; then
  REPO_ROOT="${1:-${SCRIPT_DIR}}"
  COLLECTOR="${SCRIPT_DIR}/collect-system-metrics.py"
else
  REPO_ROOT="${1:-$(cd "${SCRIPT_DIR}/.." && pwd)}"
  COLLECTOR="${REPO_ROOT}/deploy/collect-system-metrics.py"
fi
MONITOR_DIR="${REPO_ROOT}/data/monitor"
CRON_FILE="/etc/cron.d/rgone-system-monitor"
LOG_FILE="/var/log/rgone-monitor.log"

if [[ ! -f "${COLLECTOR}" ]]; then
  echo "[ERROR] 未找到采集脚本: ${COLLECTOR}" >&2
  exit 1
fi

PYTHON_BIN="$(command -v python3 || true)"
if [[ -z "${PYTHON_BIN}" ]]; then
  echo "[ERROR] 宿主机未安装 python3" >&2
  exit 1
fi

mkdir -p "${MONITOR_DIR}"
chmod 0755 "${MONITOR_DIR}"
chmod +x "${COLLECTOR}"

cat > "${CRON_FILE}" <<EOF
# RgOne 宿主机与容器指标采集（每 1 分钟一次，纯标准库零常驻内存）
SHELL=/bin/bash
PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
* * * * * root ${PYTHON_BIN} ${COLLECTOR} --repo-root ${REPO_ROOT} >> ${LOG_FILE} 2>&1
EOF
chmod 0644 "${CRON_FILE}"

echo "[INFO] 已写入定时任务: ${CRON_FILE}"
echo "[INFO] 立即试跑一次以验证落库..."
"${PYTHON_BIN}" "${COLLECTOR}" --repo-root "${REPO_ROOT}"

DB_FILE="${MONITOR_DIR}/metrics.db"
if [[ -f "${DB_FILE}" ]]; then
  chmod 0644 "${DB_FILE}"
  echo "[OK] 验证成功，监控库已生成: ${DB_FILE}"
else
  echo "[ERROR] 试跑后未发现 ${DB_FILE}，请检查权限与日志" >&2
  exit 1
fi
