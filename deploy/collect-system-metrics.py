#!/usr/bin/env python3
"""宿主机轻量级系统与容器指标采集脚本（纯 Python 3 标准库，零常驻内存）。

由 cron 每 1 分钟执行一次：
- 采集宿主机 CPU / Load / 内存 / Swap / 磁盘
- 采集运行中 Docker 容器的 CPU / 内存 / 限额 / RestartCount / OOMKilled
- 写入独立 SQLite（journal_mode=DELETE, 0644/0755，供容器 UID 10001 安全只读）
- 内存 >= 阈值 或 容器重启/OOM 时回调 RgOne 内部告警接口（15 分钟冷却，仅 2xx 记冷却）
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

try:
    import fcntl
except ImportError:  # pragma: no cover - Windows 单测兼容
    fcntl = None  # type: ignore[assignment]

logging.basicConfig(
    level=os.getenv("RGONE_MONITOR_LOG_LEVEL", "INFO").upper(),
    format="%(asctime)s [%(levelname)s] rgone-monitor - %(message)s",
)
logger = logging.getLogger("rgone-monitor")

_SCRIPT_DIR = Path(__file__).resolve().parent
DEFAULT_REPO_ROOT = (
    _SCRIPT_DIR
    if (_SCRIPT_DIR / "compose.yaml").is_file() or (_SCRIPT_DIR / ".env").is_file()
    else _SCRIPT_DIR.parent
)
ALERT_COOLDOWN_SECONDS = 900  # 15 分钟
DOCKER_TIMEOUT_SECONDS = 20

_UNIT_TO_MB = {
    "b": 1.0 / (1024.0 * 1024.0),
    "kb": 1000.0 / (1024.0 * 1024.0),
    "kib": 1.0 / 1024.0,
    "mb": 1000.0 * 1000.0 / (1024.0 * 1024.0),
    "mib": 1.0,
    "gb": 1000.0 * 1000.0 * 1000.0 / (1024.0 * 1024.0),
    "gib": 1024.0,
    "tb": 1000.0 * 1000.0 * 1000.0 * 1000.0 / (1024.0 * 1024.0),
    "tib": 1024.0 * 1024.0,
}


def load_dotenv(env_path: Path) -> Dict[str, str]:
    """轻量读取 .env 文件，不污染 os.environ。"""
    values: Dict[str, str] = {}
    if not env_path.is_file():
        return values
    try:
        for raw_line in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip()
            if len(val) >= 2 and val[0] == val[-1] and val[0] in {"'", '"'}:
                val = val[1:-1]
            if key:
                values[key] = val
    except OSError as exc:
        logger.warning("读取 .env 失败 (%s): %s", env_path, exc)
    return values


def _cfg(name: str, dotenv: Dict[str, str], default: str = "") -> str:
    env_val = os.getenv(name)
    if env_val is not None and env_val.strip() != "":
        return env_val.strip()
    file_val = dotenv.get(name, "").strip()
    return file_val if file_val != "" else default


def ensure_schema(conn: sqlite3.Connection) -> None:
    # 单写多读场景使用 DELETE 日志模式，彻底规避容器 UID 10001 只读打开 WAL 库时 -shm 权限报错
    conn.execute("PRAGMA journal_mode=DELETE")
    conn.execute("PRAGMA busy_timeout=5000")
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS host_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            cpu_pct REAL NOT NULL DEFAULT 0,
            load_1m REAL NOT NULL DEFAULT 0,
            mem_total_mb REAL NOT NULL DEFAULT 0,
            mem_used_mb REAL NOT NULL DEFAULT 0,
            mem_avail_mb REAL NOT NULL DEFAULT 0,
            mem_pct REAL NOT NULL DEFAULT 0,
            swap_total_mb REAL NOT NULL DEFAULT 0,
            disk_path TEXT NOT NULL DEFAULT '/',
            disk_total_gb REAL NOT NULL DEFAULT 0,
            disk_used_gb REAL NOT NULL DEFAULT 0,
            disk_pct REAL NOT NULL DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_host_metrics_ts ON host_metrics (ts);

        CREATE TABLE IF NOT EXISTS container_metrics (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            ts INTEGER NOT NULL,
            name TEXT NOT NULL,
            group_name TEXT NOT NULL DEFAULT '其他',
            status TEXT NOT NULL DEFAULT 'unknown',
            cpu_pct REAL NOT NULL DEFAULT 0,
            mem_used_mb REAL NOT NULL DEFAULT 0,
            mem_limit_mb REAL NOT NULL DEFAULT 0,
            mem_pct REAL NOT NULL DEFAULT 0,
            restart_count INTEGER NOT NULL DEFAULT 0,
            oom_killed INTEGER NOT NULL DEFAULT 0,
            started_at TEXT NOT NULL DEFAULT ''
        );
        CREATE INDEX IF NOT EXISTS idx_container_metrics_ts ON container_metrics (ts);
        CREATE INDEX IF NOT EXISTS idx_container_metrics_name_ts ON container_metrics (name, ts);

        CREATE TABLE IF NOT EXISTS alert_state (
            alert_key TEXT PRIMARY KEY,
            last_sent_ts INTEGER NOT NULL DEFAULT 0,
            last_value TEXT NOT NULL DEFAULT ''
        );
        """
    )
    conn.commit()


