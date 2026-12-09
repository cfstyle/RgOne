from __future__ import annotations
from datetime import datetime, timezone
from typing import Optional


def to_utc_iso(dt: Optional[datetime]) -> Optional[str]:
    """
    将 SQLite 中存储的 naive UTC datetime 统一序列化为带 'Z' 后缀的 ISO-8601 字符串，
    避免前端浏览器将无时区字符串误判为本地时间。
    """
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt_utc = dt.replace(tzinfo=timezone.utc)
    else:
        dt_utc = dt.astimezone(timezone.utc)
    return dt_utc.strftime("%Y-%m-%dT%H:%M:%SZ")
