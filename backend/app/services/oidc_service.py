"""轻量标准 OIDC Provider 核心服务（零新增依赖：复用 cryptography + PyJWT）。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, Optional, Tuple

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

from backend.app.core.config import settings
from backend.app.core.security import create_access_token, decode_access_token

logger = logging.getLogger("oidc_service")


def _b64url_uint(value: int) -> str:
    raw = value.to_bytes((value.bit_length() + 7) // 8, byteorder="big")
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_bytes(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


class OidcService:
    """管理 RS256 签名密钥持久化、JWKS 导出、一次性授权码存储、sid 级吊销表与 Token 签发。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cached_key_path: Optional[Path] = None
        self._private_pem: Optional[bytes] = None
        self._public_jwk: Optional[Dict[str, Any]] = None
        self._kid: Optional[str] = None
        self._codes: Dict[str, Dict[str, Any]] = {}
        self._revoked_sids_path: Optional[Path] = None
        self._revoked_sids_mtime_ns: Optional[int] = None
        self._revoked_sids: Dict[str, int] = {}

    @staticmethod
    def _resolve_key_path() -> Path:
        base = settings.deployment_data_dir or Path("./data")
        return base / "oidc_rsa_private.pem"

    @staticmethod
    def _resolve_revoked_sids_path() -> Path:
        base = settings.deployment_data_dir or Path("./data")
        return base / "oidc_revoked_sids.json"

    def _load_revoked_sids_locked(self) -> Path:
        path = self._resolve_revoked_sids_path()
        cur_mtime_ns: Optional[int] = None
        if path.is_file():
            try:
                cur_mtime_ns = path.stat().st_mtime_ns
            except OSError:
                cur_mtime_ns = None
        # 路径变更或文件 mtime 变化时自动重加载（兼容多 worker 与单测切换 tmp_path）
        if self._revoked_sids_path == path and self._revoked_sids_mtime_ns == cur_mtime_ns:
            return path
        loaded: Dict[str, int] = {}
        if path.is_file():
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for k, v in raw.items():
                        key = str(k).strip()
                        if not key:
                            continue
                        try:
                            loaded[key] = int(v)
                        except (TypeError, ValueError):
                            continue
            except Exception as exc:
                logger.warning("读取 OIDC sid 吊销表失败 (%s): %s", path, exc)
        self._revoked_sids_path = path
        self._revoked_sids_mtime_ns = cur_mtime_ns
        self._revoked_sids = loaded
        return path

    def _persist_revoked_sids_locked(self, path: Path) -> None:
        ttl_days = max(7, int(settings.JWT_EXPIRE_DAYS or 7))
        cutoff = int(time.time()) - ttl_days * 86400
        self._revoked_sids = {k: v for k, v in self._revoked_sids.items() if v >= cutoff}
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = json.dumps(self._revoked_sids, ensure_ascii=False, sort_keys=True)
        tmp_path = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            tmp_path.write_text(payload, encoding="utf-8")
            os.replace(tmp_path, path)
        except OSError:
            tmp_path.unlink(missing_ok=True)
            path.write_text(payload, encoding="utf-8")
        try:
            self._revoked_sids_mtime_ns = path.stat().st_mtime_ns
        except OSError:
            self._revoked_sids_mtime_ns = None

    def revoke_session(self, sid: str) -> int:
        key = (sid or "").strip()
        if not key:
            return 0
        now_ts = int(time.time())
        with self._lock:
            path = self._load_revoked_sids_locked()
            prev = self._revoked_sids.get(key, 0)
            revoked_at = max(now_ts, prev)
            self._revoked_sids[key] = revoked_at
            stale_codes = [c for c, rec in self._codes.items() if rec.get("sid") == key]
            for c in stale_codes:
                self._codes.pop(c, None)
            try:
                self._persist_revoked_sids_locked(path)
            except OSError as exc:
                logger.warning("持久化 OIDC sid 吊销表失败 (%s): %s", path, exc)
        return revoked_at

    def is_session_revoked(self, sid: Optional[str]) -> bool:
        key = (sid or "").strip()
        # 兼容升级前不含 sid 的存量员工 Token，避免升级瞬间全员误杀
        if not key:
            return False
        with self._lock:
            self._load_revoked_sids_locked()
            return key in self._revoked_sids

    def extract_sid_from_id_token_hint(self, id_token_hint: str) -> Optional[str]:
        raw = (id_token_hint or "").strip()
        if not raw:
            return None
        try:
            private_pem, _jwk, _kid = self._ensure_keypair()
            public_key = serialization.load_pem_private_key(private_pem, password=None).public_key()
            claims = jwt.decode(
                raw,
                public_key,
                algorithms=["RS256"],
                options={"verify_exp": False, "verify_aud": False, "verify_iat": False},
            )
            sid = str(claims.get("sid") or "").strip()
            return sid or None
        except Exception:
            return None

    def _ensure_keypair(self) -> Tuple[bytes, Dict[str, Any], str]:
        key_path = self._resolve_key_path()
        with self._lock:
            if (
                self._cached_key_path == key_path
                and self._private_pem is not None
                and self._public_jwk is not None
                and self._kid is not None
            ):
                return self._private_pem, self._public_jwk, self._kid

            if key_path.is_file():
                pem_bytes = key_path.read_bytes()
                private_key = serialization.load_pem_private_key(pem_bytes, password=None)
            else:
                private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
                pem_bytes = private_key.private_bytes(
                    encoding=serialization.Encoding.PEM,
                    format=serialization.PrivateFormat.PKCS8,
                    encryption_algorithm=serialization.NoEncryption(),
                )
                key_path.parent.mkdir(parents=True, exist_ok=True)
                key_path.write_bytes(pem_bytes)
                try:
                    os.chmod(key_path, 0o600)
                except OSError:
                    pass
                logger.info("已生成并持久化 OIDC RS256 密钥对: %s", key_path)

            public_key = private_key.public_key()
            spki_der = public_key.public_bytes(
                encoding=serialization.Encoding.DER,
                format=serialization.PublicFormat.SubjectPublicKeyInfo,
            )
            kid = hashlib.sha256(spki_der).hexdigest()[:16]
            pub_numbers = public_key.public_numbers()
            jwk = {
                "kty": "RSA",
                "use": "sig",
                "alg": "RS256",
                "kid": kid,
                "n": _b64url_uint(pub_numbers.n),
                "e": _b64url_uint(pub_numbers.e),
            }
            self._cached_key_path = key_path
            self._private_pem = pem_bytes
            self._public_jwk = jwk
            self._kid = kid
            return pem_bytes, jwk, kid

    def get_jwks(self) -> Dict[str, Any]:
        _pem, jwk, _kid = self._ensure_keypair()
        return {"keys": [jwk]}

    def issue_code(
        self,
        *,
        emp_no: str,
        client_id: str,
        redirect_uri: str,
        nonce: str = "",
        code_challenge: str = "",
        code_challenge_method: str = "",
        sid: str = "",
    ) -> str:
        ttl = max(10, int(settings.OIDC_CODE_EXPIRE_SECONDS or 60))
        now_m = time.monotonic()
        code = secrets.token_urlsafe(32)
        with self._lock:
            expired = [k for k, v in self._codes.items() if v["expires_at"] <= now_m]
            for k in expired:
                self._codes.pop(k, None)
            self._codes[code] = {
                "emp_no": emp_no,
                "client_id": client_id,
                "redirect_uri": redirect_uri,
                "nonce": nonce,
                "code_challenge": code_challenge,
                "code_challenge_method": (code_challenge_method or "S256") if code_challenge else "",
                "sid": (sid or "").strip(),
                "expires_at": now_m + ttl,
            }
        return code

    def consume_code(self, code: str) -> Optional[Dict[str, Any]]:
        if not code:
            return None
        now_m = time.monotonic()
        with self._lock:
            record = self._codes.pop(code, None)
        if not record or record["expires_at"] <= now_m:
            return None
        return record

    @staticmethod
    def verify_pkce(code_verifier: str, code_challenge: str, method: str) -> bool:
        if not code_challenge:
            return True
        if not code_verifier:
            return False
        norm_method = (method or "S256").strip()
        if norm_method == "S256":
            computed = _b64url_bytes(hashlib.sha256(code_verifier.encode("ascii")).digest())
            return hmac.compare_digest(computed, code_challenge)
        if norm_method == "plain":
            return hmac.compare_digest(code_verifier, code_challenge)
        return False

    def sign_id_token(
        self,
        *,
        emp_no: str,
        name: str,
        client_id: str,
        issuer: str,
        nonce: str = "",
        roles: Optional[list[str]] = None,
        expires_seconds: Optional[int] = None,
        sid: str = "",
    ) -> str:
        private_pem, _jwk, kid = self._ensure_keypair()
        now = datetime.now(timezone.utc)
        now_ts = int(now.timestamp())
        ttl_seconds = (
            int(expires_seconds)
            if expires_seconds is not None
            else max(1, int(settings.OIDC_ACCESS_TOKEN_EXPIRE_HOURS or 12)) * 3600
        )
        claims: Dict[str, Any] = {
            "iss": issuer,
            "sub": emp_no,
            "aud": client_id,
            "iat": now_ts,
            "exp": now_ts + ttl_seconds,
            "preferred_username": emp_no,
            "name": name or emp_no,
            "email": f"{emp_no}@rgrcb.local",
            "email_verified": True,
            "roles": list(roles) if roles else ["USER"],
        }
        if nonce:
            claims["nonce"] = nonce
        clean_sid = (sid or "").strip()
        if clean_sid:
            claims["sid"] = clean_sid
        return jwt.encode(claims, private_pem, algorithm="RS256", headers={"kid": kid})

    def sign_access_token(
        self,
        *,
        emp_no: str,
        name: str,
        roles: Optional[list[str]] = None,
        client_id: Optional[str] = None,
        sid: str = "",
    ) -> Tuple[str, int]:
        hours = max(1, int(settings.OIDC_ACCESS_TOKEN_EXPIRE_HOURS or 12))
        expires_in = hours * 3600
        resolved_client_id = (client_id or settings.OIDC_CLIENT_ID or "librechat").strip()
        claims: Dict[str, Any] = {
            "sub": emp_no,
            "typ": "oidc_access",
            "role": "employee",
            "roles": list(roles) if roles else ["USER"],
            "name": name or emp_no,
            "client_id": resolved_client_id,
        }
        clean_sid = (sid or "").strip()
        if clean_sid:
            claims["sid"] = clean_sid
        token = create_access_token(claims, expires_delta=timedelta(hours=hours))
        return token, expires_in

    def verify_access_token(self, access_token: str, *, client_id: str) -> Optional[Dict[str, Any]]:
        if not access_token:
            return None
        payload = decode_access_token(access_token)
        if not payload:
            return None
        if payload.get("typ") != "oidc_access":
            return None
        if payload.get("role") != "employee":
            return None
        expected_client = (client_id or "").strip()
        if not expected_client or payload.get("client_id") != expected_client:
            return None
        sub = str(payload.get("sub") or "").strip()
        if not sub:
            return None
        if self.is_session_revoked(payload.get("sid")):
            return None
        return payload

    def verify_proxy_token(self, token: str, *, client_id: str) -> Tuple[Optional[Dict[str, Any]], str]:
        """校验内部代理传入的 OIDC Token，返回 (payload, reason_code)。

        支持：
        - 本服务签发的 HS256 oidc_access（严格校验 typ/role/client_id/exp/sid 吊销表）
        - 本服务签发的 RS256 id_token（严格验签/aud/exp/sid 吊销表，防部分分支误传 id_token）
        """
        raw = (token or "").strip()
        if not raw:
            return None, "missing_bearer"
        if raw == "dummy-proxy-auth":
            return None, "fallback_dummy_key"

        expected_client = (client_id or "").strip()
        # 1. 优先按 HS256 oidc_access 验签
        try:
            payload = jwt.decode(
                raw,
                settings.JWT_SECRET,
                algorithms=[settings.JWT_ALGORITHM],
                options={"verify_iat": False},
            )
            typ = payload.get("typ")
            if typ != "oidc_access":
                return None, f"wrong_typ_{typ or 'unknown'}"
            sub = str(payload.get("sub") or "").strip()
            if (
                payload.get("role") != "employee"
                or not expected_client
                or payload.get("client_id") != expected_client
                or not sub
            ):
                return None, "invalid_access_claims"
            if self.is_session_revoked(payload.get("sid")):
                return None, "revoked_session"
            return payload, "ok_access_token"
        except jwt.ExpiredSignatureError:
            return None, "expired_access_token"
        except jwt.InvalidTokenError:
            pass

        # 2. 兼容本服务签发的合法未注销 RS256 id_token
        try:
            private_pem, _jwk, _kid = self._ensure_keypair()
            public_key = serialization.load_pem_private_key(private_pem, password=None).public_key()
            payload = jwt.decode(
                raw,
                public_key,
                algorithms=["RS256"],
                audience=expected_client,
                options={"verify_iat": False},
            )
            sub = str(payload.get("sub") or "").strip()
            if not sub:
                return None, "invalid_signature"
            if self.is_session_revoked(payload.get("sid")):
                return None, "revoked_session"
            return payload, "ok_id_token"
        except jwt.ExpiredSignatureError:
            return None, "expired_id_token"
        except Exception:
            return None, "invalid_signature"

    def sign_refresh_token(self, *, emp_no: str, client_id: str, days: int = 7, sid: str = "") -> str:
        claims: Dict[str, Any] = {
            "sub": emp_no,
            "typ": "oidc_refresh",
            "client_id": client_id,
        }
        clean_sid = (sid or "").strip()
        if clean_sid:
            claims["sid"] = clean_sid
        return create_access_token(claims, expires_delta=timedelta(days=days))

    def verify_refresh_token_claims(self, refresh_token: str, *, client_id: str) -> Optional[Dict[str, Any]]:
        if not refresh_token:
            return None
        payload = decode_access_token(refresh_token)
        if not payload:
            return None
        if payload.get("typ") != "oidc_refresh" or payload.get("client_id") != client_id:
            return None
        sub = str(payload.get("sub") or "").strip()
        if not sub:
            return None
        if self.is_session_revoked(payload.get("sid")):
            return None
        return payload

    def verify_refresh_token(self, refresh_token: str, *, client_id: str) -> Optional[str]:
        payload = self.verify_refresh_token_claims(refresh_token, client_id=client_id)
        if not payload:
            return None
        return str(payload.get("sub") or "").strip() or None

    def reset_for_tests(self) -> None:
        with self._lock:
            self._cached_key_path = None
            self._private_pem = None
            self._public_jwk = None
            self._kid = None
            self._codes.clear()
            self._revoked_sids_path = None
            self._revoked_sids_mtime_ns = None
            self._revoked_sids.clear()


oidc_service = OidcService()