def chmod_safe(path: Path, mode: int) -> None:
    try:
        os.chmod(path, mode)
    except OSError:
        pass


def parse_size_to_mb(raw: str) -> float:
    m = re.match(r"^\s*([0-9]+(?:\.[0-9]+)?)\s*([a-zA-Z]+)\s*$", raw or "")
    if not m:
        return 0.0
    val = float(m.group(1))
    unit = m.group(2).lower()
    factor = _UNIT_TO_MB.get(unit, 0.0)
    return round(val * factor, 2)


def parse_pct(raw: str) -> float:
    s = (raw or "").strip().rstrip("%").strip()
    try:
        return round(float(s), 2)
    except ValueError:
        return 0.0


def classify_container_group(name: str) -> str:
    low = (name or "").lower().lstrip("/")
    if low.startswith("rgone") or "verdaccio" in low:
        return "RgOne"
    if "librechat" in low or "onechat" in low or low in {"mongo", "mongodb", "meilisearch", "vectordb", "rag_api"}:
        return "OneChat"
    if "capability-hub" in low or "hub-core" in low or low.startswith("ach-"):
        return "AI Capability Hub"
    return "其他"


def _read_proc_stat_totals() -> Optional[Tuple[int, int]]:
    try:
        first = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0]
    except (OSError, IndexError):
        return None
    parts = first.split()
    if len(parts) < 5 or parts[0] != "cpu":
        return None
    nums = [int(x) for x in parts[1:] if x.isdigit()]
    if len(nums) < 4:
        return None
    idle = nums[3] + (nums[4] if len(nums) > 4 else 0)
    total = sum(nums)
    return total, idle


def collect_cpu_pct() -> float:
    t1 = _read_proc_stat_totals()
    if t1 is None:
        return 0.0
    time.sleep(0.3)
    t2 = _read_proc_stat_totals()
    if t2 is None:
        return 0.0
    total_delta = t2[0] - t1[0]
    idle_delta = t2[1] - t1[1]
    if total_delta <= 0:
        return 0.0
    busy = max(0, total_delta - idle_delta)
    return round(busy * 100.0 / total_delta, 2)


def collect_load_1m() -> float:
    try:
        content = Path("/proc/loadavg").read_text(encoding="utf-8").strip()
        return round(float(content.split()[0]), 2)
    except (OSError, ValueError, IndexError):
        return 0.0


def collect_meminfo() -> Dict[str, float]:
    info: Dict[str, float] = {}
    try:
        for line in Path("/proc/meminfo").read_text(encoding="utf-8").splitlines():
            if ":" not in line:
                continue
            k, v = line.split(":", 1)
            m = re.match(r"^\s*([0-9]+)", v)
            if m:
                info[k.strip()] = float(m.group(1)) / 1024.0  # kB -> MiB
    except OSError:
        return {"mem_total_mb": 0.0, "mem_used_mb": 0.0, "mem_avail_mb": 0.0, "mem_pct": 0.0, "swap_total_mb": 0.0}

    total = info.get("MemTotal", 0.0)
    avail = info.get("MemAvailable", info.get("MemFree", 0.0))
    used = max(0.0, total - avail)
    mem_pct = round(used * 100.0 / total, 2) if total > 0 else 0.0
    return {
        "mem_total_mb": round(total, 1),
        "mem_used_mb": round(used, 1),
        "mem_avail_mb": round(avail, 1),
        "mem_pct": mem_pct,
        "swap_total_mb": round(info.get("SwapTotal", 0.0), 1),
    }


