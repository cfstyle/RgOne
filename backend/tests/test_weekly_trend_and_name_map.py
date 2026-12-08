from __future__ import annotations
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.app.core.config import settings
from backend.app.core.security import create_access_token
from backend.app.models.employee import Employee
from backend.app.models.log_cache import UsageLogCache

SHANGHAI_TZ = timezone(timedelta(hours=8))


def test_admin_weekly_usage_trend_beijing_natural_weeks(client: TestClient, db_session):
    """验证 /admin/usage/weekly-trend 按北京时间自然周聚合（含周一凌晨跨 UTC 边界）与空周补零"""
    db_session.query(UsageLogCache).delete()
    db_session.commit()

    now_bj = datetime.now(SHANGHAI_TZ)
    current_monday = (now_bj - timedelta(days=now_bj.weekday())).replace(
        hour=0, minute=0, second=0, microsecond=0
    )
    prev_monday = current_monday - timedelta(weeks=1)

    # 上周一 01:00 北京时间（对应周日 17:00 UTC），必须归入上一自然周，不能错算到更早一周
    prev_mon_1am_ts = int((prev_monday + timedelta(hours=1)).timestamp())
    curr_mon_1am_ts = int((current_monday + timedelta(hours=1)).timestamp())

    db_session.add_all([
        UsageLogCache(
            new_api_log_id=90001,
            token_name="EMP_06700956_陈飞",
            emp_no="06700956",
            model_name="DeepSeek-V4",
            prompt_tokens=600,
            completion_tokens=400,
            quota=1000,
            use_time=500,
            is_stream=True,
            created_at=prev_mon_1am_ts,
        ),
        UsageLogCache(
            new_api_log_id=90002,
            token_name="EMP_06700956_陈飞",
            emp_no="06700956",
            model_name="DeepSeek-V4",
            prompt_tokens=900,
            completion_tokens=600,
            quota=1500,
            use_time=600,
            is_stream=True,
            created_at=curr_mon_1am_ts,
        ),
    ])
    db_session.commit()

    # 未登录拦截
    r_unauth = client.get("/api/v1/admin/usage/weekly-trend?weeks=8")
    assert r_unauth.status_code in (401, 403)

    adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
    headers = {"Authorization": f"Bearer {adm_token}"}

    # 参数范围校验 (4~52)
    r_bad = client.get("/api/v1/admin/usage/weekly-trend?weeks=2", headers=headers)
    assert r_bad.status_code == 422

    r_ok = client.get("/api/v1/admin/usage/weekly-trend?weeks=8", headers=headers)
    assert r_ok.status_code == 200, r_ok.text
    items = r_ok.json()["data"]
    assert len(items) == 8

    # 前 6 周为空周补零
    assert all(item["total_tokens"] == 0 and item["request_count"] == 0 for item in items[:6])

    prev_week = items[-2]
    curr_week = items[-1]
    assert prev_week["week_start"] == prev_monday.strftime("%Y-%m-%d")
    assert prev_week["total_tokens"] == 1000
    assert prev_week["active_users"] == 1
    assert prev_week["is_current_week"] is False

    assert curr_week["week_start"] == current_monday.strftime("%Y-%m-%d")
    assert curr_week["total_tokens"] == 1500
    assert curr_week["wow_pct"] == 50.0
    assert curr_week["is_current_week"] is True


def test_admin_employees_name_map_includes_inactive_and_requires_admin(client: TestClient, db_session):
    """验证 /admin/employees/name-map 严格管理员鉴权且包含已禁用员工"""
    db_session.query(Employee).filter(Employee.emp_no.in_(["06709001", "06709002"])).delete(synchronize_session=False)
    db_session.add_all([
        Employee(emp_no="06709001", name="在职张三", department="科技部", is_active=True),
        Employee(emp_no="06709002", name="离职李四", department="金融部", is_active=False),
    ])
    db_session.commit()

    r_unauth = client.get("/api/v1/admin/employees/name-map")
    assert r_unauth.status_code in (401, 403)

    emp_token = create_access_token({
        "sub": "06709001",
        "name": "在职张三",
        "department": "科技部",
        "role": "employee",
    })
    r_emp = client.get(
        "/api/v1/admin/employees/name-map",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert r_emp.status_code in (401, 403)

    adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
    r_adm = client.get(
        "/api/v1/admin/employees/name-map",
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert r_adm.status_code == 200, r_adm.text
    mapping = r_adm.json()
    assert mapping["06709001"] == "在职张三"
    assert mapping["06709002"] == "离职李四"
