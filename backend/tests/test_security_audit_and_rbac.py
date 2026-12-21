from __future__ import annotations
import json
from datetime import datetime, timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
import pytest
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.requests import Request

from backend.app.core.config import settings
from backend.app.core.security import create_access_token, decrypt_secret, encrypt_secret, hash_password
from backend.app.models.admin_user import AdminUser
from backend.app.models.article import Article
from backend.app.models.audit_log import AuditLog
from backend.app.models.auth_lockout import AuthLockout
from backend.app.models.employee import Employee
from backend.app.models.log_cache import UsageLogCache
from backend.app.models.plugin import Plugin, PluginVersion
from backend.app.models.setting import SystemSetting
from backend.app.models.token import UserToken
from backend.app.models.verification_code import VerificationCode
from backend.app.services.audit_service import AuditService, csv_safe_cell, resolve_client_ip
from backend.app.services.init_db import ensure_bootstrap_admins
from backend.app.services.share_service import resolve_viewer
from backend.app.services.xiaomishu_service import XiaomishuService
from fastapi.security import HTTPAuthorizationCredentials


def _make_admin_jwt(username: str, admin_role: str) -> str:
    scopes = [] if admin_role == "auditor" else ["hub:admin"]
    return create_access_token(
        {
            "sub": username,
            "role": "admin",
            "admin_role": admin_role,
            "scopes": scopes,
            "hub_admin": admin_role != "auditor",
        },
        expires_delta=timedelta(hours=1),
    )


def _make_emp_jwt(emp_no: str, name: str = "员工") -> str:
    return create_access_token(
        {"sub": emp_no, "name": name, "department": "科技部", "role": "employee"},
        expires_delta=timedelta(days=1),
    )


def _seed_rbac_actors(db_session):
    """创建完整测试角色矩阵：普通员工、auditor、operator、super_admin、已停用员工(绑超管)"""
    actors = [
        ("900001", "普通员工", True, None),
        ("900002", "审计员", True, "auditor"),
        ("900003", "运维审批员", True, "operator"),
        ("900004", "超管甲", True, "super_admin"),
        ("900005", "停用超管", False, "super_admin"),
    ]
    for emp_no, name, active, role in actors:
        emp = db_session.query(Employee).filter(Employee.emp_no == emp_no).first()
        if not emp:
            emp = Employee(emp_no=emp_no, name=name, department="金融科技部", is_active=active)
            db_session.add(emp)
        else:
            emp.is_active = active
        if role:
            adm = db_session.query(AdminUser).filter(AdminUser.username == emp_no).first()
            if not adm:
                adm = AdminUser(
                    username=emp_no,
                    emp_no=emp_no,
                    display_name=name,
                    password_hash="",
                    role=role,
                    is_active=True,
                )
                db_session.add(adm)
            else:
                adm.emp_no = emp_no
                adm.role = role
                adm.password_hash = ""
                adm.is_active = True
    # 确保本地应急 admin 为活跃 super_admin
    local_admin = db_session.query(AdminUser).filter(AdminUser.username == settings.INIT_ADMIN_USERNAME).first()
    if local_admin:
        local_admin.is_active = True
        local_admin.emp_no = None
        local_admin.role = "super_admin"
    db_session.commit()


def _make_fake_request(peer_host: str, headers: dict[str, str]) -> Request:
    raw_headers = [(k.lower().encode("latin-1"), v.encode("latin-1")) for k, v in headers.items()]
    scope = {
        "type": "http",
        "method": "POST",
        "path": "/test",
        "headers": raw_headers,
        "client": (peer_host, 12345),
    }
    return Request(scope)


