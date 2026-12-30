from __future__ import annotations

import os
import sqlite3
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Literal, Optional, Tuple

from backend.app.core.config import BASE_DIR, settings
from backend.app.services.realtime_activity_service import get_realtime_activity_snapshot

MonitorRange = Literal["24h", "7d", "30d", "90d"]

BEIJING_TZ = timezone(timedelta(hours=8))
STALE_THRESHOLD_SECONDS = 300
RETENTION_DAYS = 90

# (总秒数, 降采样桶秒数)
RANGE_BUCKETS: Dict[str, Tuple[int, int]] = {
    "24h": (86400, 300),        # 5 分钟桶，最多 288 点
    "7d": (7 * 86400, 3600),    # 1 小时桶，最多 168 点
    "30d": (30 * 86400, 14400), # 4 小时桶，最多 180 点
    "90d": (90 * 86400, 43200), # 12 小时桶，最多 180 点
}


def resolve_monitor_db_path() -> Path:
    override = os.getenv("SYSTEM_MONITOR_DB_PATH", "").strip()
    if override:
        return Path(override)
    data_dir = settings.deployment_data_dir if hasattr(settings, "deployment_data_dir") else settings.DEPLOYMENT_DATA_DIR
    if data_dir is not None:
        return Path(data_dir) / "monitor" / "metrics.db"
    return BASE_DIR / "data" / "monitor" / "metrics.db"


def _ts_to_bj_iso(ts: Optional[int]) -> Optional[str]:
    if ts is None:
        return None
    return datetime.fromtimestamp(int(ts), tz=BEIJING_TZ).isoformat()


def _bucket_label(bucket_ts: int, range_key: str) -> str:
    dt = datetime.fromtimestamp(int(bucket_ts), tz=BEIJING_TZ)
    if range_key == "24h":
        return dt.strftime("%H:%M")
    return dt.strftime("%m-%d %H:%M")


def _empty_overview(range_key: str, *, now_ts: Optional[int] = None) -> Dict[str, Any]:
    return {
        "range": range_key,
        "collector_status": "not_configured",
        "last_collected_at": None,
        "retention_days": RETENTION_DAYS,
        "latest_host": None,
        "host_series": [],
        "container_series": [],
        "containers": [],
        "realtime_activity": get_realtime_activity_snapshot(now_ts=now_ts),
    }


