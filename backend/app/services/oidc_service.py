"""轻量标准 OIDC Provider 核心服务（零新增依赖：复用 cryptography + PyJWT）。"""

from __future__ import annotations

import base64
import hashlib
import hmac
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
    """管理 RS256 签名密钥持久化、JWKS 导出、一次性授权码存储与 Token 签发。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._cached_key_path: Optional[Path] = None
        self._private_pem: Optional[bytes] = None
        self._public_jwk: Optional[Dict[str, Any]] = None
        self._kid: Optional[str] = None
        self._codes: Dict[str, Dict[str, Any]] = {}

    @staticmethod
    def _resolve_key_path() -> Path:
        base = settings.deployment_data_dir or Path("./data")
        return base / "oidc_rsa_private.pem"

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
    ) -> str:
        private_pem, _jwk, kid = self._ensure_keypair()
        now = datetime.now(timezone.utc)
        ttl_seconds = (
            int(expires_seconds)
            if expires_seconds is not None
            else max(1, int(settings.OIDC_ACCESS_TOKEN_EXPIRE_HOURS or 12)) * 3600
        )
        claims: Dict[str, Any] = {
            "iss": issuer,
            "sub": emp_no,
            "aud": client_id,
            "iat": int(now.timestamp()),
            "exp": int((now + timedelta(seconds=ttl_seconds)).timestamp()),
            "preferred_username": emp_no,
            "name": name or emp_no,
            "email": f"{emp_no}@rgrcb.local",
            "email_verified": True,
            "roles": list(roles) if roles else ["USER"],
        }
        if nonce:
            claims["nonce"] = nonce
        return jwt.encode(claims, private_pem, algorithm="RS256", headers={"kid": kid})

    @staticmethod
    def sign_access_token(
        *,
        emp_no: str,
        name: str,
        roles: Optional[list[str]] = None,
        client_id: Optional[str] = None,
    ) -> Tuple[str, int]:
        hours = max(1, int(settings.OIDC_ACCESS_TOKEN_EXPIRE_HOURS or 12))
        expires_in = hours * 3600
        resolved_client_id = (client_id or settings.OIDC_CLIENT_ID or "librechat").strip()
        token = create_access_token(
            {
                "sub": emp_no,
                "typ": "oidc_access",
                "role": "employee",
                "roles": list(roles) if roles else ["USER"],
                "name": name or emp_no,
                "client_id": resolved_client_id,
            },
            expires_delta=timedelta(hours=hours),
        )
        return token, expires_in

    @staticmethod
    def verify_access_token(access_token: str, *, client_id: str) -> Optional[Dict[str, Any]]:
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
        return payload

    @staticmethod
    def sign_refresh_token(*, emp_no: str, client_id: str, days: int = 7) -> str:
        return create_access_token(
            {
                "sub": emp_no,
                "typ": "oidc_refresh",
                "client_id": client_id,
            },
            expires_delta=timedelta(days=days),
        )

    @staticmethod
    def verify_refresh_token(refresh_token: str, *, client_id: str) -> Optional[str]:
        if not refresh_token:
            return None
        payload = decode_access_token(refresh_token)
        if not payload:
            return None
        if payload.get("typ") != "oidc_refresh" or payload.get("client_id") != client_id:
            return None
        sub = str(payload.get("sub") or "").strip()
        return sub or None

    def reset_for_tests(self) -> None:
        with self._lock:
            self._cached_key_path = None
            self._private_pem = None
            self._public_jwk = None
            self._kid = None
            self._codes.clear()


oidc_service = OidcService()