def test_trusted_proxy_ip_extraction(monkeypatch):
    monkeypatch.setattr(settings, "TRUSTED_PROXY_IPS", "127.0.0.1,::1,172.16.0.0/12")

    # 不可信直连来源伪造 X-Forwarded-For / X-Real-IP，必须忽略
    req_spoof = _make_fake_request(
        "10.20.30.40",
        {"X-Forwarded-For": "1.2.3.4", "X-Real-IP": "5.6.7.8"},
    )
    assert resolve_client_ip(req_spoof) == "10.20.30.40"

    # 可信 Nginx 代理优先采信覆写后的 X-Real-IP
    req_nginx = _make_fake_request(
        "172.18.0.5",
        {"X-Real-IP": "10.88.1.9", "X-Forwarded-For": "9.9.9.9, 10.88.1.9"},
    )
    assert resolve_client_ip(req_nginx) == "10.88.1.9"

    # 无 X-Real-IP 时取 X-Forwarded-For 从右往左第一个非可信 IP
    req_xff = _make_fake_request(
        "127.0.0.1",
        {"X-Forwarded-For": "1.1.1.1, 10.66.77.88, 172.19.0.2"},
    )
    assert resolve_client_ip(req_xff) == "10.66.77.88"


def test_audit_log_append_only_triggers(db_session):
    AuditService.record(
        db_session,
        actor_type="admin",
        actor_id="trigger_test",
        action="test.trigger",
        category="security",
        result="success",
        detail={"secret_token": "should-be-masked-123456"},
    )
    db_session.commit()

    row = db_session.query(AuditLog).filter(AuditLog.action == "test.trigger").order_by(AuditLog.id.desc()).first()
    assert row is not None
    assert "should-be-masked-123456" not in row.detail_json
    assert "sha256_prefix" in row.detail_json

    with pytest.raises((IntegrityError, OperationalError)):
        db_session.execute(
            AuditLog.__table__.update().where(AuditLog.id == row.id).values(action="tampered")
        )
        db_session.commit()
    db_session.rollback()

    with pytest.raises((IntegrityError, OperationalError)):
        db_session.execute(AuditLog.__table__.delete().where(AuditLog.id == row.id))
        db_session.commit()
    db_session.rollback()