def get_system_monitor_overview(
    range_key: MonitorRange = "24h",
    *,
    db_path: Optional[Path] = None,
    now_ts: Optional[int] = None,
) -> Dict[str, Any]:
    if range_key not in RANGE_BUCKETS:
        range_key = "24h"
    current_ts = int(now_ts if now_ts is not None else time.time())
    target = Path(db_path) if db_path is not None else resolve_monitor_db_path()
    if not target.is_file():
        return _empty_overview(range_key, now_ts=current_ts)

    window_sec, bucket_sec = RANGE_BUCKETS[range_key]
    start_ts = current_ts - window_sec

    uri = f"file:{target.as_posix()}?mode=ro"
    try:
        conn = sqlite3.connect(uri, uri=True, timeout=3.0)
        conn.row_factory = sqlite3.Row
    except sqlite3.Error:
        return _empty_overview(range_key, now_ts=current_ts)

    try:
        latest_row = conn.execute(
            "SELECT * FROM host_metrics ORDER BY ts DESC LIMIT 1"
        ).fetchone()
        if latest_row is None:
            return _empty_overview(range_key, now_ts=current_ts)

        last_ts = int(latest_row["ts"])
        collector_status = "ok" if (current_ts - last_ts) <= STALE_THRESHOLD_SECONDS else "stale"
        latest_host = {
            "ts": last_ts,
            "collected_at": _ts_to_bj_iso(last_ts),
            "cpu_pct": round(float(latest_row["cpu_pct"]), 2),
            "load_1m": round(float(latest_row["load_1m"]), 2),
            "mem_total_mb": round(float(latest_row["mem_total_mb"]), 1),
            "mem_used_mb": round(float(latest_row["mem_used_mb"]), 1),
            "mem_avail_mb": round(float(latest_row["mem_avail_mb"]), 1),
            "mem_pct": round(float(latest_row["mem_pct"]), 2),
            "swap_total_mb": round(float(latest_row["swap_total_mb"]), 1),
            "disk_path": str(latest_row["disk_path"]),
            "disk_total_gb": round(float(latest_row["disk_total_gb"]), 2),
            "disk_used_gb": round(float(latest_row["disk_used_gb"]), 2),
            "disk_pct": round(float(latest_row["disk_pct"]), 2),
        }

        series_rows = conn.execute(
            """
            SELECT
                (ts / ?) * ? AS bucket_ts,
                AVG(cpu_pct) AS cpu_avg,
                MAX(cpu_pct) AS cpu_max,
                AVG(mem_pct) AS mem_avg,
                MAX(mem_pct) AS mem_max,
                AVG(load_1m) AS load_avg
            FROM host_metrics
            WHERE ts >= ? AND ts <= ?
            GROUP BY bucket_ts
            ORDER BY bucket_ts ASC
            """,
            (bucket_sec, bucket_sec, start_ts, current_ts),
        ).fetchall()

        host_series = [
            {
                "ts": int(r["bucket_ts"]),
                "label": _bucket_label(int(r["bucket_ts"]), range_key),
                "cpu_avg": round(float(r["cpu_avg"] or 0.0), 2),
                "cpu_max": round(float(r["cpu_max"] or 0.0), 2),
                "mem_avg": round(float(r["mem_avg"] or 0.0), 2),
                "mem_max": round(float(r["mem_max"] or 0.0), 2),
                "load_avg": round(float(r["load_avg"] or 0.0), 2),
            }
            for r in series_rows
        ]

        latest_c_ts_row = conn.execute("SELECT MAX(ts) FROM container_metrics").fetchone()
        containers: List[Dict[str, Any]] = []
        top_names: List[str] = []
        if latest_c_ts_row and latest_c_ts_row[0] is not None:
            latest_c_ts = int(latest_c_ts_row[0])
            c_rows = conn.execute(
                """
                SELECT * FROM container_metrics
                WHERE ts = ?
                ORDER BY mem_used_mb DESC, name ASC
                """,
                (latest_c_ts,),
            ).fetchall()
            for r in c_rows:
                containers.append(
                    {
                        "name": str(r["name"]),
                        "group_name": str(r["group_name"]),
                        "status": str(r["status"]),
                        "cpu_pct": round(float(r["cpu_pct"]), 2),
                        "mem_used_mb": round(float(r["mem_used_mb"]), 1),
                        "mem_limit_mb": round(float(r["mem_limit_mb"]), 1),
                        "mem_pct": round(float(r["mem_pct"]), 2),
                        "restart_count": int(r["restart_count"] or 0),
                        "oom_killed": bool(r["oom_killed"]),
                        "started_at": str(r["started_at"] or ""),
                    }
                )
            top_names = [c["name"] for c in containers[:6]]

        container_series: List[Dict[str, Any]] = []
        if top_names:
            placeholders = ",".join("?" for _ in top_names)
            cs_rows = conn.execute(
                f"""
                SELECT
                    name,
                    (ts / ?) * ? AS bucket_ts,
                    AVG(mem_used_mb) AS mem_avg_mb,
                    MAX(mem_used_mb) AS mem_max_mb
                FROM container_metrics
                WHERE ts >= ? AND ts <= ? AND name IN ({placeholders})
                GROUP BY name, bucket_ts
                ORDER BY name ASC, bucket_ts ASC
                """,
                (bucket_sec, bucket_sec, start_ts, current_ts, *top_names),
            ).fetchall()
            by_name: Dict[str, List[Dict[str, Any]]] = {n: [] for n in top_names}
            for r in cs_rows:
                by_name[str(r["name"])].append(
                    {
                        "ts": int(r["bucket_ts"]),
                        "label": _bucket_label(int(r["bucket_ts"]), range_key),
                        "mem_avg_mb": round(float(r["mem_avg_mb"] or 0.0), 1),
                        "mem_max_mb": round(float(r["mem_max_mb"] or 0.0), 1),
                    }
                )
            container_series = [
                {"name": name, "points": by_name[name]}
                for name in top_names
                if by_name[name]
            ]

        return {
            "range": range_key,
            "collector_status": collector_status,
            "last_collected_at": _ts_to_bj_iso(last_ts),
            "retention_days": RETENTION_DAYS,
            "latest_host": latest_host,
            "host_series": host_series,
            "container_series": container_series,
            "containers": containers,
            "realtime_activity": get_realtime_activity_snapshot(now_ts=current_ts),
        }
    except sqlite3.Error:
        return _empty_overview(range_key, now_ts=current_ts)
    finally:
        conn.close()
