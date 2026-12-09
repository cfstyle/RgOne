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
