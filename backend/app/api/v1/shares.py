from __future__ import annotations

import json
from datetime import datetime
from hmac import compare_digest
from typing import Any, Dict, Literal, Optional

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Query, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import func, or_
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, defer

from backend.app.api.deps import get_current_admin, get_current_employee, security_scheme
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.models.employee import Employee
from backend.app.models.shared_snapshot import SharedSnapshot
from backend.app.schemas.share import (
    InternalShareCreateRequest,
    ShareCreateRequest,
    SharePolishRequest,
    ShareSubmitCaseRequest,
    ShareUpdateRequest,
)
from backend.app.services.share_cover_service import invalidate_share_cover
from backend.app.services.share_polish_service import polish_share_draft
from backend.app.services.share_service import (
    generate_unique_short_code,
    load_accessible_public_share,
    require_owner_or_admin,
    serialize_summary,
    submit_share_to_case,
    to_naive_utc,
    validate_and_dump_payload,
)

router = APIRouter(prefix="/shares", tags=["AI 分析成果分享"])
admin_router = APIRouter(
    prefix="/admin/shares",
    tags=["分享内容治理"],
    dependencies=[Depends(get_current_admin)],
)


@router.post("/polish", summary="使用员工个人 API Key 对分享草稿进行 AI 智能排版总结")
async def polish_share(
    body: SharePolishRequest,
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> Dict[str, str]:
    return await polish_share_draft(body, employee, db)


@router.post("", status_code=status.HTTP_201_CREATED, summary="创建 AI 分析成果分享快照")
async def create_share(
    body: ShareCreateRequest,
    request: Request,
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    serialized = validate_and_dump_payload(body.payload)
    expires_at = to_naive_utc(body.expires_at)

    for _ in range(5):
        code = generate_unique_short_code(db)
        row = SharedSnapshot(
            short_code=code,
            emp_no=employee.emp_no,
            emp_name=employee.name or "",
            department=employee.department or "",
            title=body.title,
            description=body.description,
            payload_json=serialized,
            access_scope=body.access_scope,
            expires_at=expires_at,
        )
        db.add(row)
        try:
            db.commit()
            db.refresh(row)
            return serialize_summary(row, request, include_owner=True)
        except IntegrityError:
            db.rollback()
    raise HTTPException(status_code=500, detail="短链冲突重试失败，请稍后再试")


@router.post(
    "/internal/create",
    status_code=status.HTTP_201_CREATED,
    summary="内部服务调用：通过 MCP 工具为员工生成 AI 分析成果短链",
)
async def internal_create_share(
    body: InternalShareCreateRequest,
    request: Request,
    x_internal_secret: Optional[str] = Header(None, alias="X-Internal-Secret"),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    expected = (settings.CAPABILITY_HUB_INTERNAL_SECRET or "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="未配置 CAPABILITY_HUB_INTERNAL_SECRET")
    if not x_internal_secret or not compare_digest(x_internal_secret.strip(), expected):
        raise HTTPException(status_code=403, detail="内部鉴权密钥无效")

    emp = db.query(Employee).filter(Employee.emp_no == body.emp_no).first()
    if emp is not None and not emp.is_active:
        raise HTTPException(status_code=403, detail="员工账号已停用，无法生成分享")

    emp_name = (emp.name.strip() if emp and emp.name else "") or body.emp_no
    department = (emp.department.strip() if emp and emp.department else "") or ""

    serialized = validate_and_dump_payload(body.payload)
    expires_at = to_naive_utc(body.expires_at)

    for _ in range(5):
        code = generate_unique_short_code(db)
        row = SharedSnapshot(
            short_code=code,
            emp_no=body.emp_no,
            emp_name=emp_name,
            department=department,
            title=body.title,
            description=body.description,
            payload_json=serialized,
            access_scope=body.access_scope,
            expires_at=expires_at,
        )
        db.add(row)
        try:
            db.commit()
            db.refresh(row)
            return serialize_summary(row, request, include_owner=True, include_services=False)
        except IntegrityError:
            db.rollback()
    raise HTTPException(status_code=500, detail="短链冲突重试失败，请稍后再试")


@router.get("/mine", summary="分页查询当前员工历史分享列表")
async def list_my_shares(
    request: Request,
    q: Optional[str] = Query(None, max_length=128),
    status_filter: Literal["all", "active", "revoked"] = Query("all", alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    query = db.query(SharedSnapshot).filter(SharedSnapshot.emp_no == employee.emp_no)
    if q and q.strip():
        kw = f"%{q.strip()}%"
        query = query.filter(or_(SharedSnapshot.title.ilike(kw), SharedSnapshot.description.ilike(kw)))
    if status_filter == "active":
        now = datetime.utcnow()
        query = query.filter(
            SharedSnapshot.is_revoked.is_(False),
            or_(SharedSnapshot.expires_at.is_(None), SharedSnapshot.expires_at > now),
        )
    elif status_filter == "revoked":
        query = query.filter(SharedSnapshot.is_revoked.is_(True))

    total = query.count()
    rows = (
        query.options(defer(SharedSnapshot.payload_json))
        .order_by(SharedSnapshot.created_at.desc(), SharedSnapshot.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [serialize_summary(r, request, include_services=False) for r in rows],
    }


@router.patch("/{code}", summary="编辑分享属性或一键撤销/恢复")
async def update_share(
    code: str,
    body: ShareUpdateRequest,
    request: Request,
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    row = require_owner_or_admin(code, auth, db)
    fields = body.model_fields_set
    if "title" in fields and body.title is not None:
        row.title = body.title
    if "description" in fields and body.description is not None:
        row.description = body.description
    if "access_scope" in fields and body.access_scope is not None:
        row.access_scope = body.access_scope
    if "expires_at" in fields:
        row.expires_at = to_naive_utc(body.expires_at)
    if "is_revoked" in fields and body.is_revoked is not None:
        row.is_revoked = body.is_revoked

    db.commit()
    db.refresh(row)
    if (
        ("title" in fields and body.title is not None)
        or ("description" in fields and body.description is not None)
        or ("access_scope" in fields and body.access_scope is not None)
        or ("is_revoked" in fields and body.is_revoked is not None)
    ):
        invalidate_share_cover(row.short_code)
    return serialize_summary(row, request, include_owner=True)


@router.delete("/{code}", summary="物理删除分享快照")
async def delete_share(
    code: str,
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    row = require_owner_or_admin(code, auth, db)
    db.delete(row)
    db.commit()
    return {"deleted": True, "short_code": code}


@router.post("/{code}/submit-case", status_code=status.HTTP_201_CREATED, summary="将分享快照一键投稿至案例中心")
async def submit_share_case(
    code: str,
    body: Optional[ShareSubmitCaseRequest] = Body(default=None),
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    return submit_share_to_case(code, employee, body or ShareSubmitCaseRequest(), db)


@router.get("/public/{code}", summary="公开/受控读取分享快照")
async def get_public_share(
    code: str,
    request: Request,
    track_view: bool = Query(True),
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    row = load_accessible_public_share(code, auth, db)
    if track_view:
        db.query(SharedSnapshot).filter(SharedSnapshot.id == row.id).update(
            {SharedSnapshot.view_count: SharedSnapshot.view_count + 1},
            synchronize_session=False,
        )
        db.commit()
        db.refresh(row)

    result = serialize_summary(row, request, include_owner=True)
    result["payload"] = json.loads(row.payload_json)
    return result


@router.post("/public/{code}/like", summary="分享快照轻量点赞")
async def like_public_share(
    code: str,
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    row = load_accessible_public_share(code, auth, db)
    db.query(SharedSnapshot).filter(SharedSnapshot.id == row.id).update(
        {SharedSnapshot.like_count: SharedSnapshot.like_count + 1},
        synchronize_session=False,
    )
    db.commit()
    db.refresh(row)
    return {"short_code": row.short_code, "like_count": row.like_count}


@admin_router.get("", summary="管理员查看全行分享与统计")
async def admin_list_shares(
    request: Request,
    q: Optional[str] = Query(None, max_length=128),
    emp_no: Optional[str] = Query(None, max_length=64),
    status_filter: Literal["all", "active", "revoked", "expired"] = Query("all", alias="status"),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> Dict[str, Any]:
    now = datetime.utcnow()
    total_all = db.query(func.count(SharedSnapshot.id)).scalar() or 0
    revoked_count = db.query(func.count(SharedSnapshot.id)).filter(SharedSnapshot.is_revoked.is_(True)).scalar() or 0
    active_count = (
        db.query(func.count(SharedSnapshot.id))
        .filter(
            SharedSnapshot.is_revoked.is_(False),
            or_(SharedSnapshot.expires_at.is_(None), SharedSnapshot.expires_at > now),
        )
        .scalar()
        or 0
    )
    total_views = db.query(func.coalesce(func.sum(SharedSnapshot.view_count), 0)).scalar() or 0
    total_likes = db.query(func.coalesce(func.sum(SharedSnapshot.like_count), 0)).scalar() or 0

    query = db.query(SharedSnapshot)
    if emp_no and emp_no.strip():
        query = query.filter(SharedSnapshot.emp_no == emp_no.strip())
    if q and q.strip():
        kw = f"%{q.strip()}%"
        query = query.filter(
            or_(
                SharedSnapshot.title.ilike(kw),
                SharedSnapshot.description.ilike(kw),
                SharedSnapshot.emp_name.ilike(kw),
                SharedSnapshot.emp_no.ilike(kw),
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

    total = query.count()
    rows = (
        query.options(defer(SharedSnapshot.payload_json))
        .order_by(SharedSnapshot.created_at.desc(), SharedSnapshot.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
        .all()
    )
    return {
        "stats": {
            "total_shares": total_all,
            "active_shares": active_count,
            "revoked_shares": revoked_count,
            "total_views": int(total_views),
            "total_likes": int(total_likes),
        },
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": [serialize_summary(r, request, include_owner=True, include_services=False) for r in rows],
    }
