"""内部 GET /api/v1/internal/resolve-sk 接口单元测试（覆盖安全隔离、静默签发与并发租约）。"""

from __future__ import annotations

import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

from backend.app.core.config import settings
from backend.app.core.security import create_access_token, encrypt_secret
from backend.app.main import app
from backend.app.models.employee import Employee
from backend.app.models.setting import SystemSetting
from backend.app.models.token import UserToken
from backend.app.services.new_api_client import new_api_client
from backend.app.services.oidc_service import oidc_service

PROXY_SECRET = "test-internal-proxy-secret-2026"
ENDPOINT = "/api/v1/internal/resolve-sk"
EMP_PREFIX = "proxy_test_"


@pytest.fixture()
def proxy_env(db_session, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "OIDC_ENABLED", True)
    monkeypatch.setattr(settings, "OIDC_CLIENT_ID", "librechat")
    monkeypatch.setattr(settings, "INTERNAL_PROXY_SECRET", PROXY_SECRET)

    emp_new = Employee(emp_no=f"{EMP_PREFIX}new", name="新员工", department="科技部", is_active=True)
    emp_cached = Employee(emp_no=f"{EMP_PREFIX}cached", name="老员工", department="科技部", is_active=True)
    emp_disabled = Employee(emp_no=f"{EMP_PREFIX}disabled", name="禁用员工", department="科技部", is_active=True)
    emp_inactive = Employee(emp_no=f"{EMP_PREFIX}inactive", name="停用员工", department="科技部", is_active=False)
    emp_conc = Employee(emp_no=f"{EMP_PREFIX}conc", name="并发员工", department="科技部", is_active=True)

    db_session.add_all([emp_new, emp_cached, emp_disabled, emp_inactive, emp_conc])
    db_session.flush()

    db_session.add_all([
        UserToken(
            emp_no=emp_cached.emp_no,
            new_api_token_id=101,
            token_name=f"EMP_{emp_cached.emp_no}_老员工",
            api_key_encrypted=encrypt_secret("sk-cached-personal-key-001"),
            status="active",
        ),
        UserToken(
            emp_no=emp_disabled.emp_no,
            new_api_token_id=102,
            token_name=f"EMP_{emp_disabled.emp_no}_禁用员工",
            api_key_encrypted=encrypt_secret("sk-disabled-personal-key-002"),
            status="disabled",
        ),
    ])
    db_session.commit()

    try:
        yield {
            "new": emp_new,
            "cached": emp_cached,
            "disabled": emp_disabled,
            "inactive": emp_inactive,
            "conc": emp_conc,
        }
    finally:
        emp_nos = [f"{EMP_PREFIX}{s}" for s in ("new", "cached", "disabled", "inactive", "conc")]
        db_session.query(UserToken).filter(UserToken.emp_no.in_(emp_nos)).delete(synchronize_session=False)
        db_session.query(Employee).filter(Employee.emp_no.in_(emp_nos)).delete(synchronize_session=False)
        db_session.query(SystemSetting).filter(
            SystemSetting.key.like("token_claim_%")
        ).delete(synchronize_session=False)
        db_session.commit()


def _issue_access_token(emp_no: str, name: str = "测试") -> str:
    tok, _ = oidc_service.sign_access_token(emp_no=emp_no, name=name, client_id="librechat")
    return tok


def test_resolve_sk_secret_guard(client, proxy_env, monkeypatch: pytest.MonkeyPatch):
    tok = _issue_access_token(proxy_env["cached"].emp_no)

    # 1. 缺少 secret -> 403
    assert client.get(ENDPOINT, headers={"Authorization": f"Bearer {tok}"}).status_code == 403
    # 2. 错误 secret -> 403
    assert client.get(
        ENDPOINT,
        headers={"Authorization": f"Bearer {tok}", "X-Internal-Proxy-Secret": "wrong-secret"},
    ).status_code == 403
    # 3. 服务端未配置 INTERNAL_PROXY_SECRET -> 403
    monkeypatch.setattr(settings, "INTERNAL_PROXY_SECRET", "")
    assert client.get(
        ENDPOINT,
        headers={"Authorization": f"Bearer {tok}", "X-Internal-Proxy-Secret": PROXY_SECRET},
    ).status_code == 403


