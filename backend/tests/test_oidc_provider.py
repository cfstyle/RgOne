"""轻量标准 OIDC Provider（Discovery / JWKS / Authorize / Token / PKCE / UserInfo）单测。"""

from __future__ import annotations

import base64
import hashlib
import json
from datetime import timedelta
from urllib.parse import parse_qs, urlparse

import jwt
import pytest
from jwt.algorithms import RSAAlgorithm

from backend.app.core.config import settings
from backend.app.core.security import create_access_token, decode_access_token
from backend.app.models.admin_user import AdminUser
from backend.app.models.employee import Employee
from backend.app.services.oidc_service import oidc_service


def _pkce_pair() -> tuple[str, str]:
    verifier = "test-pkce-verifier-0123456789abcdefghijklmnopqrstuvwxyz"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode("ascii")).digest()).rstrip(b"=").decode("ascii")
    return verifier, challenge


@pytest.fixture()
def oidc_env(tmp_path, db_session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "OIDC_ENABLED", True)
    monkeypatch.setattr(settings, "OIDC_ISSUER_URL", "http://rgone.test/api/v1/oidc")
    monkeypatch.setattr(settings, "OIDC_CLIENT_ID", "librechat")
    monkeypatch.setattr(settings, "OIDC_CLIENT_SECRET", "oidc-secret-2026")
    monkeypatch.setattr(settings, "OIDC_REDIRECT_URIS", "http://librechat.test:3080/oauth/openid/callback")
    monkeypatch.setattr(settings, "DEPLOYMENT_DATA_DIR", tmp_path)
    monkeypatch.setattr(settings, "APP_ENV", "development")
    oidc_service.reset_for_tests()

    emp_active = Employee(
        emp_no="oidc_emp_01",
        name="张三",
        department="城关支行",
        dept_code="067001001",
        job_title="支行行长",
        is_active=True,
    )
    emp_inactive = Employee(
        emp_no="oidc_emp_99",
        name="离职员工",
        department="总行",
        dept_code="067000000",
        is_active=False,
    )
    db_session.add_all([emp_active, emp_inactive])
    db_session.commit()
    try:
        yield emp_active, emp_inactive
    finally:
        db_session.query(Employee).filter(
            Employee.emp_no.in_(["oidc_emp_01", "oidc_emp_99"])
        ).delete(synchronize_session=False)
        db_session.commit()


def test_oidc_disabled_returns_404(client, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "OIDC_ENABLED", False)
    assert client.get("/api/v1/oidc/.well-known/openid-configuration").status_code == 404
    assert client.get("/api/v1/oidc/jwks").status_code == 404
    assert client.get(
        "/api/v1/oidc/authorize",
        params={"client_id": "librechat", "response_type": "code", "redirect_uri": "http://x/cb"},
        follow_redirects=False,
    ).status_code == 404
    assert client.post("/api/v1/oidc/token", data={"grant_type": "authorization_code"}).status_code == 404
    assert client.get("/api/v1/oidc/userinfo").status_code == 404


