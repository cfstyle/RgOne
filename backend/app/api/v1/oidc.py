"""轻量标准 OIDC Provider 路由（供内网 LibreChat 等受信任应用单点登录）。"""

from __future__ import annotations

import base64
import hmac
import json
from typing import Any, Dict, Optional
from urllib.parse import quote, urlencode, urlparse

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.security import decode_access_token
from backend.app.models.admin_user import AdminUser
from backend.app.models.employee import Employee
from backend.app.services.init_db import parse_bootstrap_admin_emp_nos
from backend.app.services.oidc_service import oidc_service

router = APIRouter(prefix="/oidc", tags=["OIDC 单点登录"])


def _require_enabled() -> None:
    if not settings.OIDC_ENABLED:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="OIDC Provider 未启用")


def _get_issuer(request: Request) -> str:
    configured = (settings.OIDC_ISSUER_URL or "").strip().rstrip("/")
    if configured:
        return configured
    return f"{str(request.base_url).rstrip('/')}/api/v1/oidc"


def _get_allowed_redirect_uris() -> set[str]:
    return {
        item.strip()
        for item in (settings.OIDC_REDIRECT_URIS or "").split(",")
        if item.strip()
    }


def _extract_emp_jwt(request: Request) -> str:
    cookie_val = (request.cookies.get("rgone_emp_session") or "").strip()
    if cookie_val:
        return cookie_val
    auth_hdr = (request.headers.get("Authorization") or "").strip()
    if auth_hdr.lower().startswith("bearer "):
        return auth_hdr[7:].strip()
    return ""


def _resolve_active_employee_and_sid(token: str, db: Session) -> tuple[Optional[Employee], str]:
    if not token:
        return None, ""
    payload = decode_access_token(token)
    if not payload or payload.get("role") != "employee":
        return None, ""
    sub = str(payload.get("sub") or "").strip()
    if not sub:
        return None, ""
    sid = str(payload.get("sid") or "").strip()
    if oidc_service.is_session_revoked(sid):
        return None, ""
    emp = db.query(Employee).filter(Employee.emp_no == sub, Employee.is_active.is_(True)).first()
    return emp, sid


def _resolve_active_employee_from_token(token: str, db: Session) -> Optional[Employee]:
    emp, _sid = _resolve_active_employee_and_sid(token, db)
    return emp


def _resolve_safe_logout_redirect(post_logout_redirect_uri: str, state: str = "") -> str:
    candidate = (post_logout_redirect_uri or "").strip()
    target = "/"
    if candidate and not any(ch in candidate for ch in ("\r", "\n", "\\")):
        if candidate.startswith("/") and not candidate.startswith("//"):
            target = candidate
        else:
            parsed = urlparse(candidate)
            if parsed.scheme.lower() in ("http", "https") and parsed.netloc:
                allowed_origins = {
                    (urlparse(u).scheme.lower(), urlparse(u).netloc.lower())
                    for u in _get_allowed_redirect_uris()
                }
                if (parsed.scheme.lower(), parsed.netloc.lower()) in allowed_origins:
                    target = candidate
    if state:
        sep = "&" if "?" in target else "?"
        target = f"{target}{sep}{urlencode({'state': state})}"
    return target


def _resolve_oidc_roles(emp_no: str, db: Session) -> list[str]:
    if emp_no in set(parse_bootstrap_admin_emp_nos()):
        return ["ADMIN", "USER"]
    admin = (
        db.query(AdminUser)
        .filter(
            (AdminUser.emp_no == emp_no) | (AdminUser.username == emp_no),
            AdminUser.is_active.is_(True),
        )
        .first()
    )
    return ["ADMIN", "USER"] if admin else ["USER"]


def _extract_client_credentials(request: Request, form_or_json: Dict[str, Any]) -> tuple[str, str]:
    auth_hdr = (request.headers.get("Authorization") or "").strip()
    if auth_hdr.lower().startswith("basic "):
        try:
            decoded = base64.b64decode(auth_hdr[6:].strip()).decode("utf-8")
            if ":" in decoded:
                cid, csec = decoded.split(":", 1)
                return cid, csec
        except Exception:
            pass
    return (
        str(form_or_json.get("client_id") or "").strip(),
        str(form_or_json.get("client_secret") or ""),
    )


@router.get("/.well-known/openid-configuration", summary="OIDC Discovery 元数据")
def openid_configuration(request: Request):
    _require_enabled()
    issuer = _get_issuer(request)
    return {
        "issuer": issuer,
        "authorization_endpoint": f"{issuer}/authorize",
        "token_endpoint": f"{issuer}/token",
        "userinfo_endpoint": f"{issuer}/userinfo",
        "end_session_endpoint": f"{issuer}/end-session",
        "jwks_uri": f"{issuer}/jwks",
        "response_types_supported": ["code"],
        "grant_types_supported": ["authorization_code", "refresh_token"],
        "subject_types_supported": ["public"],
        "id_token_signing_alg_values_supported": ["RS256"],
        "scopes_supported": ["openid", "profile", "email"],
        "token_endpoint_auth_methods_supported": ["client_secret_post", "client_secret_basic"],
        "code_challenge_methods_supported": ["S256", "plain"],
        "claims_supported": [
            "sub",
            "preferred_username",
            "name",
            "email",
            "department",
            "dept_code",
            "roles",
        ],
    }


