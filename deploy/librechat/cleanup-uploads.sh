#!/usr/bin/env bash
# 清理 OneChat (LibreChat) 超过保留期的用户上传与生成图片（仅删文件，保留根目录）
# 用法：
#   bash cleanup-uploads.sh              # 默认清理 7 天前文件
#   bash cleanup-uploads.sh --dry-run    # 仅预览待删除文件，不实际删除
#   RETENTION_DAYS=14 LIBRECHAT_DATA_DIR=/data/librechat bash cleanup-uploads.sh

set -euo pipefail

DRY_RUN=0
for arg in "$@"; do
  case "$arg" in
    --dry-run) DRY_RUN=1 ;;
    -h|--help)
      sed -n '2,6p' "$0" | sed 's/^# \{0,1\}//'
      exit 0
      ;;
    *) echo "ERROR: 未知参数: $arg" >&2; exit 2 ;;
  esac
done

LIBRECHAT_DATA_DIR="${LIBRECHAT_DATA_DIR:-/data/librechat}"
RETENTION_DAYS="${RETENTION_DAYS:-7}"

if [[ ! "$RETENTION_DAYS" =~ ^[0-9]+$ ]]; then
  echo "ERROR: RETENTION_DAYS 必须为非负整数: $RETENTION_DAYS" >&2
  exit 2
fi

TOTAL_MATCHED=0
for sub in uploads images; do
  dir="${LIBRECHAT_DATA_DIR}/${sub}"
  if [[ ! -d "$dir" ]]; then
    echo "[SKIP] 目录不存在: $dir"
    continue
  fi
  echo "=== 扫描 ${dir}（保留 ${RETENTION_DAYS} 天内文件） ==="
  count="$(find "$dir" -type f -mtime +"$RETENTION_DAYS" | wc -l | tr -d ' ')"
  TOTAL_MATCHED=$((TOTAL_MATCHED + count))
  if [[ "$DRY_RUN" -eq 1 ]]; then
    echo "[DRY-RUN] 命中 ${count} 个过期文件："
    find "$dir" -type f -mtime +"$RETENTION_DAYS" -print | head -n 50
  else
    find "$dir" -type f -mtime +"$RETENTION_DAYS" -delete
    # 清理空子目录（保留顶层 uploads / images 目录本身）
    find "$dir" -mindepth 1 -type d -empty -delete 2>/dev/null || true
    echo "[CLEANED] 已清理 ${count} 个过期文件"
  fi
done

if [[ "$DRY_RUN" -eq 1 ]]; then
  echo "预演完成：共命中 ${TOTAL_MATCHED} 个过期文件（未执行删除）。"
else
  echo "清理完成：共删除 ${TOTAL_MATCHED} 个过期文件。"
fi
