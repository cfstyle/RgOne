#!/usr/bin/env bash
set -euo pipefail

# 使用 Python 标准库 sqlite3.Connection.backup() 在线热备 RgOne 与 Capability Hub 的 SQLite 数据库
# 不依赖宿主机 sqlite3 CLI，支持 WAL 模式下不停机安全热备。

RGONE_DB="${RGONE_DB:-${1:-/home/projects/rgone/data/app.db}}"
HUB_DB="${HUB_DB:-${2:-/home/projects/ai-capability-hub/data/hub.db}}"
BACKUP_DIR="${BACKUP_DIR:-${3:-/home/projects/backups/sqlite}}"
RETENTION_DAYS="${RETENTION_DAYS:-30}"

if command -v python3 >/dev/null 2>&1; then
  PYTHON_BIN="${PYTHON_BIN:-python3}"
elif command -v python >/dev/null 2>&1; then
  PYTHON_BIN="${PYTHON_BIN:-python}"
else
  echo "[backup-sqlite] ERROR: python3/python not found" >&2
  exit 1
fi

mkdir -p "$BACKUP_DIR"
STAMP="$(date +%Y%m%d_%H%M%S)"

backup_one() {
  local src="$1"
  local label="$2"
  if [ ! -f "$src" ]; then
    echo "[backup-sqlite] SKIP: $label not found at $src"
    return 0
  fi
  local dest="$BACKUP_DIR/${label}-${STAMP}.db"
  "$PYTHON_BIN" - "$src" "$dest" <<'PY'
import os
import sqlite3
import sys

src_path, dest_path = sys.argv[1], sys.argv[2]
tmp_path = f"{dest_path}.tmp"
src_conn = sqlite3.connect(src_path, timeout=10.0)
dst_conn = sqlite3.connect(tmp_path)
try:
    with dst_conn:
        src_conn.backup(dst_conn)
finally:
    dst_conn.close()
    src_conn.close()
os.replace(tmp_path, dest_path)
print(f"[backup-sqlite] OK: {src_path} -> {dest_path}")
PY
}

backup_one "$RGONE_DB" "rgone-app"
backup_one "$HUB_DB" "hub"

# 清理超过指定天数的旧备份
find "$BACKUP_DIR" -maxdepth 1 -type f -name '*.db' -mtime "+$RETENTION_DAYS" -delete
echo "[backup-sqlite] Done (retention=${RETENTION_DAYS}d, dir=$BACKUP_DIR)"
