from __future__ import annotations
import sys
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

import httpx
from fastapi.testclient import TestClient

from backend.app.core.config import settings
from backend.app.core.security import create_access_token
from backend.app.models.employee import Employee


def _reset_test_employees(db_session):
    db_session.query(Employee).filter(
        Employee.emp_no.in_(["M9001", "M9002", "M9003", "M9004", "M9005", "M9006"])
    ).delete(synchronize_session=False)
    db_session.add_all([
        Employee(emp_no="M9001", name="张伟", department="金融科技测试部", is_active=True),
        Employee(emp_no="M9002", name="李娜", department="金融科技测试部", is_active=True),
        Employee(emp_no="M9003", name="王芳", department="金融科技测试部", is_active=True),
        Employee(emp_no="M9004", name="赵强", department="风险管理测试部", is_active=True),
        Employee(emp_no="M9005", name="陈离职", department="风险管理测试部", is_active=False),
        Employee(emp_no="M9006", name="周未活跃", department="零活跃测试部", is_active=True),
    ])
    db_session.commit()


def test_mcp_department_ranking_aggregation_adoption_and_unmatched(
    client: TestClient, db_session, monkeypatch
):
    """验证部门聚合、在职人数口径、渗透率计算、未匹配系统账号归类、透传 Authorization"""
    _reset_test_employees(db_session)

    adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
    adm_headers = {"Authorization": f"Bearer {adm_token}"}

    # 1. 未登录 / 员工 Token 拒绝访问
    assert client.get("/api/v1/admin/mcp/department-ranking").status_code in (401, 403)
    emp_token = create_access_token({
        "sub": "M9001",
        "name": "张伟",
        "department": "金融科技测试部",
        "role": "employee",
    })
    assert client.get(
        "/api/v1/admin/mcp/department-ranking",
        headers={"Authorization": f"Bearer {emp_token}"},
    ).status_code in (401, 403)

    # 2. 非法 range 参数校验
    assert client.get("/api/v1/admin/mcp/department-ranking?range=365d", headers=adm_headers).status_code == 422

    # 3. 模拟 Hub /api/v1/stats/users-usage 返回数据并捕获请求头/参数/超时配置
    captured = {}

    class DummyAsyncClient:
        def __init__(self, *args, **kwargs):
            captured["timeout"] = kwargs.get("timeout")
            captured["trust_env"] = kwargs.get("trust_env")

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url, params=None, headers=None):
            captured["url"] = str(url)
            captured["params"] = dict(params or {})
            captured["headers"] = dict(headers or {})
            return httpx.Response(
                status_code=200,
                json={
                    "range": "90d",
                    "start_at": "2026-09-22T00:00:00+08:00",
                    "end_at": "2026-12-21T23:59:59+08:00",
                    "users": [
                        {
                            "user_id": "M9002",
                            "total_calls": 40,
                            "success_calls": 38,
                            "failed_calls": 2,
                            "rejected_calls": 1,
                            "distinct_tools": 5,
                            "last_called_at": "2026-12-21T10:00:00+08:00",
                        },
                        {
                            "user_id": "M9001",
                            "total_calls": 60,
                            "success_calls": 54,
                            "failed_calls": 6,
                            "rejected_calls": 2,
                            "distinct_tools": 8,
                            "last_called_at": "2026-12-21T12:00:00+08:00",
                        },
                        {
                            "user_id": "M9004",
                            "total_calls": 25,
                            "success_calls": 25,
                            "failed_calls": 0,
                            "rejected_calls": 0,
                            "distinct_tools": 3,
                            "last_called_at": "2026-12-20T09:00:00+08:00",
                        },
                        {
                            # 离职员工仍有历史调用：归入原部门，但不计入在职总数
                            "user_id": "M9005",
                            "total_calls": 5,
                            "success_calls": 4,
                            "failed_calls": 1,
                            "rejected_calls": 0,
                            "distinct_tools": 1,
                            "last_called_at": "2026-12-01T08:00:00+08:00",
                        },
                        {
                            "user_id": "sys_bot_01",
                            "total_calls": 15,
                            "success_calls": 12,
                            "failed_calls": 3,
                            "rejected_calls": 1,
                            "distinct_tools": 2,
                            "last_called_at": "2026-12-21T11:00:00+08:00",
                        },
                        {
                            "user_id": "cron_job_02",
                            "total_calls": 5,
                            "success_calls": 5,
                            "failed_calls": 0,
                            "rejected_calls": 0,
                            "distinct_tools": 1,
                            "last_called_at": "2026-12-21T07:00:00+08:00",
                        },
                    ],
                },
            )

    monkeypatch.setattr(settings, "CAPABILITY_HUB_BASE_URL", "http://mock-hub.internal:8080/")
    monkeypatch.setattr(httpx, "AsyncClient", DummyAsyncClient)

    resp = client.get("/api/v1/admin/mcp/department-ranking?range=90d", headers=adm_headers)
    assert resp.status_code == 200, resp.text
    assert captured["url"] == "http://mock-hub.internal:8080/api/v1/stats/users-usage"
    assert captured["params"] == {"range": "90d"}
    assert captured["headers"].get("Authorization") == f"Bearer {adm_token}"
    assert captured["timeout"] == 8.0
    assert captured["trust_env"] is False

    body = resp.json()
    assert body["success"] is True
    data = body["data"]
    assert data["range"] == "90d"

    depts = {d["department"]: d for d in data["departments"]}
    # 按 total_calls 降序校验
    ordered_calls = [d["total_calls"] for d in data["departments"]]
    assert ordered_calls == sorted(ordered_calls, reverse=True)

    # 金融科技测试部：3 在职，2 活跃（M9001=60, M9002=40）
    ft = depts["金融科技测试部"]
    assert ft["total_calls"] == 100
    assert ft["success_calls"] == 92
    assert ft["failed_calls"] == 8
    assert ft["rejected_calls"] == 3
    assert ft["success_rate"] == 92.0
    assert ft["active_users"] == 2
    assert ft["total_employees"] == 3
    assert ft["adoption_rate"] == 66.7
    assert ft["avg_calls_per_user"] == 50.0
    assert [u["emp_no"] for u in ft["users"]] == ["M9001", "M9002"]
    assert ft["users"][0]["name"] == "张伟"
    assert ft["users"][0]["distinct_tools"] == 8

    # 风险管理测试部：1 在职（M9005 已离职不计入 total_employees），2 条活跃用户记录
    rm = depts["风险管理测试部"]
    assert rm["total_calls"] == 30
    assert rm["success_calls"] == 29
    assert rm["failed_calls"] == 1
    assert rm["total_employees"] == 1
    assert rm["active_users"] == 2
    assert rm["adoption_rate"] == 200.0
    assert rm["avg_calls_per_user"] == 15.0
    assert [u["emp_no"] for u in rm["users"]] == ["M9004", "M9005"]

    # 未匹配白名单系统账号归入「其他 / 系统账号」，total_employees=0, adoption_rate=None
    other = depts["其他 / 系统账号"]
    assert other["total_calls"] == 20
    assert other["success_calls"] == 17
    assert other["failed_calls"] == 3
    assert other["rejected_calls"] == 1
    assert other["success_rate"] == 85.0
    assert other["active_users"] == 2
    assert other["total_employees"] == 0
    assert other["adoption_rate"] is None
    assert other["avg_calls_per_user"] == 10.0
    assert [u["emp_no"] for u in other["users"]] == ["sys_bot_01", "cron_job_02"]

    # 零活跃部门保留显示 0% 渗透率
    zero_dept = depts["零活跃测试部"]
    assert zero_dept["total_calls"] == 0
    assert zero_dept["active_users"] == 0
    assert zero_dept["total_employees"] == 1
    assert zero_dept["adoption_rate"] == 0.0
    assert zero_dept["avg_calls_per_user"] == 0.0
    assert zero_dept["users"] == []