def collect_disk_usage(preferred_path: Optional[str] = None) -> Dict[str, Any]:
    candidates = [preferred_path] if preferred_path else ["/data", "/"]
    target = "/"
    for cand in candidates:
        if cand and Path(cand).exists():
            target = cand
            break
    try:
        st = os.statvfs(target)
        total_b = st.f_frsize * st.f_blocks
        avail_b = st.f_frsize * st.f_bavail
        used_b = max(0, total_b - st.f_frsize * st.f_bfree)
        total_gb = total_b / (1024.0 ** 3)
        used_gb = used_b / (1024.0 ** 3)
        pct = round(used_b * 100.0 / total_b, 2) if total_b > 0 else 0.0
        # 若容器或系统有保留块，avail 与 total-used 可能有轻微差异，展示按 used/total
        _ = avail_b
        return {
            "disk_path": target,
            "disk_total_gb": round(total_gb, 2),
            "disk_used_gb": round(used_gb, 2),
            "disk_pct": pct,
        }
    except (AttributeError, OSError):
        return {"disk_path": target, "disk_total_gb": 0.0, "disk_used_gb": 0.0, "disk_pct": 0.0}


def collect_host_metrics(disk_path: Optional[str] = None) -> Dict[str, Any]:
    mem = collect_meminfo()
    disk = collect_disk_usage(disk_path)
    return {
        "cpu_pct": collect_cpu_pct(),
        "load_1m": collect_load_1m(),
        **mem,
        **disk,
    }


def parse_docker_stats_lines(stdout: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        name = str(obj.get("Name") or "").lstrip("/").strip()
        if not name:
            continue
        mem_usage_raw = str(obj.get("MemUsage") or "")
        mem_used_mb = 0.0
        mem_limit_mb = 0.0
        if "/" in mem_usage_raw:
            left, right = mem_usage_raw.split("/", 1)
            mem_used_mb = parse_size_to_mb(left)
            mem_limit_mb = parse_size_to_mb(right)
        rows.append(
            {
                "name": name,
                "group_name": classify_container_group(name),
                "cpu_pct": parse_pct(str(obj.get("CPUPerc") or "0")),
                "mem_used_mb": round(mem_used_mb, 1),
                "mem_limit_mb": round(mem_limit_mb, 1),
                "mem_pct": parse_pct(str(obj.get("MemPerc") or "0")),
            }
        )
    return rows


def parse_docker_inspect_json(stdout: str) -> Dict[str, Dict[str, Any]]:
    mapping: Dict[str, Dict[str, Any]] = {}
    if not (stdout or "").strip():
        return mapping
    try:
        items = json.loads(stdout)
    except json.JSONDecodeError:
        return mapping
    if not isinstance(items, list):
        return mapping
    for item in items:
        if not isinstance(item, dict):
            continue
        name = str(item.get("Name") or "").lstrip("/").strip()
        if not name:
            continue
        state = item.get("State") if isinstance(item.get("State"), dict) else {}
        host_cfg = item.get("HostConfig") if isinstance(item.get("HostConfig"), dict) else {}
        mem_limit_bytes = int(host_cfg.get("Memory") or 0)
        mapping[name] = {
            "status": str(state.get("Status") or "unknown"),
            "restart_count": int(item.get("RestartCount") or 0),
            "oom_killed": 1 if state.get("OOMKilled") else 0,
            "started_at": str(state.get("StartedAt") or ""),
            "host_mem_limit_mb": round(mem_limit_bytes / (1024.0 * 1024.0), 1) if mem_limit_bytes > 0 else 0.0,
        }
    return mapping


def _run_cmd(args: List[str], timeout: int = DOCKER_TIMEOUT_SECONDS) -> str:
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
        )
        if proc.returncode != 0:
            logger.warning("命令退出非零 (%s): %s", " ".join(args[:3]), (proc.stderr or "").strip()[:200])
            return ""
        return proc.stdout or ""
    except FileNotFoundError:
        logger.warning("未找到命令: %s", args[0])
        return ""
    except subprocess.TimeoutExpired:
        logger.warning("命令超时 (>%ss): %s", timeout, " ".join(args[:3]))
        return ""


