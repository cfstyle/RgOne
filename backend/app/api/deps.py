from __future__ import annotations
from typing import Callable, Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from sqlalchemy.orm import Session
from backend.app.core.database import get_db
from backend.app.core.security import decode_access_token
from backend.app.models.employee import Employee
from backend.app.models.admin_user import AdminUser, normalize_admin_role
from backend.app.services.audit_service import AuditService, resolve_client_ip
from backend.app.services.oidc_service import oidc_service

security_scheme = HTTPBearer(auto_error=False)


def get_client_ip(request: Request) -> str:
    """提取可信客户端 IP 地址（仅信任 TRUSTED_PROXY_IPS 来源的反代转发头）"""
    return resolve_client_ip(request)


def is_admin_record_effective(db: Session, admin: Optional[AdminUser]) -> bool:
    """
    统一核验管理员记录实时有效性：
    1. AdminUser.is_active 必须为 True；
    2. 若绑定了 emp_no（非本地应急账号），对应 Employee 必须存在且 is_active == True。
    """
    if not admin or not admin.is_active:
        return False
    if admin.emp_no:
        emp = db.query(Employee).filter(
            Employee.emp_no == admin.emp_no,
            Employee.is_active.is_(True),
        ).first()
        if not emp:
            return False
    return True


async def get_current_employee(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db)
) -> Employee:
    """获取当前已通过认证的员工主体"""
    if not auth:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少身份凭证，请先完成工号验证",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(auth.credentials)
    if not payload or payload.get("role") != "employee":
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="凭证无效或已过期，请重新核验工号",
            headers={"WWW-Authenticate": "Bearer"},
        )

    emp_no = payload.get("sub")
    if not emp_no:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效凭证载荷",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if oidc_service.is_token_revoked(str(emp_no), payload.get("iat")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="登录会话已注销，请重新登录",
            headers={"WWW-Authenticate": "Bearer"},
        )

    employee = db.query(Employee).filter(
        Employee.emp_no == emp_no,
        Employee.is_active.is_(True)
    ).first()

    if not employee:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="员工账号不存在或已被停用",
            headers={"WWW-Authenticate": "Bearer"},
        )

    return employee


async def get_optional_employee(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db),
) -> Optional[Employee]:
    """可选员工鉴权：未登录或 Token 无效时优雅返回 None，不抛 401"""
    if not auth or not auth.credentials:
        return None
    try:
        payload = decode_access_token(auth.credentials)
    except Exception:
        return None
    if not payload or payload.get("role") != "employee":
        return None
    emp_no = payload.get("sub")
    if not emp_no:
        return None
    if oidc_service.is_token_revoked(str(emp_no), payload.get("iat")):
        return None
    return (
        db.query(Employee)
        .filter(Employee.emp_no == emp_no, Employee.is_active.is_(True))
        .first()
    )


async def get_current_admin(
    auth: Optional[HTTPAuthorizationCredentials] = Depends(security_scheme),
    db: Session = Depends(get_db)
) -> AdminUser:
    """获取当前已通过认证的后台管理员主体（兼容全部 3 个角色，实时查库校验员工在职状态）"""
    if not auth:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="缺少管理员身份凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )

    payload = decode_access_token(auth.credentials)
    if not payload:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="管理员凭证无效或已过期，请重新登录",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if payload.get("role") != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="权限不足，仅管理员可访问此资源",
            headers={"WWW-Authenticate": "Bearer"},
        )

    username = payload.get("sub")
    if not username:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="无效管理员凭证",
            headers={"WWW-Authenticate": "Bearer"},
        )

    admin = db.query(AdminUser).filter(
        AdminUser.username == username,
    ).first()

    if not is_admin_record_effective(db, admin):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="管理员账号不存在、已停用或绑定员工已离职",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # 实时归一化角色（确保权限修改即时生效，不依赖 JWT 内旧快照）
    admin.role = normalize_admin_role(admin.role)
    return admin


def require_admin_roles(*allowed_roles: str) -> Callable:
    """构造管理端 RBAC 守卫依赖；拒绝时独立短会话记录安全审计日志"""
    allowed = {normalize_admin_role(r) for r in allowed_roles}

    async def _checker(
        request: Request,
        admin: AdminUser = Depends(get_current_admin),
        db: Session = Depends(get_db),
    ) -> AdminUser:
        current_role = normalize_admin_role(admin.role)
        if current_role not in allowed:
            AuditService.record_admin_action(
                db,
                admin,
                action="rbac.access_denied",
                category="security",
                result="denied",
                target_type="endpoint",
                target_id=f"{request.method} {request.url.path}",
                detail={"required_roles": sorted(allowed), "current_role": current_role},
                request=request,
                error_reason="当前管理员角色无权执行该操作",
                detached=True,
            )
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"权限不足：当前角色 ({current_role}) 无法执行此操作",
            )
        return admin

    return _checker


require_super_admin = require_admin_roles("super_admin")
require_operator_or_super = require_admin_roles("super_admin", "operator")
require_auditor_or_super = require_admin_roles("super_admin", "auditor")
