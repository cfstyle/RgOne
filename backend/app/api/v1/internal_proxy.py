"""内部 auth_request 鉴权换 Key 接口（仅限 rgone-nginx-1 内网子请求调用）。"""

from __future__ import annotations

import asyncio
import hmac
import logging
from typing import Optional

from fastapi import APIRouter, Depends, Header, HTTPException, Response, status
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.security import decrypt_secret
from backend.app.models.employee import Employee
from backend.app.models.token import UserToken
from backend.app.services.auth_service import AuthService
from backend.app.services.oidc_service import oidc_service
from backend.app.services.realtime_activity_service import record_onechat_activity

logger = logging.getLogger("internal_proxy")

router = APIRouter(prefix="/internal", tags=["内部服务代理"])

_CLAIM_WAIT_INTERVAL_SECONDS = 0.05
_CLAIM_WAIT_MAX_ATTEMPTS = 100  # 最长等待 5 秒以吸收并发首次签发租约冲突


def _verify_proxy_secret(x_internal_proxy_secret: Optional[str]) -> None:
    expected = (settings.INTERNAL_PROXY_SECRET or "").strip()
    provided = (x_internal_proxy_secret or "").strip()
    if not expected or not provided or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="forbidden")


def _extract_bearer(authorization: Optional[str]) -> str:
    raw = (authorization or "").strip()
    if not raw.lower().startswith("bearer "):
        return ""
    return raw[7:].strip()


def _decrypt_active_key(user_token: UserToken, emp_no: str) -> str:
    if user_token.status in ("disabled", "revoked"):
        logger.info("resolve-sk emp_no=%s result=denied_disabled", emp_no)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="token_disabled")
    if user_token.status != "active" or not user_token.api_key_encrypted:
        logger.info("resolve-sk emp_no=%s result=denied_status_%s", emp_no, user_token.status)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="token_disabled")
    try:
        raw_key = decrypt_secret(user_token.api_key_encrypted).strip()
    except Exception:
        logger.warning("resolve-sk emp_no=%s result=decrypt_failed", emp_no)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="token_decrypt_failed") from None
    if not raw_key or "*" in raw_key:
        logger.warning("resolve-sk emp_no=%s result=invalid_key_material", emp_no)
        raise HTTPException(status_code=status.HTTP_502_BAD_GATEWAY, detail="token_invalid")
    return raw_key


def _build_key_response(raw_key: str) -> Response:
    return Response(
        status_code=status.HTTP_204_NO_CONTENT,
        headers={
            "X-Upstream-Authorization": f"Bearer {raw_key}",
            "Cache-Control": "no-store",
        },
    )


async def _claim_with_lease_wait(db: Session, emp_no: str) -> tuple[UserToken, str]:
    for attempt in range(_CLAIM_WAIT_MAX_ATTEMPTS):
        db.expire_all()
        employee = db.query(Employee).filter(Employee.emp_no == emp_no).first()
        if not employee or not employee.is_active:
            logger.info("resolve-sk emp_no=%s result=denied_inactive", emp_no)
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="employee_inactive")
        existing = db.query(UserToken).filter(UserToken.emp_no == emp_no).first()
        if existing is not None:
            return existing, "cached_key"
        try:
            claimed = await AuthService.claim_employee_token(db, employee)
            return claimed, "auto_provisioned"
        except HTTPException as exc:
            if exc.status_code == status.HTTP_409_CONFLICT and attempt < _CLAIM_WAIT_MAX_ATTEMPTS - 1:
                await asyncio.sleep(_CLAIM_WAIT_INTERVAL_SECONDS)
                continue
            if exc.status_code == status.HTTP_403_FORBIDDEN:
                raise
            logger.warning("resolve-sk emp_no=%s result=provision_failed status=%s", emp_no, exc.status_code)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="upstream_provisioning_failed",
            ) from None
        except Exception:
            logger.warning("resolve-sk emp_no=%s result=provision_error", emp_no)
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="upstream_provisioning_failed",
            ) from None
    logger.warning("resolve-sk emp_no=%s result=provision_timeout", emp_no)
    raise HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="upstream_provisioning_failed",
    )


@router.get("/resolve-sk", summary="内部鉴权：验签 OIDC Token 并通过响应头返回个人 NewAPI Key")
async def resolve_sk(
    authorization: Optional[str] = Header(None, alias="Authorization"),
    x_internal_proxy_secret: Optional[str] = Header(None, alias="X-Internal-Proxy-Secret"),
    x_original_uri: Optional[str] = Header(None, alias="X-Original-URI"),
    db: Session = Depends(get_db),
):
    _verify_proxy_secret(x_internal_proxy_secret)

    bearer = _extract_bearer(authorization)
    if not bearer:
        logger.warning("resolve-sk result=denied_401 reason=missing_bearer")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_token")
    if "{{" in bearer or "}}" in bearer:
        logger.warning("resolve-sk result=denied_401 reason=unexpanded_placeholder")
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_token")
    payload, token_reason = oidc_service.verify_proxy_token(bearer, client_id=settings.OIDC_CLIENT_ID)
    if not payload:
        logger.warning("resolve-sk result=denied_401 reason=%s", token_reason)
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="invalid_token")

    emp_no = str(payload.get("sub") or "").strip()
    employee = db.query(Employee).filter(Employee.emp_no == emp_no).first()
    if not employee or not employee.is_active:
        logger.info("resolve-sk emp_no=%s result=denied_inactive", emp_no)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="employee_inactive")

    user_token = db.query(UserToken).filter(UserToken.emp_no == emp_no).first()
    if user_token is not None:
        raw_key = _decrypt_active_key(user_token, emp_no)
        record_onechat_activity(
            emp_no=emp_no,
            name=employee.name or "",
            department=employee.department or "",
            original_uri=x_original_uri or "",
        )
        logger.info("resolve-sk emp_no=%s result=cached_key", emp_no)
        return _build_key_response(raw_key)

    user_token, outcome = await _claim_with_lease_wait(db, emp_no)
    raw_key = _decrypt_active_key(user_token, emp_no)
    record_onechat_activity(
        emp_no=emp_no,
        name=employee.name or "",
        department=employee.department or "",
        original_uri=x_original_uri or "",
    )
    logger.info("resolve-sk emp_no=%s result=%s", emp_no, outcome)
    return _build_key_response(raw_key)
