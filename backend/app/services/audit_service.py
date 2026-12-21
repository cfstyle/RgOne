from __future__ import annotations
import hashlib
import ipaddress
import json
import logging
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from fastapi import Request
from sqlalchemy.orm import Session
from backend.app.core.config import settings
import backend.app.core.database as core_db
from backend.app.models.audit_log import AuditLog

logger = logging.getLogger("audit")

SENSITIVE_KEY_MARKERS = (
    "password",
    "secret",
    "access_token",
    "api_key",
    "auth_token",
    "authorization",
    "credential",
    "cookie",
    "jwt",
    "new_api_access_token",
)

_SENSITIVE_EXACT_KEYS = {"token", "code"}


def _parse_trusted_proxy_networks(raw: str) -> List[ipaddress.IPv4Network | ipaddress.IPv6Network]:
    nets: List[ipaddress.IPv4Network | ipaddress.IPv6Network] = []
    for item in (raw or "").split(","):
        s = item.strip()
        if not s:
            continue
        try:
            nets.append(ipaddress.ip_network(s, strict=False))
        except ValueError:
            logger.warning("忽略无效的 TRUSTED_PROXY_IPS 配置项: %s", s)
    return nets


def is_trusted_proxy_ip(host: str) -> bool:
    if not host:
        return False
    cleaned = host.strip()
    if cleaned.lower() == "testclient":
        return False
    try:
        ip_obj = ipaddress.ip_address(cleaned)
    except ValueError:
        return False
    for net in _parse_trusted_proxy_networks(settings.TRUSTED_PROXY_IPS):
        if ip_obj in net:
            return True
    return False


def resolve_client_ip(request: Optional[Request]) -> str:
    """
    可信客户端 IP 提取：
    - 仅当直连来源命中 TRUSTED_PROXY_IPS 时才采信反向代理转发头；
    - 单层 Nginx 场景优先采信覆写后的 X-Real-IP；
    - 否则从 X-Forwarded-For 右向左找第一个非可信跳 IP；
    - 非可信直连来源直接返回 request.client.host，防止伪造 X-Forwarded-For。
    """
    if request is None:
        return ""
    peer_host = (request.client.host if request.client and request.client.host else "").strip()
    if not peer_host:
        return "127.0.0.1"
    if not is_trusted_proxy_ip(peer_host):
        return peer_host

    real_ip = (request.headers.get("X-Real-IP") or "").strip()
    if real_ip:
        try:
            ipaddress.ip_address(real_ip)
            return real_ip
        except ValueError:
            pass

    forwarded = (request.headers.get("X-Forwarded-For") or "").strip()
    if forwarded:
        parts = [p.strip() for p in forwarded.split(",") if p.strip()]
        for part in reversed(parts):
            try:
                ipaddress.ip_address(part)
            except ValueError:
                continue
            if not is_trusted_proxy_ip(part):
                return part
        # 全部都在可信网段内时取最左合法 IP
        for part in parts:
            try:
                ipaddress.ip_address(part)
                return part
            except ValueError:
                continue

    return peer_host


def extract_request_meta(request: Optional[Request]) -> Tuple[str, str, str]:
    if request is None:
        return "", "", ""
    ip = resolve_client_ip(request)
    ua = (request.headers.get("User-Agent") or "").strip()[:512]
    req_id = (
        request.headers.get("X-Request-ID")
        or request.headers.get("X-Correlation-ID")
        or ""
    ).strip()[:64]
    return ip, ua, req_id


def secret_fingerprint(value: Optional[str]) -> str:
    """生成密钥的 SHA-256 前 8 位指纹，用于审计 diff 而绝不记录明文"""
    if not value:
        return ""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()[:8]


def mask_secret_display(value: Optional[str]) -> str:
    """敏感令牌掩码展示，绝不泄露明文"""
    if not value:
        return ""
    s = value.strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "****"
    prefix = "sk-" if s.startswith("sk-") else ""
    return f"{prefix}****{s[-4:]}"


def _is_sensitive_key(key: str) -> bool:
    lk = key.strip().lower()
    if lk in _SENSITIVE_EXACT_KEYS:
        return True
    return any(marker in lk for marker in SENSITIVE_KEY_MARKERS)


def sanitize_audit_detail(value: Any) -> Any:
    """递归脱敏审计结构化数据，禁止任何明文密钥/密码/Token 落库"""
    if isinstance(value, dict):
        cleaned: Dict[str, Any] = {}
        for k, v in value.items():
            key_str = str(k)
            if _is_sensitive_key(key_str) and not isinstance(v, (dict, list, bool)):
                if v is None or v == "":
                    cleaned[key_str] = {"configured": False, "sha256_prefix": ""}
                else:
                    cleaned[key_str] = {
                        "configured": True,
                        "sha256_prefix": secret_fingerprint(str(v)),
                    }
            else:
                cleaned[key_str] = sanitize_audit_detail(v)
        return cleaned
    if isinstance(value, list):
        return [sanitize_audit_detail(item) for item in value]
    if isinstance(value, (str, int, float, bool)) or value is None:
        return value
    return str(value)


