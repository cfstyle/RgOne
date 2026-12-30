"""OneChat 实时活跃用户轻量内存统计（基于 :8089 内部鉴权代理信号，零侵入 LibreChat）。"""

from __future__ import annotations

from collections import deque
from datetime import datetime, timedelta, timezone
import threading
import time
from typing import Any, Deque, Dict, List, Optional, Tuple

BEIJING_TZ = timezone(timedelta(hours=8))

WINDOW_2M_SECONDS = 120
WINDOW_5M_SECONDS = 300
WINDOW_15M_SECONDS = 900
WINDOW_60M_SECONDS = 3600
MAX_RETAINED_EVENTS = 20_000


def _ts_to_bj_iso(ts: float) -> str:
    return datetime.fromtimestamp(int(ts), tz=BEIJING_TZ).isoformat()


def _is_probe_uri(original_uri: str) -> bool:
    path = (original_uri or "").split("?", 1)[0].rstrip("/").lower()
    return path.endswith("/models") or path.endswith("/health")


class RealtimeActivityTracker:
    """线程安全的 60 分钟滑动窗口活跃统计器（单 Worker 内存级，无外部依赖）。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._events: Deque[Tuple[float, str]] = deque()
        self._users: Dict[str, Dict[str, Any]] = {}

    def _prune_locked(self, now_ts: float) -> None:
        cutoff = now_ts - WINDOW_60M_SECONDS
        while self._events and self._events[0][0] < cutoff:
            self._events.popleft()
        while len(self._events) > MAX_RETAINED_EVENTS:
            self._events.popleft()
        stale_emps = [
            emp_no
            for emp_no, meta in self._users.items()
            if float(meta.get("last_seen_ts", 0.0)) < cutoff
        ]
        for emp_no in stale_emps:
            self._users.pop(emp_no, None)

    def record(
        self,
        *,
        emp_no: str,
        name: str = "",
        department: str = "",
        original_uri: str = "",
        now_ts: Optional[float] = None,
    ) -> None:
        clean_emp = (emp_no or "").strip()
        if not clean_emp or _is_probe_uri(original_uri):
            return
        ts = float(now_ts if now_ts is not None else time.time())
        with self._lock:
            self._events.append((ts, clean_emp))
            prev = self._users.get(clean_emp)
            prev_ts = float(prev["last_seen_ts"]) if prev else 0.0
            self._users[clean_emp] = {
                "emp_no": clean_emp,
                "name": (name or (prev.get("name") if prev else "") or "").strip(),
                "department": (department or (prev.get("department") if prev else "") or "").strip(),
                "last_seen_ts": max(ts, prev_ts),
            }
            self._prune_locked(ts)

    def snapshot(
        self,
        *,
        now_ts: Optional[float] = None,
        max_users: int = 12,
    ) -> Dict[str, Any]:
        ts = float(now_ts if now_ts is not None else time.time())
        cutoff_2m = ts - WINDOW_2M_SECONDS
        cutoff_5m = ts - WINDOW_5M_SECONDS
        cutoff_15m = ts - WINDOW_15M_SECONDS

        with self._lock:
            self._prune_locked(ts)
            requests_5m = 0
            for ev_ts, _ in self._events:
                if ev_ts >= cutoff_5m:
                    requests_5m += 1

            active_2m = 0
            active_5m = 0
            active_15m = 0
            active_60m = len(self._users)
            sorted_users = sorted(
                self._users.values(),
                key=lambda item: float(item["last_seen_ts"]),
                reverse=True,
            )
            recent_users: List[Dict[str, Any]] = []
            for item in sorted_users:
                last_ts = float(item["last_seen_ts"])
                is_2m = last_ts >= cutoff_2m
                is_5m = last_ts >= cutoff_5m
                if is_2m:
                    active_2m += 1
                if is_5m:
                    active_5m += 1
                if last_ts >= cutoff_15m:
                    active_15m += 1
                if len(recent_users) < max_users:
                    recent_users.append(
                        {
                            "emp_no": item["emp_no"],
                            "name": item["name"] or item["emp_no"],
                            "department": item["department"],
                            "last_seen_at": _ts_to_bj_iso(last_ts),
                            "idle_seconds": max(0, int(ts - last_ts)),
                            "is_active_2m": is_2m,
                            "is_active_5m": is_5m,
                        }
                    )

        return {
            "active_2m": active_2m,
            "active_5m": active_5m,
            "active_15m": active_15m,
            "active_60m": active_60m,
            "requests_5m": requests_5m,
            "safe_to_restart": active_5m == 0,
            "recent_users": recent_users,
            "updated_at": _ts_to_bj_iso(ts),
        }

    def reset(self) -> None:
        with self._lock:
            self._events.clear()
            self._users.clear()


_tracker = RealtimeActivityTracker()


def record_onechat_activity(
    *,
    emp_no: str,
    name: str = "",
    department: str = "",
    original_uri: str = "",
    now_ts: Optional[float] = None,
) -> None:
    _tracker.record(
        emp_no=emp_no,
        name=name,
        department=department,
        original_uri=original_uri,
        now_ts=now_ts,
    )


def get_realtime_activity_snapshot(
    *,
    now_ts: Optional[float] = None,
    max_users: int = 12,
) -> Dict[str, Any]:
    return _tracker.snapshot(now_ts=now_ts, max_users=max_users)


def reset_realtime_activity() -> None:
    _tracker.reset()