def test_resolve_sk_invalid_tokens(client, proxy_env):
    headers_base = {"X-Internal-Proxy-Secret": PROXY_SECRET}

    # 无 Authorization
    assert client.get(ENDPOINT, headers=headers_base).status_code == 401
    # 伪造签名
    assert client.get(
        ENDPOINT,
        headers={**headers_base, "Authorization": "Bearer not.a.jwt"},
    ).status_code == 401
    # refresh_token 不能换 Key
    rt = oidc_service.sign_refresh_token(emp_no=proxy_env["cached"].emp_no, client_id="librechat")
    assert client.get(
        ENDPOINT,
        headers={**headers_base, "Authorization": f"Bearer {rt}"},
    ).status_code == 401
    # 普通门户 JWT（缺 typ=oidc_access 和 client_id）不能换 Key
    portal_jwt = create_access_token(
        {"sub": proxy_env["cached"].emp_no, "role": "employee"},
        expires_delta=timedelta(hours=1),
    )
    assert client.get(
        ENDPOINT,
        headers={**headers_base, "Authorization": f"Bearer {portal_jwt}"},
    ).status_code == 401
    # 错误 client_id
    other_tok, _ = oidc_service.sign_access_token(
        emp_no=proxy_env["cached"].emp_no, name="老员工", client_id="other-app"
    )
    assert client.get(
        ENDPOINT,
        headers={**headers_base, "Authorization": f"Bearer {other_tok}"},
    ).status_code == 401
    # 过期 token
    expired_tok = create_access_token(
        {
            "sub": proxy_env["cached"].emp_no,
            "typ": "oidc_access",
            "role": "employee",
            "client_id": "librechat",
        },
        expires_delta=timedelta(seconds=-10),
    )
    assert client.get(
        ENDPOINT,
        headers={**headers_base, "Authorization": f"Bearer {expired_tok}"},
    ).status_code == 401


def test_resolve_sk_inactive_and_disabled_denied_without_reprovision(
    client, proxy_env, monkeypatch: pytest.MonkeyPatch
):
    create_mock = AsyncMock()
    monkeypatch.setattr(new_api_client, "create_token", create_mock)

    # 停用员工 -> 403
    tok_inactive = _issue_access_token(proxy_env["inactive"].emp_no)
    r_inact = client.get(
        ENDPOINT,
        headers={"Authorization": f"Bearer {tok_inactive}", "X-Internal-Proxy-Secret": PROXY_SECRET},
    )
    assert r_inact.status_code == 403
    assert r_inact.json()["detail"] == "employee_inactive"

    # 不存在员工 -> 403
    tok_missing = _issue_access_token("no_such_emp_999")
    r_miss = client.get(
        ENDPOINT,
        headers={"Authorization": f"Bearer {tok_missing}", "X-Internal-Proxy-Secret": PROXY_SECRET},
    )
    assert r_miss.status_code == 403

    # 已禁用 Token -> 403 且严禁调用 create_token 复活
    tok_disabled = _issue_access_token(proxy_env["disabled"].emp_no)
    r_dis = client.get(
        ENDPOINT,
        headers={"Authorization": f"Bearer {tok_disabled}", "X-Internal-Proxy-Secret": PROXY_SECRET},
    )
    assert r_dis.status_code == 403
    assert r_dis.json()["detail"] == "token_disabled"
    assert create_mock.await_count == 0


def test_resolve_sk_cached_key_does_not_call_gateway(client, proxy_env, monkeypatch: pytest.MonkeyPatch):
    create_mock = AsyncMock()
    monkeypatch.setattr(new_api_client, "create_token", create_mock)

    tok = _issue_access_token(proxy_env["cached"].emp_no)
    resp = client.get(
        ENDPOINT,
        headers={"Authorization": f"Bearer {tok}", "X-Internal-Proxy-Secret": PROXY_SECRET},
    )
    assert resp.status_code == 204
    assert resp.content == b""
    assert resp.headers["X-Upstream-Authorization"] == "Bearer sk-cached-personal-key-001"
    assert resp.headers["Cache-Control"] == "no-store"
    assert create_mock.await_count == 0