def test_oidc_full_flow_pkce_replay_and_inactive_guard(client, db_session, oidc_env):
    emp_active, emp_inactive = oidc_env
    callback_uri = "http://librechat.test:3080/oauth/openid/callback"

    # 1. Discovery & JWKS
    disc = client.get("/api/v1/oidc/.well-known/openid-configuration")
    assert disc.status_code == 200
    d_body = disc.json()
    assert d_body["issuer"] == "http://rgone.test/api/v1/oidc"
    assert d_body["id_token_signing_alg_values_supported"] == ["RS256"]
    assert "S256" in d_body["code_challenge_methods_supported"]

    jwks_resp = client.get("/api/v1/oidc/jwks")
    assert jwks_resp.status_code == 200
    jwks = jwks_resp.json()
    assert len(jwks["keys"]) == 1
    pub_jwk = jwks["keys"][0]
    assert pub_jwk["kty"] == "RSA" and pub_jwk["alg"] == "RS256"

    # 2. 非白名单 redirect_uri 直接 400 拒绝
    r_bad_uri = client.get(
        "/api/v1/oidc/authorize",
        params={"client_id": "librechat", "response_type": "code", "redirect_uri": "https://evil.example/cb"},
        follow_redirects=False,
    )
    assert r_bad_uri.status_code == 400

    # 3. 未登录访问 /authorize -> 302 跳转 /?oidc_next=...
    verifier, challenge = _pkce_pair()
    r_unauth = client.get(
        "/api/v1/oidc/authorize",
        params={
            "client_id": "librechat",
            "response_type": "code",
            "redirect_uri": callback_uri,
            "state": "st-1",
            "nonce": "nn-1",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
        follow_redirects=False,
    )
    assert r_unauth.status_code == 302
    assert r_unauth.headers["location"].startswith("/?oidc_next=%2Fapi%2Fv1%2Foidc%2Fauthorize")

    # 4. 携带有效 rgone_emp_session Cookie（含 sid）访问 /authorize -> 静默签发 code 并 302 跳回白名单
    emp_cookie_jwt = create_access_token(
        {"sub": emp_active.emp_no, "role": "employee", "name": emp_active.name, "sid": "sid_flow_01"},
        expires_delta=timedelta(hours=1),
    )
    r_auth = client.get(
        "/api/v1/oidc/authorize",
        params={
            "client_id": "librechat",
            "response_type": "code",
            "redirect_uri": callback_uri,
            "state": "st-1",
            "nonce": "nn-1",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
        cookies={"rgone_emp_session": emp_cookie_jwt},
        follow_redirects=False,
    )
    assert r_auth.status_code == 302
    parsed_cb = urlparse(r_auth.headers["location"])
    assert f"{parsed_cb.scheme}://{parsed_cb.netloc}{parsed_cb.path}" == callback_uri
    qs = parse_qs(parsed_cb.query)
    assert qs["state"] == ["st-1"]
    code = qs["code"][0]

    # 5. 错误 PKCE code_verifier 拒绝（且 code 一次性已消费）
    r_bad_pkce = client.post(
        "/api/v1/oidc/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": callback_uri,
            "client_id": "librechat",
            "client_secret": "oidc-secret-2026",
            "code_verifier": "wrong-verifier",
        },
    )
    assert r_bad_pkce.status_code == 400

    # 6. 重新签发 code 并正常换取 id_token + access_token
    r_auth2 = client.get(
        "/api/v1/oidc/authorize",
        params={
            "client_id": "librechat",
            "response_type": "code",
            "redirect_uri": callback_uri,
            "nonce": "nn-2",
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        },
        cookies={"rgone_emp_session": emp_cookie_jwt},
        follow_redirects=False,
    )
    code2 = parse_qs(urlparse(r_auth2.headers["location"]).query)["code"][0]

    r_tok = client.post(
        "/api/v1/oidc/token",
        data={
            "grant_type": "authorization_code",
            "code": code2,
            "redirect_uri": callback_uri,
            "client_id": "librechat",
            "client_secret": "oidc-secret-2026",
            "code_verifier": verifier,
        },
    )
    assert r_tok.status_code == 200, r_tok.text
    tok_body = r_tok.json()
    assert tok_body["token_type"] == "Bearer"

    # JWKS 直接用于 PyJWT RS256 验签 id_token
    public_key = RSAAlgorithm.from_jwk(json.dumps(pub_jwk))
    id_claims = jwt.decode(
        tok_body["id_token"],
        public_key,
        algorithms=["RS256"],
        audience="librechat",
        issuer="http://rgone.test/api/v1/oidc",
    )
    assert id_claims["sub"] == emp_active.emp_no
    assert id_claims["preferred_username"] == emp_active.emp_no
    assert id_claims["nonce"] == "nn-2"

    # access_token 原生兼容 ACH verify_token 约定
    acc_claims = decode_access_token(tok_body["access_token"])
    assert acc_claims is not None
    assert acc_claims["iss"] == "rgone"
    assert acc_claims["role"] == "employee"
    assert acc_claims["client_id"] == "librechat"
    assert acc_claims["sub"] == emp_active.emp_no

    # 7. 同一 code 二次使用被拒绝（防重放）
    r_replay = client.post(
        "/api/v1/oidc/token",
        data={
            "grant_type": "authorization_code",
            "code": code2,
            "redirect_uri": callback_uri,
            "client_id": "librechat",
            "client_secret": "oidc-secret-2026",
            "code_verifier": verifier,
        },
    )
    assert r_replay.status_code == 400

    # 8. /userinfo 返回员工画像
    r_ui = client.get(
        "/api/v1/oidc/userinfo",
        headers={"Authorization": f"Bearer {tok_body['access_token']}"},
    )
    assert r_ui.status_code == 200
    ui = r_ui.json()
    assert ui["sub"] == emp_active.emp_no
    assert ui["name"] == "张三"
    assert ui["dept_code"] == "067001001"
    assert ui["department"] == "城关支行"

    # 9. 停用员工在 /authorize 与 /token /userinfo 均被拒绝
    inactive_jwt = create_access_token(
        {"sub": emp_inactive.emp_no, "role": "employee", "name": emp_inactive.name},
        expires_delta=timedelta(hours=1),
    )
    r_inact = client.get(
        "/api/v1/oidc/authorize",
        params={"client_id": "librechat", "response_type": "code", "redirect_uri": callback_uri},
        cookies={"rgone_emp_session": inactive_jwt},
        follow_redirects=False,
    )
    assert r_inact.status_code == 302
    assert r_inact.headers["location"].startswith("/?oidc_next=")

    code_inact = oidc_service.issue_code(
        emp_no=emp_inactive.emp_no, client_id="librechat", redirect_uri=callback_uri
    )
    r_tok_inact = client.post(
        "/api/v1/oidc/token",
        data={
            "grant_type": "authorization_code",
            "code": code_inact,
            "redirect_uri": callback_uri,
            "client_id": "librechat",
            "client_secret": "oidc-secret-2026",
        },
    )
    assert r_tok_inact.status_code == 401


def test_oidc_roles_claim_for_user_admin_and_bootstrap(client, db_session, oidc_env, monkeypatch: pytest.MonkeyPatch):
    emp_active, _ = oidc_env
    callback_uri = "http://librechat.test:3080/oauth/openid/callback"
    jwks_pub = RSAAlgorithm.from_jwk(json.dumps(client.get("/api/v1/oidc/jwks").json()["keys"][0]))

    def _exchange_for(emp_no: str) -> tuple[dict, dict, dict]:
        code = oidc_service.issue_code(emp_no=emp_no, client_id="librechat", redirect_uri=callback_uri)
        resp = client.post(
            "/api/v1/oidc/token",
            data={
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": callback_uri,
                "client_id": "librechat",
                "client_secret": "oidc-secret-2026",
            },
        )
        assert resp.status_code == 200, resp.text
        body = resp.json()
        id_claims = jwt.decode(
            body["id_token"],
            jwks_pub,
            algorithms=["RS256"],
            audience="librechat",
            issuer="http://rgone.test/api/v1/oidc",
        )
        acc_claims = decode_access_token(body["access_token"])
        assert acc_claims is not None
        assert acc_claims["typ"] == "oidc_access"
        ui = client.get("/api/v1/oidc/userinfo", headers={"Authorization": f"Bearer {body['access_token']}"}).json()
        return id_claims, acc_claims, ui

    # 1. 普通员工 -> ["USER"]
    monkeypatch.setattr(settings, "ADMIN_BOOTSTRAP_EMP_NOS", "")
    id_c, acc_c, ui = _exchange_for(emp_active.emp_no)
    assert id_c["roles"] == ["USER"]
    assert acc_c["roles"] == ["USER"]
    assert ui["roles"] == ["USER"]

    # 2. bootstrap 管理员 -> ["ADMIN", "USER"]
    monkeypatch.setattr(settings, "ADMIN_BOOTSTRAP_EMP_NOS", emp_active.emp_no)
    id_c, acc_c, ui = _exchange_for(emp_active.emp_no)
    assert id_c["roles"] == ["ADMIN", "USER"]
    assert acc_c["roles"] == ["ADMIN", "USER"]
    assert ui["roles"] == ["ADMIN", "USER"]

    # 3. AdminUser 表启用 -> ["ADMIN", "USER"]，停用 -> ["USER"]，且 refresh_token 分支一致
    monkeypatch.setattr(settings, "ADMIN_BOOTSTRAP_EMP_NOS", "")
    adm = AdminUser(
        username=emp_active.emp_no,
        emp_no=emp_active.emp_no,
        display_name=emp_active.name,
        password_hash="",
        role="operator",
        is_active=True,
    )
    db_session.add(adm)
    db_session.commit()
    try:
        id_c, acc_c, ui = _exchange_for(emp_active.emp_no)
        assert id_c["roles"] == ["ADMIN", "USER"]
        assert acc_c["roles"] == ["ADMIN", "USER"]
        assert ui["roles"] == ["ADMIN", "USER"]

        rt = oidc_service.sign_refresh_token(emp_no=emp_active.emp_no, client_id="librechat")
        r_ref = client.post(
            "/api/v1/oidc/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": rt,
                "client_id": "librechat",
                "client_secret": "oidc-secret-2026",
            },
        )
        assert r_ref.status_code == 200
        ref_id = jwt.decode(
            r_ref.json()["id_token"],
            jwks_pub,
            algorithms=["RS256"],
            audience="librechat",
            issuer="http://rgone.test/api/v1/oidc",
        )
        ref_acc = decode_access_token(r_ref.json()["access_token"])
        assert ref_id["roles"] == ["ADMIN", "USER"]
        assert ref_acc is not None and ref_acc["typ"] == "oidc_access"
        assert ref_acc["roles"] == ["ADMIN", "USER"]

        adm.is_active = False
        db_session.commit()
        id_c, acc_c, ui = _exchange_for(emp_active.emp_no)
        assert id_c["roles"] == ["USER"]
        assert acc_c["roles"] == ["USER"]
        assert ui["roles"] == ["USER"]
    finally:
        db_session.delete(adm)
        db_session.commit()