@router.get("/jwks", summary="OIDC RS256 公钥 JWKS")
def jwks():
    _require_enabled()
    return oidc_service.get_jwks()


@router.get("/authorize", summary="OIDC 授权端点（支持同源 Cookie 无感单点登录）")
def authorize(
    request: Request,
    client_id: str = Query(...),
    response_type: str = Query(...),
    redirect_uri: str = Query(...),
    scope: str = Query("openid profile email"),
    state: str = Query(""),
    nonce: str = Query(""),
    code_challenge: str = Query(""),
    code_challenge_method: str = Query(""),
    db: Session = Depends(get_db),
):
    _require_enabled()
    del scope
    if client_id != settings.OIDC_CLIENT_ID:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid client_id")
    if response_type != "code":
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Unsupported response_type")
    if redirect_uri not in _get_allowed_redirect_uris():
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="redirect_uri not allowed")

    emp, sid = _resolve_active_employee_and_sid(_extract_emp_jwt(request), db)
    # 策略 A：若未登录或旧 Cookie 不含 sid，强制重新登录换发带 sid 的新会话（保证两端同步持有同一 sid）
    if not emp or not sid:
        authorize_path = f"/api/v1/oidc/authorize?{request.url.query}" if request.url.query else "/api/v1/oidc/authorize"
        login_url = f"/?oidc_next={quote(authorize_path, safe='')}"
        return RedirectResponse(url=login_url, status_code=status.HTTP_302_FOUND)

    code = oidc_service.issue_code(
        emp_no=emp.emp_no,
        client_id=client_id,
        redirect_uri=redirect_uri,
        nonce=nonce,
        code_challenge=code_challenge,
        code_challenge_method=code_challenge_method,
        sid=sid,
    )
    params = {"code": code}
    if state:
        params["state"] = state
    sep = "&" if "?" in redirect_uri else "?"
    return RedirectResponse(url=f"{redirect_uri}{sep}{urlencode(params)}", status_code=status.HTTP_302_FOUND)


@router.post("/token", summary="OIDC 授权码换取 Token")
async def token(
    request: Request,
    db: Session = Depends(get_db),
):
    _require_enabled()
    data: Dict[str, Any] = {}
    content_type = (request.headers.get("Content-Type") or "").lower()
    if "application/json" in content_type:
        try:
            parsed = await request.json()
            if isinstance(parsed, dict):
                data = parsed
        except Exception:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload")
    else:
        form = await request.form()
        data = {k: v for k, v in form.items()}

    client_id, client_secret = _extract_client_credentials(request, data)
    expected_secret = settings.OIDC_CLIENT_SECRET or ""
    if (
        not expected_secret
        or client_id != settings.OIDC_CLIENT_ID
        or not hmac.compare_digest(client_secret, expected_secret)
    ):
        return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"error": "invalid_client"})

    grant_type = str(data.get("grant_type") or "").strip()
    issuer = _get_issuer(request)

    if grant_type == "refresh_token":
        raw_rt = str(data.get("refresh_token") or "").strip()
        rt_claims = oidc_service.verify_refresh_token_claims(raw_rt, client_id=client_id)
        if not rt_claims:
            return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": "invalid_grant"})
        emp_no = str(rt_claims.get("sub") or "").strip()
        sid = str(rt_claims.get("sid") or "").strip()
        emp = db.query(Employee).filter(
            Employee.emp_no == emp_no,
            Employee.is_active.is_(True),
        ).first()
        if not emp:
            return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"error": "invalid_grant"})
        roles = _resolve_oidc_roles(emp.emp_no, db)
        id_token = oidc_service.sign_id_token(
            emp_no=emp.emp_no,
            name=emp.name,
            client_id=client_id,
            issuer=issuer,
            roles=roles,
            sid=sid,
        )
        access_token, expires_in = oidc_service.sign_access_token(
            emp_no=emp.emp_no,
            name=emp.name,
            roles=roles,
            client_id=client_id,
            sid=sid,
        )
        refresh_token = oidc_service.sign_refresh_token(
            emp_no=emp.emp_no,
            client_id=client_id,
            sid=sid,
        )
        return {
            "access_token": access_token,
            "id_token": id_token,
            "refresh_token": refresh_token,
            "token_type": "Bearer",
            "expires_in": expires_in,
        }

    if grant_type != "authorization_code":
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={"error": "unsupported_grant_type"},
        )

    code = str(data.get("code") or "").strip()
    redirect_uri = str(data.get("redirect_uri") or "").strip()
    code_verifier = str(data.get("code_verifier") or "").strip()

    record = oidc_service.consume_code(code)
    if not record:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": "invalid_grant"})
    if record["client_id"] != client_id or not redirect_uri or record["redirect_uri"] != redirect_uri:
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": "invalid_grant"})
    if not oidc_service.verify_pkce(
        code_verifier,
        record.get("code_challenge", ""),
        record.get("code_challenge_method", ""),
    ):
        return JSONResponse(status_code=status.HTTP_400_BAD_REQUEST, content={"error": "invalid_grant"})

    emp = db.query(Employee).filter(
        Employee.emp_no == record["emp_no"],
        Employee.is_active.is_(True),
    ).first()
    if not emp:
        return JSONResponse(status_code=status.HTTP_401_UNAUTHORIZED, content={"error": "invalid_grant"})

    roles = _resolve_oidc_roles(emp.emp_no, db)
    sid = str(record.get("sid") or "").strip()
    id_token = oidc_service.sign_id_token(
        emp_no=emp.emp_no,
        name=emp.name,
        client_id=client_id,
        issuer=issuer,
        nonce=record.get("nonce", ""),
        roles=roles,
        sid=sid,
    )
    access_token, expires_in = oidc_service.sign_access_token(
        emp_no=emp.emp_no,
        name=emp.name,
        roles=roles,
        client_id=client_id,
        sid=sid,
    )
    refresh_token = oidc_service.sign_refresh_token(
        emp_no=emp.emp_no,
        client_id=client_id,
        sid=sid,
    )
    return {
        "access_token": access_token,
        "id_token": id_token,
        "refresh_token": refresh_token,
        "token_type": "Bearer",
        "expires_in": expires_in,
    }