def test_resolve_sk_auto_provision_failure_returns_502(client, proxy_env, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(new_api_client, "get_token_by_name", AsyncMock(return_value=None))
    monkeypatch.setattr(
        new_api_client,
        "create_token",
        AsyncMock(side_effect=RuntimeError("secret-upstream-token-leak")),
    )
    tok = _issue_access_token(proxy_env["new"].emp_no)
    resp = client.get(
        ENDPOINT,
        headers={"Authorization": f"Bearer {tok}", "X-Internal-Proxy-Secret": PROXY_SECRET},
    )
    assert resp.status_code == 502
    assert "secret-upstream-token-leak" not in resp.text
    assert resp.json()["detail"] == "upstream_provisioning_failed"


def test_resolve_sk_auto_provision_concurrent_creates_single_key(
    db_session, proxy_env, monkeypatch: pytest.MonkeyPatch
):
    call_count = 0

    async def fake_get_by_name(name: str, clean_duplicates: bool = False):
        await asyncio.sleep(0.05)
        return None

    async def fake_create(name: str):
        nonlocal call_count
        call_count += 1
        await asyncio.sleep(0.15)
        return {"id": 9001, "key": "sk-auto-provisioned-concurrent-key", "name": name}

    monkeypatch.setattr(new_api_client, "get_token_by_name", fake_get_by_name)
    monkeypatch.setattr(new_api_client, "create_token", fake_create)

    tok = _issue_access_token(proxy_env["conc"].emp_no)
    headers = {"Authorization": f"Bearer {tok}", "X-Internal-Proxy-Secret": PROXY_SECRET}

    async def _run():
        transport = ASGITransport(app=app)
        async with AsyncClient(transport=transport, base_url="http://test") as ac:
            return await asyncio.gather(*[ac.get(ENDPOINT, headers=headers) for _ in range(5)])

    responses = asyncio.run(_run())
    assert call_count == 1
    assert all(r.status_code == 204 for r in responses), [(r.status_code, r.text) for r in responses]
    assert all(
        r.headers["X-Upstream-Authorization"] == "Bearer sk-auto-provisioned-concurrent-key"
        for r in responses
    )

    saved = db_session.query(UserToken).filter(UserToken.emp_no == proxy_env["conc"].emp_no).all()
    assert len(saved) == 1
    assert saved[0].status == "active"


def test_verify_proxy_token_reasons_and_id_token_compat(client, proxy_env, tmp_path, monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr(settings, "DEPLOYMENT_DATA_DIR", tmp_path)
    oidc_service.reset_for_tests()
    emp_no = proxy_env["cached"].emp_no
    headers_base = {"X-Internal-Proxy-Secret": PROXY_SECRET}

    # 1. dummy-proxy-auth -> fallback_dummy_key & 401
    p, reason = oidc_service.verify_proxy_token("dummy-proxy-auth", client_id="librechat")
    assert p is None and reason == "fallback_dummy_key"
    assert client.get(ENDPOINT, headers={**headers_base, "Authorization": "Bearer dummy-proxy-auth"}).status_code == 401

    # 2. 过期 oidc_access -> expired_access_token
    expired_acc = create_access_token(
        {"sub": emp_no, "typ": "oidc_access", "role": "employee", "client_id": "librechat"},
        expires_delta=timedelta(seconds=-10),
    )
    p, reason = oidc_service.verify_proxy_token(expired_acc, client_id="librechat")
    assert p is None and reason == "expired_access_token"

    # 3. 错误 typ -> wrong_typ_...
    portal_jwt = create_access_token({"sub": emp_no, "role": "employee"}, expires_delta=timedelta(hours=1))
    p, reason = oidc_service.verify_proxy_token(portal_jwt, client_id="librechat")
    assert p is None and reason == "wrong_typ_unknown"

    # 4. 合法未过期 RS256 id_token -> ok_id_token & resolve-sk 返回 204
    sid = "sid_proxy_compat_01"
    acc_tok, _ = oidc_service.sign_access_token(emp_no=emp_no, name="老员工", client_id="librechat", sid=sid)
    id_tok = oidc_service.sign_id_token(
        emp_no=emp_no,
        name="老员工",
        client_id="librechat",
        issuer="http://rgone.test/api/v1/oidc",
        expires_seconds=3600,
        sid=sid,
    )
    p, reason = oidc_service.verify_proxy_token(id_tok, client_id="librechat")
    assert p is not None and p["sub"] == emp_no and reason == "ok_id_token"
    r_id = client.get(ENDPOINT, headers={**headers_base, "Authorization": f"Bearer {id_tok}"})
    assert r_id.status_code == 204
    assert r_id.headers["X-Upstream-Authorization"] == "Bearer sk-cached-personal-key-001"

    # 5. 注销该 sid 后，原 oidc_access 与原 id_token 均返回 revoked_session & 401；其他 sid 不受影响
    other_sid = "sid_proxy_other_02"
    other_acc, _ = oidc_service.sign_access_token(emp_no=emp_no, name="老员工", client_id="librechat", sid=other_sid)
    oidc_service.revoke_session(sid)
    p_acc, r_acc = oidc_service.verify_proxy_token(acc_tok, client_id="librechat")
    assert p_acc is None and r_acc == "revoked_session"
    p_id, r_id_rev = oidc_service.verify_proxy_token(id_tok, client_id="librechat")
    assert p_id is None and r_id_rev == "revoked_session"
    assert client.get(ENDPOINT, headers={**headers_base, "Authorization": f"Bearer {acc_tok}"}).status_code == 401
    assert client.get(ENDPOINT, headers={**headers_base, "Authorization": f"Bearer {id_tok}"}).status_code == 401
    assert client.get(ENDPOINT, headers={**headers_base, "Authorization": f"Bearer {other_acc}"}).status_code == 204
