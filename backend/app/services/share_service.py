from __future__ import annotations

import json
import secrets
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

from fastapi import HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.datetime_utils import to_utc_iso
from backend.app.core.security import decode_access_token
from backend.app.models.admin_user import AdminUser
from backend.app.models.employee import Employee
from backend.app.models.shared_snapshot import SharedSnapshot
from backend.app.schemas.share import SharePayloadModel

# 避开易混淆字符 0/O/1/l/I
_SHORT_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"
_MAX_PAYLOAD_BYTES = 2 * 1024 * 1024


def to_naive_utc(dt: Optional[datetime]) -> Optional[datetime]:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt
    return dt.astimezone(timezone.utc).replace(tzinfo=None)


def is_expired(row: SharedSnapshot, now: Optional[datetime] = None) -> bool:
    if row.expires_at is None:
        return False
    return row.expires_at <= (now or datetime.utcnow())


def build_share_origin(request: Request) -> str:
    configured = (settings.RGONE_PUBLIC_URL or "").strip().rstrip("/")
    if configured:
        return configured
    fwd_host = (request.headers.get("X-Forwarded-Host") or "").split(",")[0].strip()
    host = fwd_host or (request.headers.get("Host") or "").strip()
    if host:
        fwd_proto = (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        proto = fwd_proto if fwd_proto in {"http", "https"} else request.url.scheme
        return f"{proto}://{host}"
    return str(request.base_url).rstrip("/")


def share_url(request: Request, short_code: str) -> str:
    return f"{build_share_origin(request)}/s/{short_code}"


def extract_used_services(payload_json: str) -> List[Dict[str, str]]:
    try:
        data = json.loads(payload_json)
    except Exception:
        return []
    items = data.get("used_services") if isinstance(data, dict) else None
    if not isinstance(items, list):
        return []
    result: List[Dict[str, str]] = []
    for item in items:
        if isinstance(item, dict) and isinstance(item.get("id"), str) and isinstance(item.get("name"), str):
            result.append({"id": item["id"], "name": item["name"]})
    return result


def serialize_summary(row: SharedSnapshot, request: Request, *, include_owner: bool = False) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "short_code": row.short_code,
        "share_url": share_url(request, row.short_code),
        "title": row.title,
        "description": row.description,
        "access_scope": row.access_scope,
        "view_count": row.view_count,
        "like_count": row.like_count,
        "is_revoked": bool(row.is_revoked),
        "is_expired": is_expired(row),
        "expires_at": to_utc_iso(row.expires_at),
        "created_at": to_utc_iso(row.created_at),
        "updated_at": to_utc_iso(row.updated_at),
        "used_services": extract_used_services(row.payload_json),
    }
    if include_owner:
        data.update({
            "emp_no": row.emp_no,
            "emp_name": row.emp_name,
            "department": row.department,
        })
    return data


def generate_unique_short_code(db: Session, length: int = 8) -> str:
    for _ in range(16):
        code = "".join(secrets.choice(_SHORT_CODE_ALPHABET) for _ in range(length))
        exists = db.query(SharedSnapshot.id).filter(SharedSnapshot.short_code == code).first()
        if not exists:
            return code
    raise HTTPException(status_code=500, detail="短链生成失败，请稍后重试")


def resolve_viewer(
    auth: Optional[HTTPAuthorizationCredentials],
    db: Session,
) -> Optional[Tuple[str, str]]:
    """支持员工或管理员 JWT 的可选鉴权，返回 ('employee'|'admin', subject) 或 None。"""
    if not auth or not auth.credentials:
        return None
    try:
        payload = decode_access_token(auth.credentials)
    except Exception:
        return None
    if not payload:
        return None
    role = payload.get("role")
    sub = payload.get("sub")
    if not sub:
        return None
    if role == "employee":
        emp = db.query(Employee).filter(Employee.emp_no == sub, Employee.is_active.is_(True)).first()
        return ("employee", emp.emp_no) if emp else None
    if role == "admin":
        adm = db.query(AdminUser).filter(AdminUser.username == sub, AdminUser.is_active.is_(True)).first()
        return ("admin", adm.username) if adm else None
    return None


def require_owner_or_admin(
    code: str,
    auth: Optional[HTTPAuthorizationCredentials],
    db: Session,
) -> SharedSnapshot:
    viewer = resolve_viewer(auth, db)
    if viewer is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少有效身份凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )
    row = db.query(SharedSnapshot).filter(SharedSnapshot.short_code == code).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分享不存在")
    role, sub = viewer
    if role != "admin" and row.emp_no != sub:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权操作他人的分享")
    return row


def validate_and_dump_payload(payload: SharePayloadModel) -> str:
    if not payload.markdown.strip() and not payload.charts:
        raise HTTPException(status_code=422, detail="分享内容不能为空，至少需包含 Markdown 正文或图表")
    serialized = json.dumps(payload.model_dump(mode="json"), ensure_ascii=False, separators=(",", ":"))
    if len(serialized.encode("utf-8")) > _MAX_PAYLOAD_BYTES:
        raise HTTPException(status_code=413, detail="分享内容体积超过 2MB 上限")
    return serialized


def load_accessible_public_share(
    code: str,
    auth: Optional[HTTPAuthorizationCredentials],
    db: Session,
) -> SharedSnapshot:
    row = db.query(SharedSnapshot).filter(SharedSnapshot.short_code == code).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分享不存在")
    if row.is_revoked or is_expired(row):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="该分享已撤销或已过期")
    if row.access_scope == "login" and resolve_viewer(auth, db) is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="该分享仅限行内员工查看，请登录后继续",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return row