def test_oidc_discovery_exposes_end_session_endpoint(client, oidc_env):
    disc = client.get("/api/v1/oidc/.well-known/openid-configuration")
    assert disc.status_code == 200
    assert disc.json()["end_session_endpoint"] == "http://rgone.test/api/v1/oidc/end-session"


def test_session_sync_logout_revocation_and_same_second_relogin(client, oidc_env):
    emp_active, _ = oidc_env
    sid_chrome = "sid_chrome_001"
    sid_chrome_2 = "sid_chrome_002"

    # 1. 无 Cookie -> authenticated=false
    r_empty = client.get("/api/v1/auth/session")
    assert r_empty.status_code == 200
    assert r_empty.json() == {"authenticated": False, "onechat_public_url": ""}

    # 2. 携带有效 Cookie（带 sid）-> 恢复会话
    emp_jwt = create_access_token(
        {"sub": emp_active.emp_no, "role": "employee", "name": emp_active.name, "sid": sid_chrome},
        expires_delta=timedelta(hours=1),
    )
    acc_tok, _ = oidc_service.sign_access_token(
        emp_no=emp_active.emp_no, name=emp_active.name, client_id="librechat", sid=sid_chrome
    )
    ref_tok = oidc_service.sign_refresh_token(emp_no=emp_active.emp_no, client_id="librechat", sid=sid_chrome)

    r_ok = client.get("/api/v1/auth/session", cookies={"rgone_emp_session": emp_jwt})
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["authenticated"] is True
    assert body["access_token"] == emp_jwt
    assert body["emp_no"] == emp_active.emp_no
    assert body["name"] == emp_active.name

    # 3. 登出后 Cookie 被清理，该 sid 关联的员工 JWT、OIDC access_token、refresh_token 全部立即失效
    r_out = client.post("/api/v1/auth/logout", cookies={"rgone_emp_session": emp_jwt})
    assert r_out.status_code == 200
    assert r_out.json() == {"ok": True}
    assert "rgone_emp_session=" in r_out.headers.get("set-cookie", "")

    assert client.get("/api/v1/auth/session", cookies={"rgone_emp_session": emp_jwt}).json() == {"authenticated": False, "onechat_public_url": ""}
    assert oidc_service.verify_access_token(acc_tok, client_id="librechat") is None
    assert oidc_service.verify_refresh_token(ref_tok, client_id="librechat") is None
    assert (
        client.get("/api/v1/oidc/userinfo", headers={"Authorization": f"Bearer {acc_tok}"}).status_code == 401
    )
    assert (
        client.post(
            "/api/v1/oidc/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": ref_tok,
                "client_id": "librechat",
                "client_secret": "oidc-secret-2026",
            },
        ).status_code
        == 400
    )

    # 4. 同一秒内重新登录签发全新 sid_chrome_2 -> 全部接口正常（无需 min_iat hack）
    new_emp_jwt = create_access_token(
        {"sub": emp_active.emp_no, "role": "employee", "name": emp_active.name, "sid": sid_chrome_2},
        expires_delta=timedelta(hours=1),
    )
    new_acc_tok, _ = oidc_service.sign_access_token(
        emp_no=emp_active.emp_no, name=emp_active.name, client_id="librechat", sid=sid_chrome_2
    )
    assert client.get("/api/v1/auth/session", cookies={"rgone_emp_session": new_emp_jwt}).json()["authenticated"] is True
    assert oidc_service.verify_access_token(new_acc_tok, client_id="librechat") is not None