def test_bound_admin_otp_dual_token_and_send_code(client, db_session, monkeypatch):
    _seed_rbac_actors(db_session)
    monkeypatch.setattr(settings, "MOCK_XIAOMISHU_OTP", False)

    # 1. send-code 对绑定工号的管理员必须走验证码流程（is_admin=False）
    with patch.object(XiaomishuService, "send_notification", new=AsyncMock(return_value=(True, "ok"))):
        resp = client.post("/api/v1/auth/send-code", json={"account": "900003"})
    assert resp.status_code == 200
    assert resp.json()["is_admin"] is False

    # 2. 注入合法验证码哈希并登录（operator）
    code = "654321"
    db_session.add(
        VerificationCode(
            emp_no="900003",
            code_hash=XiaomishuService._hash_code("900003", code),
            expire_at=datetime.utcnow() + timedelta(minutes=5),
            sent_at=datetime.utcnow(),
            is_used=False,
        )
    )
    db_session.commit()

    login_resp = client.post("/api/v1/auth/login", json={"account": "900003", "code": code})
    assert login_resp.status_code == 200
    body = login_resp.json()
    assert body["user_type"] == "employee"
    assert body["access_token"]
    assert body["admin_access_token"]
    assert body["admin_role"] == "operator"
    assert body["admin_username"] == "900003"
    assert body["admin_expires_in"] == settings.ADMIN_JWT_EXPIRE_HOURS * 3600

    # 3. 绑定工号管理员严禁走密码登录
    pwd_resp = client.post("/api/v1/auth/admin/login", json={"username": "900003", "password": "fake-password"})
    assert pwd_resp.status_code in (401, 429)

    # 4. 审计日志记录了登录成功
    audit_row = (
        db_session.query(AuditLog)
        .filter(AuditLog.actor_id == "900003", AuditLog.action == "auth.employee_login.success")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert audit_row is not None
    assert audit_row.result == "success"


def test_break_glass_admin_lockout_and_disable_switch(client, db_session, monkeypatch):
    _seed_rbac_actors(db_session)
    db_session.query(AuthLockout).delete()
    db_session.commit()

    monkeypatch.setattr(settings, "AUTH_MAX_FAILURES", 3)
    monkeypatch.setattr(settings, "ADMIN_PASSWORD_LOGIN_ENABLED", True)

    # 连续输错触发锁定
    for i in range(3):
        resp = client.post(
            "/api/v1/auth/admin/login",
            json={"username": settings.INIT_ADMIN_USERNAME, "password": f"wrong-{i}"},
            headers={"User-Agent": "pytest-agent"},
        )
        if i < 2:
            assert resp.status_code == 401
        else:
            assert resp.status_code == 429

    # 锁定期间即使输入正确密码也返回 429
    resp_locked = client.post(
        "/api/v1/auth/admin/login",
        json={"username": settings.INIT_ADMIN_USERNAME, "password": settings.INIT_ADMIN_PASSWORD},
    )
    assert resp_locked.status_code == 429

    # 清理锁定后成功登录 -> break_glass=true 留痕
    db_session.query(AuthLockout).delete()
    db_session.commit()
    ok_resp = client.post(
        "/api/v1/auth/admin/login",
        json={"username": settings.INIT_ADMIN_USERNAME, "password": settings.INIT_ADMIN_PASSWORD},
        headers={"User-Agent": "pytest-break-glass"},
    )
    assert ok_resp.status_code == 200
    assert ok_resp.json()["admin_role"] == "super_admin"

    ok_audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.actor_id == settings.INIT_ADMIN_USERNAME, AuditLog.action == "auth.admin_login.success")
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert ok_audit is not None
    assert json.loads(ok_audit.detail_json).get("break_glass") is True
    assert ok_audit.user_agent == "pytest-break-glass"

    # 关闭开关后返回 403
    monkeypatch.setattr(settings, "ADMIN_PASSWORD_LOGIN_ENABLED", False)
    off_resp = client.post(
        "/api/v1/auth/admin/login",
        json={"username": settings.INIT_ADMIN_USERNAME, "password": settings.INIT_ADMIN_PASSWORD},
    )
    assert off_resp.status_code == 403