def collect_container_metrics() -> List[Dict[str, Any]]:
    stats_out = _run_cmd(
        ["docker", "stats", "--no-stream", "--format", "{{json .}}"],
        timeout=DOCKER_TIMEOUT_SECONDS,
    )
    stats_rows = parse_docker_stats_lines(stats_out)
    names = [r["name"] for r in stats_rows]
    if not names:
        return []

    inspect_out = _run_cmd(["docker", "inspect", *names], timeout=DOCKER_TIMEOUT_SECONDS)
    inspect_map = parse_docker_inspect_json(inspect_out)

    merged: List[Dict[str, Any]] = []
    for row in stats_rows:
        insp = inspect_map.get(row["name"], {})
        host_limit = float(insp.get("host_mem_limit_mb") or 0.0)
        mem_limit_mb = host_limit if host_limit > 0 else row["mem_limit_mb"]
        mem_pct = row["mem_pct"]
        if mem_limit_mb > 0 and row["mem_used_mb"] >= 0:
            mem_pct = round(row["mem_used_mb"] * 100.0 / mem_limit_mb, 2)
        merged.append(
            {
                "name": row["name"],
                "group_name": row["group_name"],
                "status": insp.get("status", "running"),
                "cpu_pct": row["cpu_pct"],
                "mem_used_mb": row["mem_used_mb"],
                "mem_limit_mb": round(mem_limit_mb, 1),
                "mem_pct": mem_pct,
                "restart_count": int(insp.get("restart_count") or 0),
                "oom_killed": int(insp.get("oom_killed") or 0),
                "started_at": str(insp.get("started_at") or ""),
            }
        )
    return merged


def get_previous_restart_counts(conn: sqlite3.Connection) -> Dict[str, int]:
    row = conn.execute("SELECT MAX(ts) FROM container_metrics").fetchone()
    if not row or row[0] is None:
        return {}
    last_ts = int(row[0])
    cur = conn.execute("SELECT name, restart_count FROM container_metrics WHERE ts = ?", (last_ts,))
    return {str(name): int(rc or 0) for name, rc in cur.fetchall()}