def test_oidc_end_session_slo_and_open_redirect_guard(client, oidc_env):
    emp_active, _ = oidc_env
    sid = "sid_slo_001"
    acc_tok, _ = oidc_service.sign_access_token(
        emp_no=emp_active.emp_no, name=emp_active.name, client_id="librechat", sid=sid
    )
    id_tok = oidc_service.sign_id_token(
        emp_no=emp_active.emp_no,
        name=emp_active.name,
        client_id="librechat",
        issuer="http://rgone.test/api/v1/oidc",
        expires_seconds=-10,  # 验证过期 id_token_hint 仍可用于登出
        sid=sid,
    )

    # 1. 合法同源 post_logout_redirect_uri（与 OIDC_REDIRECT_URIS 同源）
    r_slo = client.get(
        "/api/v1/oidc/end-session",
        params={
            "id_token_hint": id_tok,
            "post_logout_redirect_uri": "http://librechat.test:3080/login",
            "state": "bye-1",
        },
    )
    assert r_slo.status_code == 200
    assert r_slo.headers["cache-control"] == "no-store"
    assert "rgone_emp_session=" in r_slo.headers.get("set-cookie", "")
    assert "localStorage.removeItem('rgone_emp_token')" in r_slo.text
    assert 'window.location.replace("http://librechat.test:3080/login?state=bye-1")' in r_slo.text
    # 会话已被吊销
    assert oidc_service.verify_access_token(acc_tok, client_id="librechat") is None

    # 2. 非法外部域名 -> 回退到 "/"（防 Open Redirect）
    r_evil = client.get(
        "/api/v1/oidc/end-session",
        params={
            "id_token_hint": id_tok,
            "post_logout_redirect_uri": "https://evil.example.com/phish",
        },
    )
    assert r_evil.status_code == 200
    assert 'window.location.replace("/")' in r_evil.text
    assert "evil.example.com" not in r_evil.text


