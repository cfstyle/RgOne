from __future__ import annotations
import sys
from datetime import datetime, timezone
from pathlib import Path
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.app.core.config import settings
from backend.app.core.datetime_utils import to_utc_iso
from backend.app.core.security import create_access_token, encrypt_secret
from backend.app.models.employee import Employee
from backend.app.models.log_cache import UsageLogCache
from backend.app.models.token import UserToken
from backend.app.services.log_sync import LogSyncService
from backend.app.services.new_api_client import new_api_client


def test_to_utc_iso_serialization():
    naive_dt = datetime(2026, 12, 9, 6, 40, 0)
    assert to_utc_iso(naive_dt) == "2026-12-09T06:40:00Z"
    assert to_utc_iso(None) is None
    aware_dt = datetime(2026, 12, 9, 14, 40, 0, tzinfo=timezone.utc)
    assert to_utc_iso(aware_dt) == "2026-12-09T14:40:00Z"


def test_department_usage_ranking_active_and_total_employees(db_session):
    """验证部门排行正确区分活跃人数(active_employees)与部门总人数(total_employees)"""
    dept_a = "__test_dept_rd__"
    dept_b = "__test_dept_risk__"
    test_emp_nos = ["__T_E101", "__T_E102", "__T_E201", "__T_E202"]
    try:
        db_session.query(UsageLogCache).filter(UsageLogCache.emp_no.in_(test_emp_nos)).delete(synchronize_session=False)
        db_session.query(Employee).filter(Employee.emp_no.in_(test_emp_nos)).delete(synchronize_session=False)

        # 部门 A：2 人在职，仅 1 人有调用
        db_session.add_all([
            Employee(emp_no="__T_E101", name="张三", department=dept_a, is_active=True),
            Employee(emp_no="__T_E102", name="李四", department=dept_a, is_active=True),
            # 部门 B：2 人在职，0 人有调用
            Employee(emp_no="__T_E201", name="王五", department=dept_b, is_active=True),
            Employee(emp_no="__T_E202", name="赵六", department=dept_b, is_active=True),
        ])
        db_session.add(
            UsageLogCache(
                new_api_log_id=880001,
                token_name="EMP___T_E101_张三",
                emp_no="__T_E101",
                model_name="DeepSeek-V4",
                prompt_tokens=100,
                completion_tokens=200,
                quota=300,
                use_time=3,
                is_stream=True,
                created_at=1700000000,
            )
        )
        db_session.commit()

        ranking = LogSyncService.get_department_usage_ranking(db_session)
        by_dept = {r["department"]: r for r in ranking}

        assert by_dept[dept_a]["active_employees"] == 1
        assert by_dept[dept_a]["total_employees"] == 2
        assert by_dept[dept_a]["total_tokens"] == 300

        assert by_dept[dept_b]["active_employees"] == 0
        assert by_dept[dept_b]["total_employees"] == 2
        assert by_dept[dept_b]["total_tokens"] == 0
    finally:
        db_session.query(UsageLogCache).filter(UsageLogCache.emp_no.in_(test_emp_nos)).delete(synchronize_session=False)
        db_session.query(Employee).filter(Employee.emp_no.in_(test_emp_nos)).delete(synchronize_session=False)
        db_session.commit()


