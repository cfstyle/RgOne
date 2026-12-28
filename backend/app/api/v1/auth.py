from __future__ import annotations
import logging
import secrets
from datetime import timedelta
from hmac import compare_digest
from typing import Optional
from fastapi import APIRouter, Depends, Header, Request, Response, HTTPException, status
from pydantic import BaseModel
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.security import verify_password, create_access_token, decode_access_token
from backend.app.models.admin_user import AdminUser, normalize_admin_role
from backend.app.models.employee import Employee
from backend.app.schemas.auth import (
    EmpLookupRequest,
    EmpLookupResponse,
    EmpVerifyRequest,
    AdminLoginRequest,
    SendCodeRequest,
    SendCodeResponse,
    UnifiedLoginRequest,
    TokenResponse,
)
from backend.app.services.auth_service import AuthService
from backend.app.services.audit_service import AuditService
from backend.app.services.init_db import ensure_bootstrap_admins
from backend.app.services.oidc_service import oidc_service
from backend.app.services.xiaomishu_service import XiaomishuService
from backend.app.api.deps import get_client_ip, is_admin_record_effective

router = APIRouter(prefix="/auth", tags=["认证与身份核验"])
logger = logging.getLogger("auth")


def _is_local_break_glass_account(db: Session, account: str) -> Optional[AdminUser]:
    """仅无 emp_no 的本地应急管理员走密码登录分支"""
    if not account:
        return None
    admin = db.query(AdminUser).filter(
        AdminUser.username == account,
        AdminUser.emp_no.is_(None),
    ).first()
    if admin:
        return admin
    return None


def _build_admin_jwt(admin: AdminUser) -> tuple[str, int, str]:
    normalized_role = normalize_admin_role(admin.role)
    # auditor 仅授予 hub:audit 只读审计作用域，绝不授予 hub:admin
    scopes = ["hub:audit"] if normalized_role == "auditor" else ["hub:admin"]
    payload = {
        "sub": admin.username,
        "role": "admin",
        "admin_role": normalized_role,
        "scopes": scopes,
        "hub_admin": normalized_role != "auditor",
    }
    expires_in = settings.ADMIN_JWT_EXPIRE_HOURS * 3600
    token = create_access_token(payload, expires_delta=timedelta(hours=settings.ADMIN_JWT_EXPIRE_HOURS))
    return token, expires_in, normalized_role