def test_mcp_department_ranking_hub_unavailable_returns_502(
    client: TestClient, monkeypatch
):
    """验证 Hub 未配置或不可用时优雅返回 502 并携带可读提示"""
    adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
    adm_headers = {"Authorization": f"Bearer {adm_token}"}

    # 1. 未配置 CAPABILITY_HUB_BASE_URL
    monkeypatch.setattr(settings, "CAPABILITY_HUB_BASE_URL", "")
    r_unconf = client.get("/api/v1/admin/mcp/department-ranking?range=30d", headers=adm_headers)
    assert r_unconf.status_code == 502
    assert "CAPABILITY_HUB_BASE_URL" in r_unconf.json()["detail"]

    # 2. Hub 超时
    monkeypatch.setattr(settings, "CAPABILITY_HUB_BASE_URL", "http://mock-hub.internal:8080")

    class TimeoutAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url, params=None, headers=None):
            raise httpx.ReadTimeout("timed out")

    monkeypatch.setattr(httpx, "AsyncClient", TimeoutAsyncClient)
    r_timeout = client.get("/api/v1/admin/mcp/department-ranking?range=7d", headers=adm_headers)
    assert r_timeout.status_code == 502
    assert "超时" in r_timeout.json()["detail"]

    # 3. Hub 返回 503
    class ErrorAsyncClient:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):
            return False

        async def get(self, url, params=None, headers=None):
            return httpx.Response(status_code=503, json={"detail": "Hub 维护中"})

    monkeypatch.setattr(httpx, "AsyncClient", ErrorAsyncClient)
    r_err = client.get("/api/v1/admin/mcp/department-ranking?range=today", headers=adm_headers)
    assert r_err.status_code == 502
    assert "Hub 维护中" in r_err.json()["detail"]