def test_admin_token_quota_update_and_reset_preserves_quota(client: TestClient, db_session):
    """验证管理员配置 Token 限额（含网关失败回滚、自定义限额、重置保留额度及 UTC Z 时间）"""
    test_emp_no = "__T_E301"
    try:
        db_session.query(UserToken).filter(UserToken.emp_no == test_emp_no).delete(synchronize_session=False)
        db_session.query(Employee).filter(Employee.emp_no == test_emp_no).delete(synchronize_session=False)

        emp = Employee(emp_no=test_emp_no, name="陈测试", department="金融科技部", is_active=True)
        db_session.add(emp)
        db_session.flush()

        tok = UserToken(
            emp_no=test_emp_no,
            new_api_token_id=777,
            token_name="EMP___T_E301_陈测试",
            api_key_encrypted=encrypt_secret("sk-rgone-test-777"),
            status="active",
            unlimited_quota=True,
            token_quota=None,
        )
        db_session.add(tok)
        db_session.commit()
        db_session.refresh(tok)

        adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
        headers = {"Authorization": f"Bearer {adm_token}"}

        # 1. 列表接口返回额度字段与带 Z 后缀时间
        r_list = client.get(f"/api/v1/admin/tokens?keyword={test_emp_no}", headers=headers)
        assert r_list.status_code == 200
        item = r_list.json()["items"][0]
        assert item["unlimited_quota"] is True
        assert item["token_quota"] is None
        assert item["created_at"].endswith("Z")

        # 2. 参数校验：unlimited_quota=False 且 token_quota < 0 返回 400
        r_bad = client.put(
            f"/api/v1/admin/tokens/{tok.id}/quota",
            json={"unlimited_quota": False, "token_quota": -1},
            headers=headers,
        )
        assert r_bad.status_code == 400

        # 3. 网关失败返回 502 且不改本地数据库
        new_api_client._mock_fail_quota = True
        try:
            r_fail = client.put(
                f"/api/v1/admin/tokens/{tok.id}/quota",
                json={"unlimited_quota": False, "token_quota": 50_000_000},
                headers=headers,
            )
            assert r_fail.status_code == 502
        finally:
            new_api_client._mock_fail_quota = False

        db_session.refresh(tok)
        assert tok.unlimited_quota is True
        assert tok.token_quota is None

        # 4. 正常更新为有限额度 5000万
        r_ok = client.put(
            f"/api/v1/admin/tokens/{tok.id}/quota",
            json={"unlimited_quota": False, "token_quota": 50_000_000},
            headers=headers,
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["unlimited_quota"] is False
        assert r_ok.json()["token_quota"] == 50_000_000

        # 5. 强制重置 Key 后，新签发的网关 Token 保留并同步了原有限额度
        r_reset = client.post(f"/api/v1/admin/tokens/{tok.id}/reset", headers=headers)
        assert r_reset.status_code == 200
        db_session.refresh(tok)
        assert tok.unlimited_quota is False
        assert tok.token_quota == 50_000_000
        mock_gw_token = new_api_client._mock_tokens.get(tok.new_api_token_id)
        assert mock_gw_token is not None
        assert mock_gw_token["unlimited_quota"] is False
        assert mock_gw_token["remain_quota"] == 50_000_000
    finally:
        db_session.query(UserToken).filter(UserToken.emp_no == test_emp_no).delete(synchronize_session=False)
        db_session.query(Employee).filter(Employee.emp_no == test_emp_no).delete(synchronize_session=False)
        db_session.commit()


def test_internal_mcp_notify_and_reviewers_setting(client: TestClient, db_session, monkeypatch):
    """验证 /api/v1/internal/mcp-notify 鉴权、审批人配置与小秘书推送"""
    from backend.app.models.setting import SystemSetting
    from backend.app.services.xiaomishu_service import XiaomishuService

    test_emp_no = "__T_E401"
    sent_calls = []

    async def fake_notify_users(db, recipients, lines):
        sent_calls.append((list(recipients), list(lines)))

    monkeypatch.setattr(XiaomishuService, "notify_users", fake_notify_users)

    try:
        db_session.query(Employee).filter(Employee.emp_no == test_emp_no).delete(synchronize_session=False)
        db_session.add(Employee(emp_no=test_emp_no, name="林小明", department="资金交易部", is_active=True))
        db_session.commit()

        # 1. 未配置密钥返回 503
        monkeypatch.setattr(settings, "RGONE_NOTIFY_API_KEY", "")
        monkeypatch.setattr(settings, "HUB_ADMIN_API_KEY", "")
        monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "")
        r_503 = client.post(
            "/api/v1/internal/mcp-notify",
            json={"event": "permission_requested", "user_id": test_emp_no},
        )
        assert r_503.status_code == 503

        # 1.5 使用 CAPABILITY_HUB_INTERNAL_SECRET 也可通过校验
        monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "shared-hub-secret-2026")
        r_shared = client.post(
            "/api/v1/internal/mcp-notify",
            headers={"X-Internal-Api-Key": "shared-hub-secret-2026"},
            json={
                "event": "permission_requested",
                "user_id": test_emp_no,
                "service_name": "共享密钥测试服务",
                "tool_names": ["ping"],
            },
        )
        assert r_shared.status_code == 200
        sent_calls.clear()

        # 2. 密钥错误返回 403
        monkeypatch.setattr(settings, "RGONE_NOTIFY_API_KEY", "secret-notify-2026")
        r_403 = client.post(
            "/api/v1/internal/mcp-notify",
            headers={"X-Internal-Api-Key": "wrong-key"},
            json={"event": "permission_requested", "user_id": test_emp_no},
        )
        assert r_403.status_code == 403

        # 3. permission_requested 默认推送给 06700956, 06701005
        r_req = client.post(
            "/api/v1/internal/mcp-notify",
            headers={"X-Internal-Api-Key": "secret-notify-2026"},
            json={
                "event": "permission_requested",
                "user_id": test_emp_no,
                "service_name": "同业查询服务",
                "tool_names": ["query_bond"],
                "reason": "日常投研使用",
            },
        )
        assert r_req.status_code == 200
        assert r_req.json()["notified"] == ["06700956", "06701005"]
        assert len(sent_calls) == 1
        recipients, lines = sent_calls[0]
        assert recipients == ["06700956", "06701005"]
        joined = "\n".join(lines)
        assert "林小明" in joined
        assert "资金交易部" in joined
        assert "query_bond" in joined

        # 4. 管理员更新 mcp_permission_reviewers 配置后生效
        adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
        r_set = client.put(
            "/api/v1/admin/settings",
            headers={"Authorization": f"Bearer {adm_token}"},
            json={"mcp_permission_reviewers": "06709999"},
        )
        assert r_set.status_code == 200

        r_req2 = client.post(
            "/api/v1/internal/mcp-notify",
            headers={"X-Internal-Api-Key": "secret-notify-2026"},
            json={
                "event": "permission_requested",
                "user_id": test_emp_no,
                "service_id": "svc-1",
                "tool_names": ["t1"],
            },
        )
        assert r_req2.status_code == 200
        assert r_req2.json()["notified"] == ["06709999"]

        # 5. permission_reviewed 推送给申请人本人
        r_rev = client.post(
            "/api/v1/internal/mcp-notify",
            headers={"X-Internal-Api-Key": "secret-notify-2026"},
            json={
                "event": "permission_reviewed",
                "user_id": test_emp_no,
                "service_name": "同业查询服务",
                "tool_names": ["query_bond"],
                "status": "approved",
                "reviewer": "admin",
                "comment": "同意开通",
            },
        )
        assert r_rev.status_code == 200
        assert r_rev.json()["notified"] == [test_emp_no]
        assert "已通过" in "\n".join(sent_calls[-1][1])

        # 6. 兼容 hub-core 实际单数/别名字段 (tool_id / tool_name / review_comment)
        r_hub_req = client.post(
            "/api/v1/internal/mcp-notify",
            headers={"X-Internal-Api-Key": "secret-notify-2026"},
            json={
                "event": "permission_requested",
                "user_id": test_emp_no,
                "service_id": "svc-hub",
                "tool_name": "query_rate,calc_yield",
                "reason": "跨仓联调申请",
            },
        )
        assert r_hub_req.status_code == 200
        assert "query_rate、calc_yield" in "\n".join(sent_calls[-1][1])

        r_hub_rev = client.post(
            "/api/v1/internal/mcp-notify",
            headers={"X-Internal-Api-Key": "secret-notify-2026"},
            json={
                "event": "permission_reviewed",
                "user_id": test_emp_no,
                "service_id": "svc-hub",
                "tool_id": "tool-101",
                "status": "rejected",
                "reviewer": "admin",
                "review_comment": "权限范围过大",
            },
        )
        assert r_hub_rev.status_code == 200
        rev_msg = "\n".join(sent_calls[-1][1])
        assert "已驳回" in rev_msg
        assert "tool-101" in rev_msg
        assert "权限范围过大" in rev_msg
    finally:
        db_session.query(Employee).filter(Employee.emp_no == test_emp_no).delete(synchronize_session=False)
        rec = db_session.query(SystemSetting).filter(SystemSetting.key == "mcp_permission_reviewers").first()
        if rec:
            rec.value = "06700956,06701005"
        db_session.commit()
