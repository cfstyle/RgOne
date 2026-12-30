from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, Query

from backend.app.api.deps import get_current_admin
from backend.app.models.admin_user import AdminUser
from backend.app.services.system_monitor_service import MonitorRange, get_system_monitor_overview

router = APIRouter(prefix="/admin/monitor", tags=["系统监控"])


@router.get("/overview", summary="查询宿主机与核心容器监控总览（只读）")
def read_system_monitor_overview(
    range_key: MonitorRange = Query("24h", alias="range"),
    _admin: AdminUser = Depends(get_current_admin),
) -> Dict[str, Any]:
    return get_system_monitor_overview(range_key)