def _perform_local_admin_password_login(
    *,
    username: str,
    password: str,
    request: Request,
    db: Session,
) -> TokenResponse:
    client_ip = get_client_ip(request)
    if not settings.ADMIN_PASSWORD_LOGIN_ENABLED:
        AuditService.record_detached(
            actor_type="admin",
            actor_id=username or "unknown",
            action="auth.admin_login.denied",
            category="auth",
            result="denied",
            detail={"break_glass": True, "reason": "password_login_disabled"},
            request=request,
            error_reason="本地应急管理员密码登录已关闭",
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="本地应急管理员密码登录已关闭，请使用员工工号小秘书验证码登录",
        )

    # 失败锁定检查（账号 + IP 双维度，与员工路径保持一致）
    try:
        AuthService._check_and_raise_lockout(db, "admin_user", username)
        AuthService._check_and_raise_lockout(db, "ip", client_ip)
    except HTTPException as exc:
        AuditService.record_detached(
            actor_type="admin",
            actor_id=username or "unknown",
            action="auth.admin_login.locked",
            category="auth",
            result="denied",
            detail={"break_glass": True},
            request=request,
            error_reason=str(exc.detail),
        )
        raise

    admin = db.query(AdminUser).filter(
        AdminUser.username == username,
    ).first()

    # 显式拒绝：不存在、已停用、绑定了员工工号（必须走小秘书验证码）、无密码哈希、密码不匹配
    if (
        not admin
        or not admin.is_active
        or admin.emp_no
        or not admin.password_hash
        or not verify_password(password, admin.password_hash)
    ):
        fail_count = AuthService._record_failure(db, "admin_user", username)
        AuthService._record_failure(db, "ip", client_ip)
        remain = max(0, settings.AUTH_MAX_FAILURES - fail_count)
        reason = "管理员用户名或密码错误"
        if admin and admin.emp_no:
            reason = "工号绑定管理员禁止使用密码登录，请使用小秘书验证码"
        elif admin and not admin.is_active:
            reason = "管理员账号已停用"
        AuditService.record_detached(
            actor_type="admin",
            actor_id=username or "unknown",
            actor_name=admin.display_name if admin else "",
            actor_role=normalize_admin_role(admin.role) if admin else "",
            action="auth.admin_login.failed",
            category="auth",
            result="failed",
            detail={"break_glass": True, "fail_count": fail_count, "remaining_attempts": remain},
            request=request,
            error_reason=reason,
        )
        if remain == 0:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail=f"管理员密码连续输错达上限，账号已被临时锁定 {settings.AUTH_LOCKOUT_MINUTES} 分钟",
            )
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="管理员用户名或密码错误",
        )

    AuthService._clear_failure(db, "admin_user", username)
    AuthService._clear_failure(db, "ip", client_ip)
    db.commit()

    token, expires_in, normalized_role = _build_admin_jwt(admin)
    AuditService.record_detached(
        actor_type="admin",
        actor_id=admin.username,
        actor_name=admin.display_name or admin.username,
        actor_role=normalized_role,
        action="auth.admin_login.success",
        category="auth",
        result="success",
        detail={"break_glass": True, "auth_method": "password"},
        request=request,
    )

    return TokenResponse(
        access_token=token,
        token_type="bearer",
        expires_in=expires_in,
        user_type="admin",
        username=admin.username,
        admin_access_token=token,
        admin_expires_in=expires_in,
        admin_username=admin.username,
        admin_role=normalized_role,
        admin_display_name=admin.display_name or admin.username,
    )