def test_full_rbac_permission_matrix_and_settings_masking(client, db_session, monkeypatch):
    _seed_rbac_actors(db_session)
    monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "test-internal-secret-123")
    monkeypatch.setattr(settings, "RGONE_NOTIFY_API_KEY", "test-notify-key-123")

    # 准备加密密钥与测试业务数据
    real_secret = "sk-real-super-secret-value-9876"
    s = db_session.query(SystemSetting).filter(SystemSetting.key == "new_api_access_token").first()
    if not s:
        s = SystemSetting(key="new_api_access_token", value=encrypt_secret(real_secret))
        db_session.add(s)
    else:
        s.value = encrypt_secret(real_secret)

    emp_target = db_session.query(Employee).filter(Employee.emp_no == "900001").first()
    tok = db_session.query(UserToken).filter(UserToken.emp_no == "900001").first()
    if not tok:
        tok = UserToken(
            emp_no="900001",
            token_name="tk-900001",
            api_key_encrypted=encrypt_secret("sk-emp-orig-123456"),
            status="active",
        )
        db_session.add(tok)

    art = Article(
        title="待审测试案例",
        category="提效秘籍",
        content_md="body",
        author_emp_no="900001",
        author_name="普通员工",
        is_published=False,
        review_status="pending",
    )
    db_session.add(art)

    plugin = db_session.query(Plugin).filter(Plugin.name == "@rgone/test-lc").first()
    if not plugin:
        plugin = Plugin(
            name="@rgone/test-lc",
            display_name="生命周期测试插件",
            author_emp_no="900001",
            author_name="普通员工",
            status="pending",
        )
        db_session.add(plugin)
        db_session.flush()
    pv = PluginVersion(
        plugin_id=plugin.id,
        version="1.0.0",
        has_lifecycle_scripts=True,
        review_status="pending",
        submit_source="employee",
    )
    db_session.add(pv)
    db_session.commit()

    hdr_emp = {"Authorization": f"Bearer {_make_emp_jwt('900001')}"}
    hdr_auditor = {"Authorization": f"Bearer {_make_admin_jwt('900002', 'auditor')}"}
    hdr_operator = {"Authorization": f"Bearer {_make_admin_jwt('900003', 'operator')}"}
    hdr_super = {"Authorization": f"Bearer {_make_admin_jwt('900004', 'super_admin')}"}
    hdr_disabled_emp_admin = {"Authorization": f"Bearer {_make_admin_jwt('900005', 'super_admin')}"}
    hdr_break_glass = {"Authorization": f"Bearer {_make_admin_jwt(settings.INIT_ADMIN_USERNAME, 'super_admin')}"}

    # 1. 已停用员工绑定的超管 JWT 在三处鉴权全部失效
    assert client.get("/api/v1/admin/overview", headers=hdr_disabled_emp_admin).status_code == 401
    intro_disabled = client.post(
        "/api/v1/auth/internal/introspect",
        json={"token": _make_admin_jwt("900005", "super_admin")},
        headers={"X-Internal-Secret": "test-internal-secret-123"},
    )
    assert intro_disabled.status_code == 200
    assert intro_disabled.json()["active"] is False
    assert (
        resolve_viewer(
            HTTPAuthorizationCredentials(scheme="Bearer", credentials=_make_admin_jwt("900005", "super_admin")),
            db_session,
        )
        is None
    )

    # 2. internal_introspect：auditor 仅授予 hub:audit，绝不授予 hub:admin；operator/super_admin 正常
    intro_aud = client.post(
        "/api/v1/auth/internal/introspect",
        json={"token": _make_admin_jwt("900002", "auditor")},
        headers={"X-Internal-Secret": "test-internal-secret-123"},
    ).json()
    assert intro_aud["active"] is True
    assert intro_aud["hub_admin"] is False
    assert intro_aud["scopes"] == ["hub:audit"]
    assert intro_aud["role"] == "auditor"

    intro_op = client.post(
        "/api/v1/auth/internal/introspect",
        json={"token": _make_admin_jwt("900003", "operator")},
        headers={"X-Internal-Secret": "test-internal-secret-123"},
    ).json()
    assert intro_op["active"] is True
    assert intro_op["hub_admin"] is True
    assert "hub:admin" in intro_op["scopes"]

    # 3. 系统设置：仅 super_admin 可访问，绝不泄明文，空串保留原密文，test-gateway 空串回退库内密钥
    assert client.get("/api/v1/admin/settings", headers=hdr_emp).status_code == 403
    assert client.get("/api/v1/admin/settings", headers=hdr_auditor).status_code == 403
    assert client.get("/api/v1/admin/settings", headers=hdr_operator).status_code == 403
    get_s = client.get("/api/v1/admin/settings", headers=hdr_super)
    assert get_s.status_code == 200
    s_data = get_s.json()["data"]
    assert s_data["new_api_access_token"] == ""
    assert s_data["new_api_access_token_configured"] is True
    assert real_secret not in json.dumps(s_data)
    assert "****9876" in s_data["new_api_access_token_masked"]

    assert client.put("/api/v1/admin/settings", json={"default_provider_name": "X"}, headers=hdr_operator).status_code == 403
    assert client.put("/api/v1/admin/settings", json={"default_provider_name": "X"}, headers=hdr_auditor).status_code == 403
    upd_s = client.put(
        "/api/v1/admin/settings",
        json={"new_api_access_token": "", "default_provider_name": "新平台名称"},
        headers=hdr_super,
    )
    assert upd_s.status_code == 200
    db_session.refresh(s)
    assert decrypt_secret(s.value) == real_secret

    # test-gateway：operator/auditor 403；super_admin 空串回退库内真实密文
    assert client.post("/api/v1/admin/test-gateway", json={"access_token": ""}, headers=hdr_operator).status_code == 403
    assert client.post("/api/v1/admin/test-gateway", json={"access_token": ""}, headers=hdr_auditor).status_code == 403
    captured_token = {}

    async def _fake_test(self):
        captured_token["val"] = self.access_token
        return {"success": True, "message": "ok"}

    with patch("backend.app.api.v1.admin.NewApiClient.test_connection", new=_fake_test):
        tg_resp = client.post("/api/v1/admin/test-gateway", json={"access_token": ""}, headers=hdr_super)
    assert tg_resp.status_code == 200
    assert captured_token["val"] == real_secret

    # 4. Token 强重置：仅 super_admin（含应急 admin）
    assert client.post(f"/api/v1/admin/tokens/{tok.id}/reset", headers=hdr_emp).status_code == 403
    assert client.post(f"/api/v1/admin/tokens/{tok.id}/reset", headers=hdr_auditor).status_code == 403
    assert client.post(f"/api/v1/admin/tokens/{tok.id}/reset", headers=hdr_operator).status_code == 403
    reset_ok = client.post(f"/api/v1/admin/tokens/{tok.id}/reset", headers=hdr_break_glass)
    assert reset_ok.status_code == 200

    # 5. 插件放行生命周期脚本：operator / auditor 被拒
    assert client.post(
        f"/api/v1/admin/plugins/versions/{pv.id}/approve",
        json={"allow_lifecycle_scripts": True, "comment": "try"},
        headers=hdr_operator,
    ).status_code == 403
    assert client.post(
        f"/api/v1/admin/plugins/versions/{pv.id}/approve",
        json={"allow_lifecycle_scripts": True, "comment": "try"},
        headers=hdr_auditor,
    ).status_code == 403

    # 6. 文章审核：auditor 403；operator 成功并记录 reviewed_by + 审计
    assert client.post(
        f"/api/v1/admin/articles/{art.id}/review",
        json={"action": "approve", "comment": "no"},
        headers=hdr_auditor,
    ).status_code == 403
    rev_ok = client.post(
        f"/api/v1/admin/articles/{art.id}/review",
        json={"action": "approve", "comment": "ok"},
        headers=hdr_operator,
    )
    assert rev_ok.status_code == 200
    assert rev_ok.json()["reviewed_by"] == "900003"

    # 7. 员工后台授权：仅 super_admin 可操作，且不能撤销最后一个活跃 super_admin
    assert client.put(
        f"/api/v1/admin/employees/{emp_target.id}/admin-role",
        json={"role": "operator"},
        headers=hdr_operator,
    ).status_code == 403
    assert client.put(
        f"/api/v1/admin/employees/{emp_target.id}/admin-role",
        json={"role": "operator"},
        headers=hdr_auditor,
    ).status_code == 403
    grant_ok = client.put(
        f"/api/v1/admin/employees/{emp_target.id}/admin-role",
        json={"role": "auditor"},
        headers=hdr_super,
    )
    assert grant_ok.status_code == 200
    assert grant_ok.json()["admin_role"] == "auditor"

    # 临时停用本地应急 admin 和超管甲以外所有 super_admin，验证无法降级最后一个 super_admin
    local_adm = db_session.query(AdminUser).filter(AdminUser.username == settings.INIT_ADMIN_USERNAME).first()
    local_adm.is_active = False
    db_session.commit()
    emp_super = db_session.query(Employee).filter(Employee.emp_no == "900004").first()
    last_deny = client.put(
        f"/api/v1/admin/employees/{emp_super.id}/admin-role",
        json={"role": "operator"},
        headers=hdr_super,
    )
    assert last_deny.status_code == 400
    local_adm.is_active = True
    db_session.commit()

    # 8. MCP 通知回调镜像 reviewer_ip 落库
    notify_resp = client.post(
        "/api/v1/internal/mcp-notify",
        json={
            "event": "permission_reviewed",
            "request_id": "req-audit-1",
            "user_id": "900001",
            "service_id": "svc-1",
            "service_name": "测试服务",
            "tool_names": ["tool_a"],
            "status": "approved",
            "reviewer": "900003",
            "reviewer_ip": "10.99.88.77",
            "comment": "同意",
        },
        headers={"X-Internal-Api-Key": "test-notify-key-123"},
    )
    assert notify_resp.status_code == 200
    mcp_audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.request_id == "req-audit-1", AuditLog.action == "mcp.permission.approve")
        .first()
    )
    assert mcp_audit is not None
    assert mcp_audit.actor_id == "900003"
    assert mcp_audit.actor_name == "运维审批员"
    assert mcp_audit.actor_role == "operator"
    assert mcp_audit.ip == "10.99.88.77"

    # 9. 审计日志查询与 CSV 导出（防公式注入）：仅 super_admin / auditor 允许
    assert client.get("/api/v1/admin/audit-logs", headers=hdr_emp).status_code == 403
    assert client.get("/api/v1/admin/audit-logs", headers=hdr_operator).status_code == 403
    assert client.get("/api/v1/admin/audit-logs/export", headers=hdr_operator).status_code == 403

    # 写入一条带公式注入前缀的日志
    AuditService.record(
        db_session,
        actor_type="admin",
        actor_id="=cmd|' /C calc'!A0",
        action="test.csv_formula",
        category="security",
        result="success",
        error_reason="+SUM(1,1)",
    )
    db_session.commit()

    aud_list = client.get("/api/v1/admin/audit-logs?action=test.csv_formula", headers=hdr_auditor)
    assert aud_list.status_code == 200
    assert aud_list.json()["total"] >= 1

    export_resp = client.get("/api/v1/admin/audit-logs/export?action=test.csv_formula", headers=hdr_auditor)
    assert export_resp.status_code == 200
    csv_text = export_resp.content.decode("utf-8")
    assert csv_text.startswith("\ufeff")
    assert "'=cmd" in csv_text
    assert "'+SUM(1,1)" in csv_text
    assert csv_safe_cell("@evil") == "'@evil"

    # 10. ADMIN_BOOTSTRAP_EMP_NOS 兜底
    monkeypatch.setattr(settings, "ADMIN_BOOTSTRAP_EMP_NOS", "900001")
    ensure_bootstrap_admins(db_session, emp_no_only="900001")
    db_session.commit()
    booted = db_session.query(AdminUser).filter(AdminUser.emp_no == "900001").first()
    assert booted is not None
    assert booted.role == "super_admin"
    assert booted.is_active is True


