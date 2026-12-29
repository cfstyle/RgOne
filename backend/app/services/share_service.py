from __future__ import annotations

import json
import re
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
from backend.app.models.article import Article
from backend.app.models.employee import Employee
from backend.app.models.shared_snapshot import SharedSnapshot
from backend.app.schemas.share import SharePayloadModel, ShareSubmitCaseRequest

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
    share_configured = (settings.RGONE_SHARE_PUBLIC_URL or "").strip().rstrip("/")
    if share_configured:
        return share_configured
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


def build_intranet_share_origin(request: Request) -> str:
    """内网短链基址：优先 RGONE_PUBLIC_URL，其次 RGONE_SHARE_PUBLIC_URL，最后回退请求 Host。"""
    configured = (settings.RGONE_PUBLIC_URL or "").strip().rstrip("/")
    if configured:
        return configured
    share_configured = (settings.RGONE_SHARE_PUBLIC_URL or "").strip().rstrip("/")
    if share_configured:
        return share_configured
    fwd_host = (request.headers.get("X-Forwarded-Host") or "").split(",")[0].strip()
    host = fwd_host or (request.headers.get("Host") or "").strip()
    if host:
        fwd_proto = (request.headers.get("X-Forwarded-Proto") or "").split(",")[0].strip().lower()
        proto = fwd_proto if fwd_proto in {"http", "https"} else request.url.scheme
        return f"{proto}://{host}"
    return str(request.base_url).rstrip("/")


def intranet_share_url(request: Request, short_code: str) -> str:
    return f"{build_intranet_share_origin(request)}/s/{short_code}"


def external_share_url(request: Request, short_code: str) -> str:
    return f"{build_share_origin(request)}/s/{short_code}"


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


def serialize_summary(
    row: SharedSnapshot,
    request: Request,
    *,
    include_owner: bool = False,
    include_services: bool = True,
) -> Dict[str, Any]:
    data: Dict[str, Any] = {
        "short_code": row.short_code,
        "share_url": intranet_share_url(request, row.short_code),
        "external_share_url": external_share_url(request, row.short_code),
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
        "used_services": extract_used_services(row.payload_json) if include_services else [],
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
        if not adm:
            return None
        if adm.emp_no:
            emp = db.query(Employee).filter(Employee.emp_no == adm.emp_no, Employee.is_active.is_(True)).first()
            if not emp:
                return None
        return ("admin", adm.username)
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


def _extract_plain_summary(markdown: str, limit: int = 120) -> str:
    text = re.sub(r"```[\s\S]*?```", " ", markdown or "")
    text = re.sub(r"\[\[RGONE_CHART:[A-Za-z0-9_-]+\]\]", " ", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]+\)", " ", text)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[#>*`~|_]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:limit]


def _merge_case_tags(
    requested_tags: Optional[List[str]],
    used_services: List[Dict[str, str]],
    max_items: int = 6,
) -> str:
    merged: List[str] = []
    seen: set[str] = set()
    for raw in [*(requested_tags or []), *(svc.get("name", "") for svc in used_services)]:
        clean = str(raw or "").strip()
        if clean and clean not in seen:
            seen.add(clean)
            merged.append(clean)
        if len(merged) >= max_items:
            break
    # Ensure serialized JSON stays within Article.tags String(256)
    while merged and len(json.dumps(merged, ensure_ascii=False)) > 256:
        merged.pop()
    return json.dumps(merged, ensure_ascii=False)


def submit_share_to_case(
    code: str,
    employee: Employee,
    body: ShareSubmitCaseRequest,
    db: Session,
) -> Dict[str, Any]:
    row = db.query(SharedSnapshot).filter(SharedSnapshot.short_code == code).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="分享不存在")
    if row.emp_no != employee.emp_no:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="无权投稿他人的分享")
    if row.is_revoked or is_expired(row):
        raise HTTPException(status_code=status.HTTP_410_GONE, detail="该分享已撤销或已过期，无法投稿")

    snapshot_link = f"/s/{row.short_code}"
    snapshot_marker = f"({snapshot_link})"
    duplicate = (
        db.query(Article.id)
        .filter(
            Article.author_emp_no == employee.emp_no,
            Article.review_status.in_(["pending", "published"]),
            Article.content_md.contains(snapshot_marker),
        )
        .first()
    )
    if duplicate is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该分享已投稿至案例中心，无需重复提交",
        )

    try:
        payload = json.loads(row.payload_json or "{}")
    except Exception:
        payload = {}
    if not isinstance(payload, dict):
        payload = {}

    markdown = str(payload.get("markdown") or "").strip()
    question = str(payload.get("question") or "").strip()
    used_services = extract_used_services(row.payload_json)

    parts: List[str] = []
    if question:
        quoted = "\n".join(f"> {line}" if idx > 0 else f"> **提问**：{line}" for idx, line in enumerate(question.splitlines()))
        parts.append(quoted)
    if markdown:
        parts.append(markdown)
    parts.append(f"[查看交互式分析快照]({snapshot_link})")
    content_md = "\n\n".join(parts)

    summary = (row.description or "").strip()[:512] or _extract_plain_summary(markdown, 120)
    category = (body.category or "实战案例").strip()[:64] or "实战案例"
    author_name = (employee.name or "").strip()[:64] or employee.emp_no

    art = Article(
        title=(row.title or "AI 分析成果")[:256],
        summary=summary or None,
        category=category,
        tags=_merge_case_tags(body.tags, used_services, max_items=6),
        content_md=content_md,
        author_emp_no=employee.emp_no,
        author_name=author_name,
        is_pinned=False,
        is_published=False,
        review_status="pending",
    )
    db.add(art)
    db.commit()
    db.refresh(art)
    return {
        "article_id": art.id,
        "title": art.title,
        "review_status": art.review_status,
    }