@router.post("/send-code", response_model=SendCodeResponse, summary="获取登录动态验证码")
async def send_code(
    req: SendCodeRequest,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    输入工号或账号获取验证码：
    1. 仅无 emp_no 的本地应急 admin 账号返回无需验证码、直接输密码；
    2. 其余工号（含绑定 emp_no 的管理员）均校验白名单后推送 6 位小秘书验证码。
    """
    account = req.account.strip()
    if not account:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请输入工号或管理账号")

    client_ip = get_client_ip(request)

    # 1. 仅本地应急 break-glass 管理员账号走密码分支
    if account.lower() == settings.INIT_ADMIN_USERNAME.lower() or _is_local_break_glass_account(db, account):
        return SendCodeResponse(
            success=True,
            is_admin=True,
            message="本地应急管理员账号无需验证码，请直接输入密码登录",
            cooldown=0
        )

    # 2. 员工白名单校验
    employee = db.query(Employee).filter(
        Employee.emp_no == account,
        Employee.is_active.is_(True)
    ).first()

    if not employee:
        AuditService.record_detached(
            actor_type="employee",
            actor_id=account,
            action="auth.send_code.rejected",
            category="auth",
            result="failed",
            request=request,
            error_reason="工号不存在或已停用",
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"未检索到工号【{account}】信息，请核对工号或联系管理员导入白名单"
        )

    # 3. 发送小秘书验证码（各 worker 共享存储，无敏感码回传）
    ok, msg = await XiaomishuService.send_verification_code(
        db=db,
        emp_no=employee.emp_no,
        employee_name=employee.name,
        client_ip=client_ip
    )
    if not ok:
        if "频繁" in msg:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=msg)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    return SendCodeResponse(
        success=True,
        is_admin=False,
        message=msg,
        cooldown=60
    )


@router.post("/login", response_model=TokenResponse, summary="统一登录（工号验证码 / 本地应急管理员密码）")
async def unified_login(
    req: UnifiedLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db)
):
    """
    统一登录入口：
    - 本地应急管理员（无 emp_no）：输入密码校验登录（break-glass）
    - 员工（含绑定 emp_no 的管理员）：输入工号 + 小秘书 6 位验证码；
      若该工号同时拥有有效后台权限，同步签发短时效 admin_access_token。
    """
    account = req.account.strip()
    if not account:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请输入工号或管理账号")

    client_ip = get_client_ip(request)

    # 分支 1：仅本地应急 break-glass 管理员账号走密码登录
    if account.lower() == settings.INIT_ADMIN_USERNAME.lower() or _is_local_break_glass_account(db, account):
        if not req.password:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请输入管理员密码")
        return _perform_local_admin_password_login(
            username=account,
            password=req.password,
            request=request,
            db=db,
        )

    # 分支 2：员工验证码登录（含绑定工号的管理员）
    if not req.code:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="请输入 6 位动态验证码")

    employee = db.query(Employee).filter(
        Employee.emp_no == account,
        Employee.is_active.is_(True)
    ).first()

    if not employee:
        AuditService.record_detached(
            actor_type="employee",
            actor_id=account,
            action="auth.employee_login.failed",
            category="auth",
            result="failed",
            request=request,
            error_reason="工号不存在或已被停用",
        )
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="工号不存在或已被停用"
        )

    # 校验验证码（原子消费与多进程防重放）
    try:
        is_valid, msg = XiaomishuService.verify_code(
            db=db,
            emp_no=employee.emp_no,
            input_code=req.code,
            client_ip=client_ip
        )
    except HTTPException as exc:
        AuditService.record_detached(
            actor_type="employee",
            actor_id=employee.emp_no,
            actor_name=employee.name,
            actor_role="employee",
            action="auth.employee_login.locked",
            category="auth",
            result="denied",
            request=request,
            error_reason=str(exc.detail),
        )
        raise

    if not is_valid:
        AuditService.record_detached(
            actor_type="employee",
            actor_id=employee.emp_no,
            actor_name=employee.name,
            actor_role="employee",
            action="auth.employee_login.failed",
            category="auth",
            result="failed",
            request=request,
            error_reason=msg,
        )
        if "锁定" in msg:
            raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail=msg)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=msg)

    # 首次登录自动从 new-api 尝试申领专属 Token 并加密存储（解耦设计：网关故障不阻断登录会话）
    if not employee.token:
        try:
            await AuthService.claim_employee_token(db, employee)
        except Exception as e:
            logger.warning(f"员工 {employee.emp_no} 登录时自动申领 Key 未就绪 (网关异常): {e}")

    # 登录时兜底确保 ADMIN_BOOTSTRAP_EMP_NOS 对应管理员记录存在且有效
    ensure_bootstrap_admins(db, emp_no_only=employee.emp_no)
    db.commit()

    # 签发员工 JWT（主 role 严格保持 "employee"；每次独立登录分配唯一 sid 实现端级隔离）
    emp_expires_in = settings.JWT_EXPIRE_DAYS * 86400
    session_id = secrets.token_hex(16)
    jwt_token = create_access_token(
        {
            "sub": employee.emp_no,
            "name": employee.name,
            "department": employee.department,
            "role": "employee",
            "sid": session_id,
        },
        expires_delta=timedelta(days=settings.JWT_EXPIRE_DAYS),
    )

    # 若绑定了有效管理员权限，同时签发短时效管理员 JWT（主 role 严格保持 "admin"）
    admin_rec = db.query(AdminUser).filter(
        AdminUser.emp_no == employee.emp_no,
        AdminUser.is_active.is_(True),
    ).first()

    admin_token = None
    admin_expires_in = None
    admin_username = None
    admin_role = None
    admin_display_name = None
    if admin_rec:
        admin_token, admin_expires_in, admin_role = _build_admin_jwt(admin_rec)
        admin_username = admin_rec.username
        admin_display_name = admin_rec.display_name or employee.name

    AuditService.record_detached(
        actor_type="employee",
        actor_id=employee.emp_no,
        actor_name=employee.name,
        actor_role=admin_role or "employee",
        action="auth.employee_login.success",
        category="auth",
        result="success",
        detail={
            "auth_method": "xiaomishu_otp",
            "has_admin_access": bool(admin_token),
            "admin_role": admin_role,
        },
        request=request,
    )

    # 同步下发同源 HttpOnly 会话 Cookie，供 /api/v1/oidc/authorize 无感静默单点登录
    response.set_cookie(
        key="rgone_emp_session",
        value=jwt_token,
        httponly=True,
        samesite="lax",
        path="/",
        secure=(settings.app_mode == "production" and request.url.scheme == "https"),
        max_age=emp_expires_in,
    )

    return TokenResponse(
        access_token=jwt_token,
        token_type="bearer",
        expires_in=emp_expires_in,
        user_type="employee",
        emp_no=employee.emp_no,
        name=employee.name,
        admin_access_token=admin_token,
        admin_expires_in=admin_expires_in,
        admin_username=admin_username,
        admin_role=admin_role,
        admin_display_name=admin_display_name,
    )


@router.get("/session", summary="同步同源员工会话状态（基于 HttpOnly Cookie）")
def employee_session(
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
):
    response.headers["Cache-Control"] = "no-store"
    onechat_public_url = (settings.ONECHAT_PUBLIC_URL or "").strip().rstrip("/")
    cookie_jwt = (request.cookies.get("rgone_emp_session") or "").strip()
    if not cookie_jwt:
        return {"authenticated": False, "onechat_public_url": onechat_public_url}
    payload = decode_access_token(cookie_jwt)
    emp_no = str((payload or {}).get("sub") or "").strip()
    if (
        not payload
        or payload.get("role") != "employee"
        or not emp_no
        or oidc_service.is_session_revoked(payload.get("sid"))
    ):
        response.delete_cookie("rgone_emp_session", path="/")
        return {"authenticated": False, "onechat_public_url": onechat_public_url}
    employee = (
        db.query(Employee)
        .filter(Employee.emp_no == emp_no, Employee.is_active.is_(True))
        .first()
    )
    if not employee:
        response.delete_cookie("rgone_emp_session", path="/")
        return {"authenticated": False, "onechat_public_url": onechat_public_url}
    return {
        "authenticated": True,
        "access_token": cookie_jwt,
        "emp_no": employee.emp_no,
        "name": employee.name,
        "onechat_public_url": onechat_public_url,
    }


@router.post("/logout", summary="退出员工登录（仅吊销当前 sid 并清理同源 OIDC 会话 Cookie）")
def employee_logout(request: Request, response: Response):
    raw_token = (request.cookies.get("rgone_emp_session") or "").strip()
    if not raw_token:
        auth_hdr = (request.headers.get("Authorization") or "").strip()
        if auth_hdr.lower().startswith("bearer "):
            raw_token = auth_hdr[7:].strip()
    if raw_token:
        payload = decode_access_token(raw_token)
        if payload and payload.get("role") == "employee":
            sid = str(payload.get("sid") or "").strip()
            if sid:
                oidc_service.revoke_session(sid)
    response.delete_cookie("rgone_emp_session", path="/")
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.post("/emp/lookup", response_model=EmpLookupResponse, summary="员工工号查验（脱敏核对）")
def emp_lookup(req: EmpLookupRequest, db: Session = Depends(get_db)):
    """
    第一步：员工仅输入工号。
    系统校验是否存在，返回脱敏姓名（如 陈*）与所在部门，绝不泄露全名与 API Key。
    """
    return AuthService.lookup_employee(db, req.emp_no)


@router.post("/emp/verify", response_model=TokenResponse, summary="员工双向精准匹配（已下线）")
async def emp_verify(
    req: EmpVerifyRequest,
    request: Request,
    db: Session = Depends(get_db)
):
    """
    生产环境已下线工号+姓名签发凭证的能力，防止身份冒领。
    返回 403 Forbidden 并引导使用统一登录获取动态验证码。
    """
    raise HTTPException(
        status_code=status.HTTP_403_FORBIDDEN,
        detail="工号+姓名直接登录已停用，请通过统一登录获取小秘书动态验证码"
    )


@router.post("/admin/login", response_model=TokenResponse, summary="本地应急管理员账号密码登录 (break-glass)")
def admin_login(
    req: AdminLoginRequest,
    request: Request,
    db: Session = Depends(get_db),
):
    """本地应急管理员登录入口，接入 IP/UA 采集、失败锁定与 break-glass 审计"""
    return _perform_local_admin_password_login(
        username=req.username.strip(),
        password=req.password,
        request=request,
        db=db,
    )


class InternalIntrospectRequest(BaseModel):
    token: str


def _verify_internal_secret(x_internal_secret: Optional[str]) -> None:
    expected = (settings.CAPABILITY_HUB_INTERNAL_SECRET or "").strip()
    if not expected:
        raise HTTPException(status_code=503, detail="未配置 CAPABILITY_HUB_INTERNAL_SECRET")
    if not x_internal_secret or not compare_digest(x_internal_secret.strip(), expected):
        raise HTTPException(status_code=403, detail="内部鉴权密钥无效")


@router.get("/internal/employees/{emp_no}", summary="内部服务调用：查询员工组织画像（供 ACH 网关透传上下文）")
def internal_get_employee_context(
    emp_no: str,
    x_internal_secret: Optional[str] = Header(None, alias="X-Internal-Secret"),
    db: Session = Depends(get_db),
):
    _verify_internal_secret(x_internal_secret)
    emp = db.query(Employee).filter(Employee.emp_no == emp_no.strip()).first()
    if not emp:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="员工记录未找到")
    return {
        "user_id": emp.emp_no or "",
        "name": emp.name or "",
        "dept_code": emp.dept_code or "",
        "dept_name": emp.department or "",
        "role": emp.job_title or "",
        "seclevel": emp.seclevel or "",
        "is_active": bool(emp.is_active),
    }


@router.post("/internal/introspect", summary="内部服务调用：核验 JWT 及员工/管理员当前实时有效状态")
def internal_introspect(
    req: InternalIntrospectRequest,
    x_internal_secret: Optional[str] = Header(None, alias="X-Internal-Secret"),
    db: Session = Depends(get_db),
):
    _verify_internal_secret(x_internal_secret)

    payload = decode_access_token(req.token)
    if not payload:
        return {"active": False, "reason": "invalid_or_expired"}

    role = payload.get("role")
    sub = payload.get("sub")
    if not sub:
        return {"active": False, "reason": "missing_sub"}

    if role == "employee":
        if oidc_service.is_session_revoked(payload.get("sid")):
            return {"active": False, "reason": "session_revoked"}
        emp = db.query(Employee).filter(Employee.emp_no == sub, Employee.is_active.is_(True)).first()
        if not emp:
            return {"active": False, "reason": "employee_inactive"}
        return {
            "active": True,
            "role": "employee",
            "sub": emp.emp_no,
            "name": emp.name,
            "department": emp.department,
        }

    if role == "admin":
        adm = db.query(AdminUser).filter(AdminUser.username == sub).first()
        if not is_admin_record_effective(db, adm):
            return {"active": False, "reason": "admin_inactive"}
        admin_role = normalize_admin_role(adm.role)
        # 严格隔离 auditor：仅授予 hub:audit 只读作用域，不授予 hub:admin
        if admin_role == "auditor":
            return {
                "active": True,
                "role": "auditor",
                "admin_role": "auditor",
                "hub_admin": False,
                "scopes": ["hub:audit"],
                "sub": adm.username,
                "name": adm.display_name or adm.username,
            }
        return {
            "active": True,
            "role": "admin",
            "admin_role": admin_role,
            "hub_admin": True,
            "scopes": ["hub:admin"],
            "sub": adm.username,
            "name": adm.display_name or adm.username,
        }

    return {"active": False, "reason": "unsupported_role"}