def test_last_super_admin_guard_when_password_login_disabled(client, db_session, monkeypatch):
    """关闭密码登录后，本地应急 admin 不计入活跃超管，防止误撤销最后一个工号超管。"""
    _seed_rbac_actors(db_session)
    # 只保留 900004 一个绑定工号的 super_admin + 本地应急 admin
    for row in db_session.query(AdminUser).filter(AdminUser.emp_no.isnot(None)).all():
        if row.emp_no != "900004":
            row.role = "operator"
    db_session.commit()

    monkeypatch.setattr(settings, "ADMIN_PASSWORD_LOGIN_ENABLED", False)
    hdr_super = {"Authorization": f"Bearer {_make_admin_jwt('900004', 'super_admin')}"}
    emp_super = db_session.query(Employee).filter(Employee.emp_no == "900004").first()

    resp = client.put(
        f"/api/v1/admin/employees/{emp_super.id}/admin-role",
        json={"role": "operator"},
        headers=hdr_super,
    )
    assert resp.status_code == 400
    assert "最后一个" in resp.json()["detail"]


def test_employee_analytics_endpoint_and_auditor_readonly(client, db_session):
    """单员工 Token 全景统计接口：三类角色只读可访问、连续日期补齐与模型占比聚合正确。"""
    _seed_rbac_actors(db_session)
    now_ts = int(datetime.utcnow().timestamp())
    db_session.query(UsageLogCache).filter(UsageLogCache.new_api_log_id.in_([990001, 990002])).delete(synchronize_session=False)
    db_session.add_all(
        [
            UsageLogCache(
                new_api_log_id=990001,
                token_name="tk-900001",
                emp_no="900001",
                model_name="DeepSeek-V4-Flash",
                prompt_tokens=600,
                completion_tokens=400,
                quota=10,
                use_time=200,
                is_stream=True,
                created_at=now_ts - 60,
            ),
            UsageLogCache(
                new_api_log_id=990002,
                token_name="tk-900001",
                emp_no="900001",
                model_name="Qwen-Max",
                prompt_tokens=300,
                completion_tokens=200,
                quota=5,
                use_time=400,
                is_stream=False,
                created_at=now_ts - 86400,
            ),
        ]
    )
    db_session.commit()

    hdr_emp = {"Authorization": f"Bearer {_make_emp_jwt('900001')}"}
    hdr_auditor = {"Authorization": f"Bearer {_make_admin_jwt('900002', 'auditor')}"}
    hdr_operator = {"Authorization": f"Bearer {_make_admin_jwt('900003', 'operator')}"}
    hdr_super = {"Authorization": f"Bearer {_make_admin_jwt('900004', 'super_admin')}"}

    assert client.get("/api/v1/admin/employees/900001/analytics?range=7d", headers=hdr_emp).status_code == 403
    assert client.get("/api/v1/admin/employees/900001/analytics?range=7d", headers=hdr_operator).status_code == 200
    assert client.get("/api/v1/admin/employees/900001/analytics?range=7d", headers=hdr_super).status_code == 200

    res = client.get("/api/v1/admin/employees/900001/analytics?range=7d", headers=hdr_auditor)
    assert res.status_code == 200
    data = res.json()["data"]
    assert data["range"] == "7d"
    assert data["employee"]["emp_no"] == "900001"
    assert data["employee"]["name"] == "普通员工"
    assert data["summary"]["total_tokens"] == 1500
    assert data["summary"]["prompt_tokens"] == 900
    assert data["summary"]["completion_tokens"] == 600
    assert data["summary"]["request_count"] == 2
    assert data["summary"]["avg_latency_ms"] == 300.0
    assert len(data["daily_trend"]) == 7
    assert data["model_breakdown"][0]["model_name"] == "DeepSeek-V4-Flash"
    assert data["model_breakdown"][0]["share_pct"] == 66.7
    assert data["model_breakdown"][1]["model_name"] == "Qwen-Max"
    assert data["model_breakdown"][1]["share_pct"] == 33.3


