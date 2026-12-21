from __future__ import annotations

import logging
from typing import Annotated, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field, StringConstraints
from sqlalchemy import case
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_admin, get_current_employee, require_operator_or_super
from backend.app.services.audit_service import AuditService
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.datetime_utils import to_utc_iso
from backend.app.models.admin_user import AdminUser
from backend.app.models.employee import Employee
from backend.app.models.feedback import UserFeedback
from backend.app.services.xiaomishu_service import XiaomishuService

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/feedback", tags=["用户反馈"])
admin_router = APIRouter(
    prefix="/admin/feedback",
    tags=["用户反馈管理"],
    dependencies=[Depends(get_current_admin)],
)

FeedbackCategory = Literal["suggestion", "bug", "wish"]
FeedbackStatus = Literal["open", "resolved"]

CATEGORY_LABELS = {
    "suggestion": "功能建议",
    "bug": "问题反馈",
    "wish": "新能力许愿",
}


class FeedbackCreate(BaseModel):
    category: FeedbackCategory = "suggestion"
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    page_context: Annotated[str, StringConstraints(strip_whitespace=True, max_length=256)] = ""


class FeedbackAdminUpdate(BaseModel):
    status: Optional[FeedbackStatus] = None
    admin_note: Optional[str] = Field(None, max_length=2000)


def _serialize_feedback(row: UserFeedback) -> dict:
    return {
        "id": row.id,
        "emp_no": row.emp_no,
        "emp_name": row.emp_name,
        "department": row.department,
        "category": row.category,
        "content": row.content,
        "page_context": row.page_context,
        "status": row.status,
        "admin_note": row.admin_note,
        "created_at": to_utc_iso(row.created_at),
        "updated_at": to_utc_iso(row.updated_at),
    }


@router.post("", status_code=201, summary="员工提交意见反馈")
async def submit_feedback(
    payload: FeedbackCreate,
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    record = UserFeedback(
        emp_no=employee.emp_no,
        emp_name=employee.name or "",
        department=employee.department or "",
        category=payload.category,
        content=payload.content,
        page_context=payload.page_context,
        status="open",
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    reviewers = settings.plugin_reviewer_list
    if reviewers:
        try:
            cat_label = CATEGORY_LABELS.get(record.category, record.category)
            preview = record.content[:120] + ("..." if len(record.content) > 120 else "")
            await XiaomishuService.notify_users(
                db,
                reviewers,
                [
                    f"【RgOne 用户反馈提醒】收到一条新的{cat_label}",
                    f"提交人: {record.emp_name} ({record.emp_no})",
                    f"来源页面: {record.page_context or '/'}",
                    f"内容摘要: {preview}",
                ],
            )
        except Exception as exc:
            logger.warning("发送反馈提醒失败（已忽略，不影响反馈保存）: %s", exc)

    return {"success": True, "item": _serialize_feedback(record)}


@admin_router.get("", summary="管理员获取用户反馈列表")
def list_feedback_admin(
    status: Optional[FeedbackStatus] = Query(None),
    db: Session = Depends(get_db),
    _admin: AdminUser = Depends(get_current_admin),
):
    query = db.query(UserFeedback)
    if status:
        query = query.filter(UserFeedback.status == status)
    open_first = case((UserFeedback.status == "open", 0), else_=1)
    records = query.order_by(open_first.asc(), UserFeedback.id.desc()).all()
    open_count = db.query(UserFeedback).filter(UserFeedback.status == "open").count()
    return {
        "success": True,
        "total": len(records),
        "open_count": open_count,
        "items": [_serialize_feedback(row) for row in records],
    }


@admin_router.patch("/{feedback_id}", summary="管理员更新反馈状态与处理备注")
def update_feedback_admin(
    feedback_id: int,
    payload: FeedbackAdminUpdate,
    request: Request,
    db: Session = Depends(get_db),
    admin: AdminUser = Depends(require_operator_or_super),
):
    record = db.query(UserFeedback).filter(UserFeedback.id == feedback_id).first()
    if not record:
        raise HTTPException(status_code=404, detail="反馈记录不存在")
    before_status = record.status
    if payload.status is not None:
        record.status = payload.status
    if payload.admin_note is not None:
        record.admin_note = payload.admin_note.strip() or None
    AuditService.record_admin_action(
        db,
        admin,
        action="feedback.update",
        category="content",
        target_type="feedback",
        target_id=str(record.id),
        target_name=record.emp_no,
        detail={"before_status": before_status, "after_status": record.status, "admin_note": record.admin_note},
        request=request,
    )
    db.commit()
    db.refresh(record)
    return {"success": True, "item": _serialize_feedback(record)}