def store_snapshot(
    conn: sqlite3.Connection,
    ts: int,
    host: Dict[str, Any],
    containers: List[Dict[str, Any]],
) -> None:
    conn.execute(
        """
        INSERT INTO host_metrics (
            ts, cpu_pct, load_1m, mem_total_mb, mem_used_mb, mem_avail_mb,
            mem_pct, swap_total_mb, disk_path, disk_total_gb, disk_used_gb, disk_pct
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            ts,
            float(host.get("cpu_pct", 0.0)),
            float(host.get("load_1m", 0.0)),
            float(host.get("mem_total_mb", 0.0)),
            float(host.get("mem_used_mb", 0.0)),
            float(host.get("mem_avail_mb", 0.0)),
            float(host.get("mem_pct", 0.0)),
            float(host.get("swap_total_mb", 0.0)),
            str(host.get("disk_path", "/")),
            float(host.get("disk_total_gb", 0.0)),
            float(host.get("disk_used_gb", 0.0)),
            float(host.get("disk_pct", 0.0)),
        ),
    )
    if containers:
        conn.executemany(
            """
            INSERT INTO container_metrics (
                ts, name, group_name, status, cpu_pct, mem_used_mb,
                mem_limit_mb, mem_pct, restart_count, oom_killed, started_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            [
                (
                    ts,
                    str(c["name"]),
                    str(c.get("group_name", "其他")),
                    str(c.get("status", "unknown")),
                    float(c.get("cpu_pct", 0.0)),
                    float(c.get("mem_used_mb", 0.0)),
                    float(c.get("mem_limit_mb", 0.0)),
                    float(c.get("mem_pct", 0.0)),
                    int(c.get("restart_count", 0)),
                    int(c.get("oom_killed", 0)),
                    str(c.get("started_at", "")),
                )
                for c in containers
            ],
        )
    conn.commit()


def cleanup_old_records(conn: sqlite3.Connection, now_ts: int, retention_days: int) -> Tuple[int, int]:
    cutoff = now_ts - max(1, retention_days) * 86400
    c1 = conn.execute("DELETE FROM host_metrics WHERE ts < ?", (cutoff,)).rowcount
    c2 = conn.execute("DELETE FROM container_metrics WHERE ts < ?", (cutoff,)).rowcount
    conn.commit()
    return int(c1 or 0), int(c2 or 0)


def evaluate_alerts(
    host: Dict[str, Any],
    containers: List[Dict[str, Any]],
    prev_restarts: Dict[str, int],
    mem_alert_pct: float,
) -> List[Dict[str, Any]]:
    alerts: List[Dict[str, Any]] = []
    mem_pct = float(host.get("mem_pct", 0.0))
    if mem_pct >= mem_alert_pct:
        alerts.append(
            {
                "alert_key": "host_mem_high",
                "level": "critical" if mem_pct >= 90 else "warning",
                "title": f"宿主机内存水位过高 ({mem_pct:.1f}%)",
                "value": f"{mem_pct:.1f}%",
                "lines": [
                    f"当前内存: {host.get('mem_used_mb', 0):.0f} / {host.get('mem_total_mb', 0):.0f} MiB ({mem_pct:.1f}%)",
                    f"可用内存: {host.get('mem_avail_mb', 0):.0f} MiB | Swap: {host.get('swap_total_mb', 0):.0f} MiB",
                    f"CPU: {host.get('cpu_pct', 0):.1f}% | Load1m: {host.get('load_1m', 0):.2f}",
                    f"告警阈值: >= {mem_alert_pct:.0f}%",
                ],
            }
        )

    for c in containers:
        name = str(c["name"])
        oom = int(c.get("oom_killed", 0))
        rc = int(c.get("restart_count", 0))
        prev_rc = prev_restarts.get(name)
        if oom == 1:
            alerts.append(
                {
                    "alert_key": f"container_oom:{name}",
                    "level": "critical",
                    "title": f"容器触发 OOMKilled: {name}",
                    "value": f"oom:{rc}",
                    "lines": [
                        f"容器名称: {name}（分组: {c.get('group_name', '其他')}）",
                        f"当前状态: {c.get('status', 'unknown')} | 重启次数: {rc}",
                        f"内存占用: {c.get('mem_used_mb', 0):.1f} / {c.get('mem_limit_mb', 0):.1f} MiB ({c.get('mem_pct', 0):.1f}%)",
                    ],
                }
            )
        elif prev_rc is not None and rc > prev_rc:
            alerts.append(
                {
                    "alert_key": f"container_restart:{name}",
                    "level": "warning",
                    "title": f"容器发生重启: {name}",
                    "value": f"{prev_rc}->{rc}",
                    "lines": [
                        f"容器名称: {name}（分组: {c.get('group_name', '其他')}）",
                        f"重启次数变化: {prev_rc} -> {rc}",
                        f"当前状态: {c.get('status', 'unknown')} | 内存: {c.get('mem_used_mb', 0):.1f} MiB",
                    ],
                }
            )
    return alerts


def post_alert(alert_url: str, api_key: str, alert: Dict[str, Any], timeout: int = 8) -> bool:
    if not api_key:
        logger.warning("未配置 RGONE_NOTIFY_API_KEY，跳过告警发送: %s", alert["alert_key"])
        return False
    body = json.dumps(
        {
            "level": alert["level"],
            "title": alert["title"],
            "lines": alert["lines"],
            "alert_key": alert["alert_key"],
        },
        ensure_ascii=False,
    ).encode("utf-8")
    req = urllib.request.Request(
        alert_url,
        data=body,
        headers={
            "Content-Type": "application/json",
            "X-Internal-Api-Key": api_key,
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError) as exc:
        logger.warning("告警回调失败 (%s -> %s): %s", alert["alert_key"], alert_url, exc)
        return False


def dispatch_alerts(
    conn: sqlite3.Connection,
    now_ts: int,
    alerts: List[Dict[str, Any]],
    alert_url: str,
    api_key: str,
    cooldown_seconds: int = ALERT_COOLDOWN_SECONDS,
) -> int:
    sent = 0
    for alert in alerts:
        key = alert["alert_key"]
        row = conn.execute("SELECT last_sent_ts FROM alert_state WHERE alert_key = ?", (key,)).fetchone()
        last_sent = int(row[0]) if row else 0
        if last_sent > 0 and now_ts - last_sent < cooldown_seconds:
            continue
        # 仅在 HTTP 2xx 成功后写入冷却时间，避免后端短暂重启时误吞告警
        if post_alert(alert_url, api_key, alert):
            conn.execute(
                """
                INSERT INTO alert_state (alert_key, last_sent_ts, last_value)
                VALUES (?, ?, ?)
                ON CONFLICT(alert_key) DO UPDATE SET
                    last_sent_ts = excluded.last_sent_ts,
                    last_value = excluded.last_value
                """,
                (key, now_ts, str(alert.get("value", ""))),
            )
            conn.commit()
            sent += 1
    return sent


def run_once(
    *,
    db_path: Path,
    retention_days: int,
    disk_path: Optional[str],
    mem_alert_pct: float,
    alert_url: str,
    api_key: str,
    force_cleanup: bool = False,
) -> Dict[str, Any]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    chmod_safe(db_path.parent, 0o755)

    lock_path = db_path.parent / ".collector.lock"
    lock_fd = None
    try:
        if fcntl is not None:
            lock_fd = open(lock_path, "w", encoding="utf-8")
            try:
                fcntl.flock(lock_fd.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                logger.info("上一次采集尚未结束，跳过本轮")
                return {"skipped": True}

        now_ts = int(time.time())
        host = collect_host_metrics(disk_path)
        containers = collect_container_metrics()

        conn = sqlite3.connect(str(db_path), timeout=5.0)
        try:
            ensure_schema(conn)
            prev_restarts = get_previous_restart_counts(conn)
            store_snapshot(conn, now_ts, host, containers)

            deleted = (0, 0)
            if force_cleanup or time.gmtime(now_ts).tm_min == 0:
                deleted = cleanup_old_records(conn, now_ts, retention_days)

            alerts = evaluate_alerts(host, containers, prev_restarts, mem_alert_pct)
            sent_count = dispatch_alerts(conn, now_ts, alerts, alert_url, api_key) if alerts else 0
        finally:
            conn.close()

        chmod_safe(db_path, 0o644)
        return {
            "skipped": False,
            "ts": now_ts,
            "host_mem_pct": host["mem_pct"],
            "container_count": len(containers),
            "deleted_host": deleted[0],
            "deleted_container": deleted[1],
            "alerts_triggered": len(alerts),
            "alerts_sent": sent_count,
        }
    finally:
        if lock_fd is not None:
            try:
                if fcntl is not None:
                    fcntl.flock(lock_fd.fileno(), fcntl.LOCK_UN)
                lock_fd.close()
            except OSError:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="RgOne 系统与容器指标采集器")
    parser.add_argument("--repo-root", default=str(DEFAULT_REPO_ROOT), help="RgOne 部署根目录")
    parser.add_argument("--cleanup", action="store_true", help="强制执行一次超期数据清理")
    args = parser.parse_args()

    repo_root = Path(args.repo_root).resolve()
    dotenv = load_dotenv(repo_root / ".env")

    db_path = Path(_cfg("RGONE_MONITOR_DB_PATH", dotenv, str(repo_root / "data" / "monitor" / "metrics.db")))
    retention_days = int(_cfg("RGONE_MONITOR_RETENTION_DAYS", dotenv, "90"))
    disk_path = _cfg("RGONE_MONITOR_DISK_PATH", dotenv, "") or None
    mem_alert_pct = float(_cfg("RGONE_MONITOR_MEM_ALERT_PCT", dotenv, "82"))
    rgone_port = _cfg("RGONE_PORT", dotenv, "8000")
    alert_url = _cfg(
        "RGONE_MONITOR_ALERT_URL",
        dotenv,
        f"http://127.0.0.1:{rgone_port}/api/v1/internal/system-alert",
    )
    api_key = _cfg("RGONE_NOTIFY_API_KEY", dotenv, "")

    res = run_once(
        db_path=db_path,
        retention_days=retention_days,
        disk_path=disk_path,
        mem_alert_pct=mem_alert_pct,
        alert_url=alert_url,
        api_key=api_key,
        force_cleanup=args.cleanup,
    )
    logger.info("采集完成: %s", json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