def test_employees_filter_by_admin_role(client, db_session):
    """员工列表按 admin_role 筛选：all / any_admin / super_admin / operator / auditor / none。"""
    _seed_rbac_actors(db_session)
    # 清理前一用例 ADMIN_BOOTSTRAP_EMP_NOS 对 900001 留下的超管记录
    leftover = db_session.query(AdminUser).filter(AdminUser.emp_no == "900001").first()
    if leftover:
        leftover.is_active = False
        db_session.commit()
    hdr_super = {"Authorization": f"Bearer {_make_admin_jwt('900004', 'super_admin')}"}

    def _emp_nos(role_param: str) -> set[str]:
        r = client.get(f"/api/v1/admin/employees?page=1&page_size=100&admin_role={role_param}", headers=hdr_super)
        assert r.status_code == 200
        return {item["emp_no"] for item in r.json()["items"]}

    all_set = _emp_nos("all")
    any_admin_set = _emp_nos("any_admin")
    super_set = _emp_nos("super_admin")
    op_set = _emp_nos("operator")
    aud_set = _emp_nos("auditor")
    none_set = _emp_nos("none")

    assert {"900002", "900003", "900004"}.issubset(any_admin_set)
    assert "900001" not in any_admin_set
    assert "900004" in super_set
    assert "900003" in op_set
    assert "900002" in aud_set
    assert "900001" in none_set
    assert "900004" not in none_set
    assert any_admin_set.isdisjoint(none_set)
    assert any_admin_set.issubset(all_set)