@router.get("/userinfo", summary="OIDC 用户信息端点")
def userinfo(request: Request, db: Session = Depends(get_db)):
    _require_enabled()
    auth_hdr = (request.headers.get("Authorization") or "").strip()
    if not auth_hdr.lower().startswith("bearer "):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Missing bearer token")
    bearer = auth_hdr[7:].strip()
    emp = _resolve_active_employee_from_token(bearer, db)
    if not emp:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid or inactive user token")
    return {
        "sub": emp.emp_no,
        "preferred_username": emp.emp_no,
        "name": emp.name,
        "email": f"{emp.emp_no}@rgrcb.local",
        "email_verified": True,
        "department": emp.department or "",
        "dept_code": emp.dept_code or "",
        "roles": _resolve_oidc_roles(emp.emp_no, db),
    }


@router.get("/end-session", summary="OIDC 单点登出端点（RP-Initiated SLO）")
def end_session(
    request: Request,
    id_token_hint: str = Query(""),
    post_logout_redirect_uri: str = Query(""),
    client_id: str = Query(""),
    state: str = Query(""),
):
    _require_enabled()
    del client_id
    cleared_emp_no = ""
    cleared_sid = ""
    cookie_jwt = (request.cookies.get("rgone_emp_session") or "").strip()
    if cookie_jwt:
        payload = decode_access_token(cookie_jwt)
        if payload and payload.get("role") == "employee":
            cleared_emp_no = str(payload.get("sub") or "").strip()
            cleared_sid = str(payload.get("sid") or "").strip()
    if not cleared_sid and id_token_hint:
        cleared_sid = oidc_service.extract_sid_from_id_token_hint(id_token_hint) or ""
    if cleared_sid:
        oidc_service.revoke_session(cleared_sid)

    target_url = _resolve_safe_logout_redirect(post_logout_redirect_uri, state=state)
    safe_target_js = json.dumps(target_url).replace("</", "<\\/")
    safe_emp_js = json.dumps(cleared_emp_no).replace("</", "<\\/")
    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8" />
  <meta http-equiv="Cache-Control" content="no-store" />
  <title>正在退出登录...</title>
</head>
<body>
  <script>
    (function () {{
      try {{
        var emp = {safe_emp_js};
        localStorage.removeItem('rgone_emp_token');
        localStorage.removeItem('rgone_emp_no');
        localStorage.removeItem('rgone_emp_name');
        if (emp && localStorage.getItem('rgone_admin_username') === emp) {{
          localStorage.removeItem('rgone_admin_token');
          localStorage.removeItem('rgone_admin_username');
          localStorage.removeItem('rgone_admin_role');
          localStorage.removeItem('rgone_admin_display_name');
        }}
      }} catch (e) {{}}
      window.location.replace({safe_target_js});
    }})();
  </script>
</body>
</html>"""
    resp = HTMLResponse(content=html, headers={"Cache-Control": "no-store"})
    resp.delete_cookie("rgone_emp_session", path="/")
    return resp