def csv_safe_cell(value: Any) -> str:
    """防护 Excel / WPS CSV 公式注入（=, +, -, @, TAB, CR 开头加前置单引号）"""
    if value is None:
        return ""
    text = str(value)
    if text and text[0] in ("=", "+", "-", "@", "\t", "\r"):
        return f"'{text}"
    return text


class AuditService:
    """轻量只追加安全审计服务（业务成功同事务原子写入，失败/拒绝独立短会话兜底）"""

    @staticmethod
    def _build_entry(
        *,
        actor_type: str,
        actor_id: str,
        actor_name: str = "",
        actor_role: str = "",
        action: str,
        category: str,
        result: str = "success",
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        target_name: Optional[str] = None,
        detail: Optional[Dict[str, Any]] = None,
        request: Optional[Request] = None,
        ip: Optional[str] = None,
        user_agent: Optional[str] = None,
        request_id: Optional[str] = None,
        error_reason: Optional[str] = None,
    ) -> AuditLog:
        req_ip, req_ua, req_id = extract_request_meta(request)
        final_ip = (ip if ip is not None else req_ip)[:64]
        final_ua = (user_agent if user_agent is not None else req_ua)[:512]
        final_req_id = (request_id if request_id is not None else req_id)[:64]

        sanitized = sanitize_audit_detail(detail or {})
        detail_json = json.dumps(sanitized, ensure_ascii=False, default=str)

        return AuditLog(
            occurred_at=datetime.utcnow(),
            actor_type=(actor_type or "system")[:32],
            actor_id=(actor_id or "unknown")[:64],
            actor_name=(actor_name or "")[:64],
            actor_role=(actor_role or "")[:32],
            action=(action or "unknown")[:64],
            category=(category or "security")[:32],
            result=(result or "success")[:16],
            target_type=(target_type[:64] if target_type else None),
            target_id=(str(target_id)[:128] if target_id is not None else None),
            target_name=(str(target_name)[:256] if target_name is not None else None),
            detail_json=detail_json,
            ip=final_ip,
            user_agent=final_ua,
            request_id=final_req_id,
            error_reason=(str(error_reason)[:500] if error_reason else None),
        )

    @classmethod
    def record(
        cls,
        db: Session,
        **kwargs: Any,
    ) -> AuditLog:
        """同事务写入（调用方负责 commit，确保与业务修改原子一致）"""
        entry = cls._build_entry(**kwargs)
        db.add(entry)
        return entry

    @classmethod
    def record_detached(
        cls,
        **kwargs: Any,
    ) -> None:
        """
        独立短会话立即落库（用于登录失败、锁定、403 越权、外部回调等场景）。
        若写库失败仅降级记录 ERROR 文件日志，绝不阻断主请求或抛出 500。
        """
        entry = cls._build_entry(**kwargs)
        session: Optional[Session] = None
        try:
            session = core_db.SessionLocal()
            session.add(entry)
            session.commit()
        except Exception as exc:
            if session is not None:
                try:
                    session.rollback()
                except Exception:
                    pass
            logger.error(
                "审计日志独立落库失败 action=%s actor_id=%s result=%s error=%s",
                kwargs.get("action"),
                kwargs.get("actor_id"),
                kwargs.get("result"),
                exc,
            )
        finally:
            if session is not None:
                try:
                    session.close()
                except Exception:
                    pass

    @classmethod
    def record_admin_action(
        cls,
        db: Session,
        admin: Any,
        *,
        action: str,
        category: str,
        result: str = "success",
        target_type: Optional[str] = None,
        target_id: Optional[str] = None,
        target_name: Optional[str] = None,
        detail: Optional[Dict[str, Any]] = None,
        request: Optional[Request] = None,
        error_reason: Optional[str] = None,
        detached: bool = False,
    ) -> None:
        actor_id = getattr(admin, "emp_no", None) or getattr(admin, "username", "admin")
        actor_name = getattr(admin, "display_name", None) or getattr(admin, "username", actor_id)
        actor_role = getattr(admin, "role", "super_admin")
        common = dict(
            actor_type="admin",
            actor_id=actor_id,
            actor_name=actor_name,
            actor_role=actor_role,
            action=action,
            category=category,
            result=result,
            target_type=target_type,
            target_id=target_id,
            target_name=target_name,
            detail=detail,
            request=request,
            error_reason=error_reason,
        )
        if detached:
            cls.record_detached(**common)
        else:
            cls.record(db, **common)
