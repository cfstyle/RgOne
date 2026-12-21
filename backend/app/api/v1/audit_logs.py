from __future__ import annotations
import csv
import io
import json
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import or_
from sqlalchemy.orm import Session
from backend.app.api.deps import require_auditor_or_super
from backend.app.core.database import get_db
from backend.app.core.datetime_utils import to_utc_iso
from backend.app.models.admin_user import AdminUser
from backend.app.models.audit_log import AuditLog
from backend.app.services.audit_service import AuditService, csv_safe_cell

router = APIRouter(prefix="/admin/audit-logs", tags=["安全审计日志"])

_BJ_TZ = timezone(timedelta(hours=8))


def _parse_iso_to_utc_naive(raw: Optional[str]) -> Optional[datetime]:
    if not raw or not raw.strip():
        return None
    s = raw.strip()
    if s.endswith("Z"):
        s = s[:-1] + "+00:00"
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is None:
        # 前端日期输入默认为北京时间，转换为 UTC naive 存储值
        dt = dt.replace(tzinfo=_BJ_TZ)
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def _apply_filters(
    query: Any,
    *,
    start_time: Optional[str],
    end_time: Optional[str],
    actor_id: Optional[str],
    category: Optional[str],
    result: Optional[str],
    action: Optional[str],
    keyword: Optional[str],
) -> Any:
    start_dt = _parse_iso_to_utc_naive(start_time)
    if start_dt is not None:
        query = query.filter(AuditLog.occurred_at >= start_dt)
    end_dt = _parse_iso_to_utc_naive(end_time)
    if end_dt is not None:
        # 若仅传 YYYY-MM-DD（00:00:00），补至当日结束
        if end_time and len(end_time.strip()) == 10:
            end_dt = end_dt + timedelta(days=1) - timedelta(microseconds=1)
        query = query.filter(AuditLog.occurred_at <= end_dt)
    if actor_id and actor_id.strip():
        query = query.filter(AuditLog.actor_id.ilike(f"%{actor_id.strip()}%"))
    if category and category.strip():
        query = query.filter(AuditLog.category == category.strip())
    if result and result.strip():
        query = query.filter(AuditLog.result == result.strip())
    if action and action.strip():
        query = query.filter(AuditLog.action.ilike(f"%{action.strip()}%"))
    if keyword and keyword.strip():
        kw = f"%{keyword.strip()}%"
        query = query.filter(
            or_(
                AuditLog.actor_id.ilike(kw),
                AuditLog.actor_name.ilike(kw),
                AuditLog.action.ilike(kw),
                AuditLog.target_id.ilike(kw),
                AuditLog.target_name.ilike(kw),
                AuditLog.detail_json.ilike(kw),
                AuditLog.ip.ilike(kw),
                AuditLog.error_reason.ilike(kw),
            )
        )
    return query


def _serialize_log(row: AuditLog) -> Dict[str, Any]:
    detail_parsed: Any = {}
    if row.detail_json:
        try:
            detail_parsed = json.loads(row.detail_json)
        except Exception:
            detail_parsed = {"raw": row.detail_json}
    return {
        "id": row.id,
        "occurred_at": to_utc_iso(row.occurred_at),
        "actor_type": row.actor_type,
        "actor_id": row.actor_id,
        "actor_name": row.actor_name,
        "actor_role": row.actor_role,
        "action": row.action,
        "category": row.category,
        "result": row.result,
        "target_type": row.target_type,
        "target_id": row.target_id,
        "target_name": row.target_name,
        "detail": detail_parsed,
        "detail_json": row.detail_json,
        "ip": row.ip,
        "user_agent": row.user_agent,
        "request_id": row.request_id,
        "error_reason": row.error_reason,
    }


@router.get("", summary="分页查询平台安全审计日志（仅 super_admin / auditor）")
def list_audit_logs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    start_time: Optional[str] = Query(None),
    end_time: Optional[str] = Query(None),
    actor_id: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    result: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    _admin: AdminUser = Depends(require_auditor_or_super),
    db: Session = Depends(get_db),
):
    query = _apply_filters(
        db.query(AuditLog),
        start_time=start_time,
        end_time=end_time,
        actor_id=actor_id,
        category=category,
        result=result,
        action=action,
        keyword=keyword,
    )
    total = query.count()
    rows: List[AuditLog] = (
        query.order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "success": True,
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_log(r) for r in rows],
    }


@router.get("/export", summary="导出平台安全审计日志 CSV（UTF-8 BOM + 防公式注入）")
def export_audit_logs(
    request: Request,
    start_time: Optional[str] = Query(None),
    end_time: Optional[str] = Query(None),
    actor_id: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    result: Optional[str] = Query(None),
    action: Optional[str] = Query(None),
    keyword: Optional[str] = Query(None),
    limit: int = Query(5000, ge=1, le=50000),
    admin: AdminUser = Depends(require_auditor_or_super),
    db: Session = Depends(get_db),
):
    query = _apply_filters(
        db.query(AuditLog),
        start_time=start_time,
        end_time=end_time,
        actor_id=actor_id,
        category=category,
        result=result,
        action=action,
        keyword=keyword,
    )
    rows: List[AuditLog] = (
        query.order_by(AuditLog.occurred_at.desc(), AuditLog.id.desc())
        .limit(limit)
        .all()
    )

    AuditService.record_admin_action(
        db,
        admin,
        action="audit.logs.export",
        category="security",
        target_type="audit_logs",
        detail={
            "exported_count": len(rows),
            "filters": {
                "start_time": start_time,
                "end_time": end_time,
                "actor_id": actor_id,
                "category": category,
                "result": result,
                "action": action,
                "keyword": keyword,
            },
        },
        request=request,
        detached=True,
    )

    buf = io.StringIO()
    buf.write("\ufeff")  # UTF-8 BOM 兼容 Excel
    writer = csv.writer(buf)
    writer.writerow([
        "ID",
        "时间(北京时间)",
        "主体类型",
        "操作人ID",
        "操作人姓名",
        "角色",
        "动作",
        "分类",
        "结果",
        "目标类型",
        "目标ID",
        "目标名称",
        "IP",
        "User-Agent",
        "Request-ID",
        "详情JSON",
        "错误原因",
    ])
    for r in rows:
        bj_str = ""
        if r.occurred_at:
            bj_str = r.occurred_at.replace(tzinfo=timezone.utc).astimezone(_BJ_TZ).strftime("%Y-%m-%d %H:%M:%S")
        writer.writerow([
            r.id,
            bj_str,
            csv_safe_cell(r.actor_type),
            csv_safe_cell(r.actor_id),
            csv_safe_cell(r.actor_name),
            csv_safe_cell(r.actor_role),
            csv_safe_cell(r.action),
            csv_safe_cell(r.category),
            csv_safe_cell(r.result),
            csv_safe_cell(r.target_type),
            csv_safe_cell(r.target_id),
            csv_safe_cell(r.target_name),
            csv_safe_cell(r.ip),
            csv_safe_cell(r.user_agent),
            csv_safe_cell(r.request_id),
            csv_safe_cell(r.detail_json),
            csv_safe_cell(r.error_reason),
        ])

    filename = f"rgone_audit_logs_{datetime.now(_BJ_TZ).strftime('%Y%m%d_%H%M%S')}.csv"
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