def test_sid_isolation_between_chrome_and_dsh_and_legacy_compat(client, oidc_env, monkeypatch: pytest.MonkeyPatch):
    emp_active, _ = oidc_env
    callback_uri = "http://librechat.test:3080/oauth/openid/callback"
    monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "hub-secret-test")

    sid_chrome = "sid_chrome_iso_1"
    sid_dsh = "sid_dsh_iso_1"

    chrome_jwt = create_access_token(
        {"sub": emp_active.emp_no, "role": "employee", "name": emp_active.name, "sid": sid_chrome},
        expires_delta=timedelta(hours=1),
    )
    dsh_jwt = create_access_token(
        {"sub": emp_active.emp_no, "role": "employee", "name": emp_active.name, "sid": sid_dsh},
        expires_delta=timedelta(hours=1),
    )
    legacy_jwt = create_access_token(
        {"sub": emp_active.emp_no, "role": "employee", "name": emp_active.name},
        expires_delta=timedelta(hours=1),
    )

    # 1. 策略 A：旧 Cookie 无 sid 访问 /authorize 必须跳转重新登录
    r_legacy_auth = client.get(
        "/api/v1/oidc/authorize",
        params={"client_id": "librechat", "response_type": "code", "redirect_uri": callback_uri},
        cookies={"rgone_emp_session": legacy_jwt},
        follow_redirects=False,
    )
    assert r_legacy_auth.status_code == 302
    assert r_legacy_auth.headers["location"].startswith("/?oidc_next=")

    # 2. Chrome 走 OIDC 继承 sid_chrome，并用 refresh_token 续期后仍保留 sid_chrome
    r_auth = client.get(
        "/api/v1/oidc/authorize",
        params={"client_id": "librechat", "response_type": "code", "redirect_uri": callback_uri},
        cookies={"rgone_emp_session": chrome_jwt},
        follow_redirects=False,
    )
    assert r_auth.status_code == 302
    code = parse_qs(urlparse(r_auth.headers["location"]).query)["code"][0]
    r_tok = client.post(
        "/api/v1/oidc/token",
        data={
            "grant_type": "authorization_code",
            "code": code,
            "redirect_uri": callback_uri,
            "client_id": "librechat",
            "client_secret": "oidc-secret-2026",
        },
    )
    assert r_tok.status_code == 200
    rt1 = r_tok.json()["refresh_token"]
    r_ref = client.post(
        "/api/v1/oidc/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": rt1,
            "client_id": "librechat",
            "client_secret": "oidc-secret-2026",
        },
    )
    assert r_ref.status_code == 200
    acc_after_refresh = r_ref.json()["access_token"]
    rt_after_refresh = r_ref.json()["refresh_token"]
    assert decode_access_token(acc_after_refresh)["sid"] == sid_chrome
    assert decode_access_token(rt_after_refresh)["sid"] == sid_chrome

    # 3. Chrome 端 /end-session 仅吊销 sid_chrome：Chrome 全部失效（含 introspect），DSH 与旧无 sid Token 不受影响
    client.get("/api/v1/oidc/end-session", cookies={"rgone_emp_session": chrome_jwt})
    assert client.get("/api/v1/auth/session", cookies={"rgone_emp_session": chrome_jwt}).json() == {"authenticated": False, "onechat_public_url": ""}
    assert oidc_service.verify_access_token(acc_after_refresh, client_id="librechat") is None
    assert oidc_service.verify_refresh_token(rt_after_refresh, client_id="librechat") is None
    assert (
        client.post(
            "/api/v1/auth/internal/introspect",
            json={"token": acc_after_refresh},
            headers={"X-Internal-Secret": "hub-secret-test"},
        ).json()
        == {"active": False, "reason": "session_revoked"}
    )
    assert client.get("/api/v1/me/token", headers={"Authorization": f"Bearer {dsh_jwt}"}).status_code == 200
    assert (
        client.post(
            "/api/v1/auth/internal/introspect",
            json={"token": dsh_jwt},
            headers={"X-Internal-Secret": "hub-secret-test"},
        ).json()["active"]
        is True
    )
    assert client.get("/api/v1/me/token", headers={"Authorization": f"Bearer {legacy_jwt}"}).status_code == 200

    # 4. 反向隔离：DSH 退出仅吊销 sid_dsh，不影响重新登录的 Chrome sid_chrome_2
    sid_chrome_2 = "sid_chrome_iso_2"
    chrome_jwt_2 = create_access_token(
        {"sub": emp_active.emp_no, "role": "employee", "name": emp_active.name, "sid": sid_chrome_2},
        expires_delta=timedelta(hours=1),
    )
    chrome_acc_2, _ = oidc_service.sign_access_token(
        emp_no=emp_active.emp_no, name=emp_active.name, client_id="librechat", sid=sid_chrome_2
    )
    client.post("/api/v1/auth/logout", headers={"Authorization": f"Bearer {dsh_jwt}"})
    assert client.get("/api/v1/me/token", headers={"Authorization": f"Bearer {dsh_jwt}"}).status_code == 401
    assert client.get("/api/v1/auth/session", cookies={"rgone_emp_session": chrome_jwt_2}).json()["authenticated"] is True
    assert oidc_service.verify_access_token(chrome_acc_2, client_id="librechat") is not None


def test_session_returns_onechat_public_url_unauth_and_auth(client, oidc_env, monkeypatch):
    emp_active, _ = oidc_env
    monkeypatch.setattr(settings, "ONECHAT_PUBLIC_URL", "http://chat.rg///")

    r_unauth = client.get("/api/v1/auth/session")
    assert r_unauth.status_code == 200
    assert r_unauth.json() == {
        "authenticated": False,
        "onechat_public_url": "http://chat.rg",
    }

    emp_jwt = create_access_token(
        {"sub": emp_active.emp_no, "role": "employee", "name": emp_active.name, "sid": "sid_url_test"},
        expires_delta=timedelta(hours=1),
    )
    r_auth = client.get("/api/v1/auth/session", cookies={"rgone_emp_session": emp_jwt})
    assert r_auth.status_code == 200
    body = r_auth.json()
    assert body["authenticated"] is True
    assert body["onechat_public_url"] == "http://chat.rg"

    monkeypatch.setattr(settings, "ONECHAT_PUBLIC_URL", "")
    assert client.get("/api/v1/auth/session").json()["onechat_public_url"] == ""