def test_admin_shares_list_sort_revoke_restore_and_audit(client, db_session):
    """全行短链治理接口：列表/筛选/排序、auditor 只读、强制下架与恢复同事务写审计。"""
    from backend.app.models.shared_snapshot import SharedSnapshot

    _seed_rbac_actors(db_session)
    db_session.query(SharedSnapshot).filter(SharedSnapshot.short_code.in_(["sh_t1", "sh_t2"])).delete(synchronize_session=False)
    s1 = SharedSnapshot(
        short_code="sh_t1",
        emp_no="900001",
        emp_name="普通员工",
        department="金融科技部",
        title="高浏览报告",
        description="desc1",
        payload_json="{}",
        access_scope="intranet",
        view_count=50,
        like_count=2,
        is_revoked=False,
    )
    s2 = SharedSnapshot(
        short_code="sh_t2",
        emp_no="900003",
        emp_name="运维审批员",
        department="金融科技部",
        title="高点赞报告",
        description="desc2",
        payload_json="{}",
        access_scope="login",
        view_count=10,
        like_count=99,
        is_revoked=False,
    )
    db_session.add_all([s1, s2])
    db_session.commit()
    db_session.refresh(s1)
    db_session.refresh(s2)

    hdr_emp = {"Authorization": f"Bearer {_make_emp_jwt('900001')}"}
    hdr_auditor = {"Authorization": f"Bearer {_make_admin_jwt('900002', 'auditor')}"}
    hdr_operator = {"Authorization": f"Bearer {_make_admin_jwt('900003', 'operator')}"}

    # 1. 列表与排序（auditor 只读可查；employee 403）
    assert client.get("/api/v1/admin/shares", headers=hdr_emp).status_code == 403
    r_views = client.get("/api/v1/admin/shares?sort_by=views&keyword=sh_t", headers=hdr_auditor)
    assert r_views.status_code == 200
    body_v = r_views.json()
    assert body_v["summary"]["total_count"] >= 2
    assert body_v["items"][0]["short_code"] == "sh_t1"

    r_likes = client.get("/api/v1/admin/shares?sort_by=likes&keyword=sh_t", headers=hdr_auditor)
    assert r_likes.json()["items"][0]["short_code"] == "sh_t2"

    r_scope = client.get("/api/v1/admin/shares?access_scope=login&keyword=sh_t", headers=hdr_auditor)
    assert {x["short_code"] for x in r_scope.json()["items"]} == {"sh_t2"}

    # 2. 强制下架：auditor 403，operator 成功并写审计
    assert client.post(f"/api/v1/admin/shares/{s1.id}/revoke", json={"reason": "x"}, headers=hdr_auditor).status_code == 403
    rev_res = client.post(f"/api/v1/admin/shares/{s1.id}/revoke", json={"reason": "合规下架"}, headers=hdr_operator)
    assert rev_res.status_code == 200
    assert rev_res.json()["item"]["is_revoked"] is True

    rev_audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "share.force_revoke", AuditLog.target_id == str(s1.id))
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert rev_audit is not None
    assert "合规下架" in rev_audit.detail_json

    # 3. 恢复上架并写审计
    res_res = client.post(f"/api/v1/admin/shares/{s1.id}/restore", headers=hdr_operator)
    assert res_res.status_code == 200
    assert res_res.json()["item"]["is_revoked"] is False
    res_audit = (
        db_session.query(AuditLog)
        .filter(AuditLog.action == "share.restore", AuditLog.target_id == str(s1.id))
        .order_by(AuditLog.id.desc())
        .first()
    )
    assert res_audit is not None
