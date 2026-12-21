from __future__ import annotations
from datetime import datetime
from typing import Any, Dict, Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, or_
from sqlalchemy.orm import Session, defer

from backend.app.api.deps import get_current_admin, require_operator_or_super
from backend.app.core.database import get_db
from backend.app.core.datetime_utils import to_utc_iso
from backend.app.models.admin_user import AdminUser
from backend.app.models.shared_snapshot import SharedSnapshot
from backend.app.services.audit_service import AuditService

router = APIRouter(prefix="/admin/shares", tags=["全行短链分享治理"])


class ShareRevokeRequest(BaseModel):
    reason: Optional[str] = Field(None, max_length=256, description="强制下架原因")


def _serialize_admin_share(row: SharedSnapshot, now: datetime) -> Dict[str, Any]:
    is_expired = bool(row.expires_at is not None and row.expires_at <= now)
    return {
        "id": row.id,
        "short_code": row.short_code,
        "title": row.title,
        "description": row.description,
        "emp_no": row.emp_no,
        "emp_name": row.emp_name,
        "department": row.department,
        "access_scope": row.access_scope,
        "view_count": int(row.view_count or 0),
        "like_count": int(row.like_count or 0),
        "is_revoked": bool(row.is_revoked),
        "is_expired": is_expired,
        "expires_at": to_utc_iso(row.expires_at) if row.expires_at else None,
        "created_at": to_utc_iso(row.created_at),
    }


@router.get("", summary="全行短链分享列表与统计汇总（三类管理员只读）")
def list_admin_shares(
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=100),
    keyword: Optional[str] = Query(None, max_length=128),
    q: Optional[str] = Query(None, max_length=128, description="兼容旧版搜索参数"),
    emp_no: Optional[str] = Query(None, max_length=64),
    status_filter: Literal["all", "active", "revoked", "expired"] = Query("all", alias="status"),
    access_scope: Literal["all", "intranet", "login", "private"] = Query("all"),
    sort_by: Literal["latest", "views", "likes"] = Query("latest"),
    _admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    now = datetime.utcnow()

    total_count = int(db.query(func.count(SharedSnapshot.id)).scalar() or 0)
    revoked_count = int(
        db.query(func.count(SharedSnapshot.id))
        .filter(SharedSnapshot.is_revoked.is_(True))
        .scalar()
        or 0
    )
    active_count = int(
        db.query(func.count(SharedSnapshot.id))
        .filter(
            SharedSnapshot.is_revoked.is_(False),
            or_(SharedSnapshot.expires_at.is_(None), SharedSnapshot.expires_at > now),
        )
        .scalar()
        or 0
    )
    total_views = int(db.query(func.coalesce(func.sum(SharedSnapshot.view_count), 0)).scalar() or 0)
    total_likes = int(db.query(func.coalesce(func.sum(SharedSnapshot.like_count), 0)).scalar() or 0)
    top_row = (
        db.query(SharedSnapshot.title, SharedSnapshot.short_code, SharedSnapshot.view_count)
        .order_by(SharedSnapshot.view_count.desc(), SharedSnapshot.id.desc())
        .first()
    )

    query = db.query(SharedSnapshot)
    if emp_no and emp_no.strip():
        query = query.filter(SharedSnapshot.emp_no == emp_no.strip())

    search_text = (keyword or q or "").strip()
    if search_text:
        kw = f"%{search_text}%"
        query = query.filter(
            or_(
                SharedSnapshot.title.ilike(kw),
                SharedSnapshot.short_code.ilike(kw),
                SharedSnapshot.emp_no.ilike(kw),
                SharedSnapshot.emp_name.ilike(kw),
                SharedSnapshot.department.ilike(kw),
            )
        )

    if status_filter == "active":
        query = query.filter(
            SharedSnapshot.is_revoked.is_(False),
            or_(SharedSnapshot.expires_at.is_(None), SharedSnapshot.expires_at > now),
        )
    elif status_filter == "revoked":
        query = query.filter(SharedSnapshot.is_revoked.is_(True))
    elif status_filter == "expired":
        query = query.filter(
            SharedSnapshot.is_revoked.is_(False),
            SharedSnapshot.expires_at.is_not(None),
            SharedSnapshot.expires_at <= now,
        )

    if access_scope != "all":
        query = query.filter(SharedSnapshot.access_scope == access_scope)

    total = query.count()
    if sort_by == "views":
        order_clauses = (SharedSnapshot.view_count.desc(), SharedSnapshot.id.desc())
    elif sort_by == "likes":
        order_clauses = (SharedSnapshot.like_count.desc(), SharedSnapshot.id.desc())
    else:
        order_clauses = (SharedSnapshot.created_at.desc(), SharedSnapshot.id.desc())

    rows = (
        query.options(defer(SharedSnapshot.payload_json))
        .order_by(*order_clauses)
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )

    summary = {
        "total_count": total_count,
        "active_count": active_count,
        "revoked_count": revoked_count,
        "total_views": total_views,
        "total_likes": total_likes,
        "top_title": top_row.title if top_row else "",
        "top_short_code": top_row.short_code if top_row else "",
        "top_views": int(top_row.view_count or 0) if top_row else 0,
    }

    return {
        "success": True,
        "summary": summary,
        # 兼容既有 test_shares.py 断言字段
        "stats": {
            "total_shares": total_count,
            "active_shares": active_count,
            "revoked_shares": revoked_count,
            "total_views": total_views,
            "total_likes": total_likes,
        },
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [_serialize_admin_share(r, now) for r in rows],
    }


@router.post("/{share_id}/revoke", summary="管理员强制下架短链")
def force_revoke_share(
    share_id: int,
    request: Request,
    body: Optional[ShareRevokeRequest] = None,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    row = db.query(SharedSnapshot).filter(SharedSnapshot.id == share_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="短链记录不存在")

    reason = (body.reason.strip() if body and body.reason else "")
    row.is_revoked = True
    row.updated_at = datetime.utcnow()
    AuditService.record_admin_action(
        db,
        admin,
        action="share.force_revoke",
        category="content",
        target_type="shared_snapshot",
        target_id=str(row.id),
        target_name=f"{row.title} ({row.short_code})",
        detail={
            "short_code": row.short_code,
            "owner_emp_no": row.emp_no,
            "reason": reason,
        },
        request=request,
    )
    db.commit()
    db.refresh(row)
    return {
        "success": True,
        "message": "短链已强制下架",
        "item": _serialize_admin_share(row, datetime.utcnow()),
    }


@router.post("/{share_id}/restore", summary="管理员恢复已下架短链")
def restore_share(
    share_id: int,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    row = db.query(SharedSnapshot).filter(SharedSnapshot.id == share_id).first()
    if not row:
        raise HTTPException(status_code=404, detail="短链记录不存在")

    row.is_revoked = False
    row.updated_at = datetime.utcnow()
    AuditService.record_admin_action(
        db,
        admin,
        action="share.restore",
        category="content",
        target_type="shared_snapshot",
        target_id=str(row.id),
        target_name=f"{row.title} ({row.short_code})",
        detail={
            "short_code": row.short_code,
            "owner_emp_no": row.emp_no,
        },
        request=request,
    )
    db.commit()
    db.refresh(row)
    return {
        "success": True,
        "message": "短链已恢复上架",
        "item": _serialize_admin_share(row, datetime.utcnow()),
    }
