from __future__ import annotations
import asyncio
from datetime import datetime, timedelta, timezone
import io
import shutil
import sys
import tempfile
from pathlib import Path

import httpx
import openpyxl
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.app.core.config import settings
from backend.app.core.security import create_access_token, encrypt_secret
from backend.app.main import _seconds_until_next_bj_time
from backend.app.models.employee import Employee
from backend.app.models.setting import SystemSetting
from backend.app.models.token import UserToken
import backend.app.services.init_db as init_db_mod
from backend.app.services.new_api_client import new_api_client
from backend.app.services.oa_user_sync_service import sync_employees_from_oa


def test_init_database_migrates_employee_org_columns_idempotently(monkeypatch):
    """验证 init_database() 对旧库幂等补齐 dept_code / job_title / seclevel 与索引，且不破坏原有员工数据"""
    monkeypatch.setattr(settings, "APP_ENV", "production")
    tmpdir = tempfile.mkdtemp(prefix="rgone_migrate_emp_")
    db_file = Path(tmpdir) / "legacy.db"

    try:
        engine_legacy = create_engine(f"sqlite:///{db_file}", future=True)
        SessionLegacy = sessionmaker(bind=engine_legacy, future=True)

        # 构造缺少新列的旧版 employees 表
        with engine_legacy.begin() as conn:
            conn.exec_driver_sql(
                """
                CREATE TABLE employees (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    emp_no VARCHAR(64) NOT NULL UNIQUE,
                    name VARCHAR(64) NOT NULL,
                    department VARCHAR(128) NOT NULL,
                    phone_last4 VARCHAR(4),
                    is_active BOOLEAN NOT NULL DEFAULT 1,
                    created_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    updated_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
                )
                """
            )
            conn.exec_driver_sql(
                "INSERT INTO employees (emp_no, name, department, phone_last4, is_active) "
                "VALUES ('06700593', '曹洁', '运营管理部', '0593', 1)"
            )

        orig_engine = init_db_mod.engine
        orig_session = init_db_mod.SessionLocal
        init_db_mod.engine = engine_legacy
        init_db_mod.SessionLocal = SessionLegacy
        try:
            init_db_mod.init_database()
            init_db_mod.init_database()  # 重复执行验证幂等性

            with engine_legacy.connect() as conn:
                cols = {row[1] for row in conn.exec_driver_sql("PRAGMA table_info(employees)").fetchall()}
                assert {"hub_sync_status", "dept_code", "job_title", "seclevel"}.issubset(cols)
                indexes = {row[1] for row in conn.exec_driver_sql("PRAGMA index_list(employees)").fetchall()}
                assert "ix_employees_dept_code" in indexes

                row = conn.execute(
                    text("SELECT emp_no, name, department, dept_code, job_title, seclevel FROM employees WHERE emp_no = '06700593'")
                ).fetchone()
                assert row is not None
                assert row[0] == "06700593"
                assert row[1] == "曹洁"
                assert row[2] == "运营管理部"
                assert row[3] is None
        finally:
            init_db_mod.engine = orig_engine
            init_db_mod.SessionLocal = orig_session
            engine_legacy.dispose()
    finally:
        shutil.rmtree(tmpdir, ignore_errors=True)


def test_internal_employee_context_endpoint(client: TestClient, db_session, monkeypatch):
    """验证 /api/v1/auth/internal/employees/{emp_no} 密钥校验、在职/停用 200 及 404"""
    emp_active = "__CTX_E01"
    emp_inactive = "__CTX_E02"
    try:
        db_session.query(Employee).filter(Employee.emp_no.in_([emp_active, emp_inactive])).delete(synchronize_session=False)
        db_session.add_all([
            Employee(
                emp_no=emp_active,
                name="曹洁",
                department="运营管理部",
                dept_code="320622044",
                job_title="授信调查经理",
                seclevel="65",
                is_active=True,
            ),
            Employee(
                emp_no=emp_inactive,
                name="已停用人员",
                department="风险管理部",
                dept_code=None,
                job_title=None,
                seclevel=None,
                is_active=False,
            ),
        ])
        db_session.commit()

        # 未配置密钥返回 503
        monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "")
        r_503 = client.get(f"/api/v1/auth/internal/employees/{emp_active}")
        assert r_503.status_code == 503

        # 密钥错误或缺失返回 403
        monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "ach-internal-secret")
        assert client.get(f"/api/v1/auth/internal/employees/{emp_active}").status_code == 403
        assert client.get(
            f"/api/v1/auth/internal/employees/{emp_active}",
            headers={"X-Internal-Secret": "wrong-secret"},
        ).status_code == 403

        # 在职员工返回 200 完整画像
        r_ok = client.get(
            f"/api/v1/auth/internal/employees/{emp_active}",
            headers={"X-Internal-Secret": "ach-internal-secret"},
        )
        assert r_ok.status_code == 200
        assert r_ok.json() == {
            "user_id": emp_active,
            "name": "曹洁",
            "dept_code": "320622044",
            "dept_name": "运营管理部",
            "role": "授信调查经理",
            "seclevel": "65",
            "is_active": True,
        }

        # 已停用员工同样返回 200，空字段统一返回 ""
        r_inact = client.get(
            f"/api/v1/auth/internal/employees/{emp_inactive}",
            headers={"X-Internal-Secret": "ach-internal-secret"},
        )
        assert r_inact.status_code == 200
        assert r_inact.json() == {
            "user_id": emp_inactive,
            "name": "已停用人员",
            "dept_code": "",
            "dept_name": "风险管理部",
            "role": "",
            "seclevel": "",
            "is_active": False,
        }

        # 不存在返回 404
        r_404 = client.get(
            "/api/v1/auth/internal/employees/__NOT_EXISTS__",
            headers={"X-Internal-Secret": "ach-internal-secret"},
        )
        assert r_404.status_code == 404
    finally:
        db_session.query(Employee).filter(Employee.emp_no.in_([emp_active, emp_inactive])).delete(synchronize_session=False)
        db_session.commit()


def test_oa_user_sync_update_deactivate_cascade_and_circuit_breakers(db_session, monkeypatch):
    """验证 OA 增量同步：字段更新、离职联动停用、手工停用不自动恢复、熔断保护与 SystemSetting 优先"""
    emp_upd = "__OA_U01"
    emp_leave = "__OA_U02"
    emp_manual_off = "__OA_U03"
    emp_missing_status = "__OA_U04"
    emp_outside = "__OA_OUTSIDE"

    try:
        db_session.query(UserToken).filter(UserToken.emp_no == emp_leave).delete(synchronize_session=False)
        db_session.query(Employee).filter(
            Employee.emp_no.in_([emp_upd, emp_leave, emp_manual_off, emp_missing_status, emp_outside])
        ).delete(synchronize_session=False)
        db_session.query(SystemSetting).filter(SystemSetting.key == "oa_user_sync_api").delete(synchronize_session=False)

        e1 = Employee(emp_no=emp_upd, name="旧姓名", department="旧部门", is_active=True)
        e2 = Employee(emp_no=emp_leave, name="离职员工", department="运营部", is_active=True)
        e3 = Employee(emp_no=emp_manual_off, name="手工停用", department="科技部", is_active=False)
        e4 = Employee(emp_no=emp_missing_status, name="缺状态", department="科技部", is_active=True)
        db_session.add_all([e1, e2, e3, e4])
        db_session.flush()

        # 为即将离职员工绑定 Mock Token
        tok_id = 90012
        new_api_client._mock_tokens[tok_id] = {"id": tok_id, "name": f"EMP_{emp_leave}", "status": 1}
        db_session.add(
            UserToken(
                emp_no=emp_leave,
                new_api_token_id=tok_id,
                token_name=f"EMP_{emp_leave}",
                api_key_encrypted=encrypt_secret("sk-oa-test-90012"),
                status="active",
            )
        )
        db_session.commit()

        # 1. 未配置 URL 时静默跳过
        monkeypatch.setattr(settings, "OA_USER_SYNC_API", "")
        res_empty_cfg = asyncio.run(sync_employees_from_oa(db=db_session))
        assert res_empty_cfg["fetched"] == 0
        assert res_empty_cfg["updated"] == 0

        # 2. SystemSetting 优先于环境变量
        monkeypatch.setattr(settings, "OA_USER_SYNC_API", "http://env-oa.internal/sync")
        db_session.add(SystemSetting(key="oa_user_sync_api", value="http://db-oa.internal/sync"))
        db_session.commit()

        monkeypatch.setattr(settings, "CAPABILITY_HUB_BASE_URL", "http://mock-hub.internal:8080")
        monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "hub-secret-oa")

        called_oa_urls = []
        called_oa_jsons = []
        hub_revokes = []
        oa_response_state = {"mode": "normal_dict"}

        async def mock_post(self, url, *args, **kwargs):
            url_str = str(url)
            if "db-oa.internal" in url_str or "env-oa.internal" in url_str:
                called_oa_urls.append(url_str)
                called_oa_jsons.append(kwargs.get("json"))
                mode = oa_response_state["mode"]
                if mode == "http_500":
                    return httpx.Response(status_code=500, text="Internal Server Error")
                if mode == "bad_json":
                    return httpx.Response(status_code=200, text="not-a-json")
                if mode == "empty_list":
                    return httpx.Response(status_code=200, json={"data": []})
                if mode == "biz_fail":
                    return httpx.Response(status_code=200, json={"success": False, "message": "upstream err"})
                if mode == "flag_fail":
                    return httpx.Response(status_code=200, json={"flag": False, "code": 0, "message": "sync failed", "data": []})
                if mode == "top_list":
                    return httpx.Response(
                        status_code=200,
                        json=[
                            {
                                "workcode": emp_upd,
                                "lastname": "曹洁",
                                "departmentname": "运营管理部",
                                "dept_code": "320622044",
                                "jobtitlename": "授信调查经理",
                                "seclevel": 0,
                                "status": 1,
                            }
                        ],
                    )
                return httpx.Response(
                    status_code=200,
                    json={
                        "flag": True,
                        "code": 0,
                        "message": "ok",
                        "snapshot_date": "20261217",
                        "total": 5,
                        "data": [
                            {
                                "workcode": emp_upd,
                                "lastname": "曹洁",
                                "departmentname": "运营管理部",
                                "dept_code": "320622044",
                                "jobtitle": "01",
                                "jobtitlename": "授信调查经理",
                                "seclevel": 65,
                                "status": 1,  # 整型 1 应识别为在职
                                "upd_dt": "20261217",
                            },
                            {
                                "workcode": emp_leave,
                                "lastname": "离职员工",
                                "departmentname": "运营部",
                                "seclevel": "",
                                "status": "5",
                            },
                            {
                                "workcode": emp_manual_off,
                                "lastname": "手工停用改名",
                                "departmentname": "科技部",
                                "status": "1",
                            },
                            {
                                "workcode": emp_missing_status,
                                "lastname": "缺状态",
                                "departmentname": "科技部",
                                "status": None,
                            },
                            {
                                "workcode": emp_outside,
                                "lastname": "非白名单人员",
                                "departmentname": "外部",
                                "status": "1",
                            },
                        ],
                    },
                )
            if "mock-hub.internal" in url_str:
                hub_revokes.append((url_str, kwargs.get("json")))
                return httpx.Response(status_code=200, json={"ok": True})
            raise AssertionError(f"Unexpected URL: {url_str}")

        monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

        # 3. 熔断测试：500 / 无效 JSON / 空列表 / 业务失败 (success=false / flag=false) 均报错，且不误停在职白名单
        for err_mode in ("http_500", "bad_json", "empty_list", "biz_fail", "flag_fail"):
            oa_response_state["mode"] = err_mode
            with pytest.raises(RuntimeError):
                asyncio.run(sync_employees_from_oa(db=db_session))
            db_session.refresh(e1)
            assert e1.is_active is True

        # 4. 正常增量同步（优先命中的是 db-oa.internal）
        oa_response_state["mode"] = "normal_dict"
        summary = asyncio.run(sync_employees_from_oa(db=db_session))
        assert called_oa_urls[-1] == "http://db-oa.internal/sync"
        assert called_oa_jsons[-1] == {"include_inactive": True}
        assert summary["fetched"] == 5
        assert summary["updated"] == 2  # emp_upd + emp_manual_off 改名
        assert summary["deactivated"] == 1
        assert summary["skipped"] == 1  # emp_outside 不在白名单
        assert summary["snapshot_date"] == "20261217"
        assert any(emp_missing_status in w for w in summary["warnings"])

        db_session.expire_all()
        e1_db = db_session.query(Employee).filter(Employee.emp_no == emp_upd).one()
        assert e1_db.name == "曹洁"
        assert e1_db.department == "运营管理部"
        assert e1_db.dept_code == "320622044"
        assert e1_db.job_title == "授信调查经理"
        assert e1_db.seclevel == "65"
        assert e1_db.is_active is True

        # 离职联动：本地停用 + new-api Token 禁用 + Hub revoke
        e2_db = db_session.query(Employee).filter(Employee.emp_no == emp_leave).one()
        assert e2_db.is_active is False
        assert e2_db.hub_sync_status == "synced"
        assert e2_db.token.status == "disabled"
        assert new_api_client._mock_tokens[tok_id]["status"] == 2
        assert any(
            u.endswith(f"/internal/users/{emp_leave}/revoke") and payload == {"reason": "oa_sync_inactive"}
            for u, payload in hub_revokes
        )

        # 手工停用人员：姓名更新但绝不自动恢复 is_active
        e3_db = db_session.query(Employee).filter(Employee.emp_no == emp_manual_off).one()
        assert e3_db.name == "手工停用改名"
        assert e3_db.is_active is False

        # 缺 status 记录保持在职不误停
        e4_db = db_session.query(Employee).filter(Employee.emp_no == emp_missing_status).one()
        assert e4_db.is_active is True

        # 未扩增白名单
        assert db_session.query(Employee).filter(Employee.emp_no == emp_outside).first() is None

        # 5. 顶层列表格式 & seclevel=0 允许写入
        oa_response_state["mode"] = "top_list"
        summary2 = asyncio.run(sync_employees_from_oa(db=db_session))
        assert summary2["fetched"] == 1
        db_session.expire_all()
        assert db_session.query(Employee).filter(Employee.emp_no == emp_upd).one().seclevel == "0"
    finally:
        new_api_client._mock_tokens.pop(90012, None)
        db_session.query(UserToken).filter(UserToken.emp_no == emp_leave).delete(synchronize_session=False)
        db_session.query(Employee).filter(
            Employee.emp_no.in_([emp_upd, emp_leave, emp_manual_off, emp_missing_status, emp_outside])
        ).delete(synchronize_session=False)
        db_session.query(SystemSetting).filter(SystemSetting.key == "oa_user_sync_api").delete(synchronize_session=False)
        db_session.commit()


def test_admin_sync_oa_endpoint_and_employee_org_crud(client: TestClient, db_session, monkeypatch):
    """验证 /admin/employees/sync-oa 鉴权、未配置 400、以及后台员工 CRUD 与模板导入兼容"""
    emp_no = "__ADM_OA_01"
    try:
        db_session.query(Employee).filter(Employee.emp_no == emp_no).delete(synchronize_session=False)
        db_session.query(SystemSetting).filter(SystemSetting.key == "oa_user_sync_api").delete(synchronize_session=False)
        db_session.commit()

        # 未登录与普通员工均拒绝
        assert client.post("/api/v1/admin/employees/sync-oa").status_code in (401, 403)
        emp_token = create_access_token({"sub": "06700956", "role": "employee"})
        assert client.post(
            "/api/v1/admin/employees/sync-oa",
            headers={"Authorization": f"Bearer {emp_token}"},
        ).status_code == 403

        adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
        adm_headers = {"Authorization": f"Bearer {adm_token}"}

        # 未配置 oa_user_sync_api 返回 400
        monkeypatch.setattr(settings, "OA_USER_SYNC_API", "")
        r_400 = client.post("/api/v1/admin/employees/sync-oa", headers=adm_headers)
        assert r_400.status_code == 400
        assert "oa_user_sync_api" in r_400.json()["detail"]

        # 管理员通过 /admin/settings 保存 oa_user_sync_api
        r_set = client.put(
            "/api/v1/admin/settings",
            json={"oa_user_sync_api": "http://manual-oa.internal/sync"},
            headers=adm_headers,
        )
        assert r_set.status_code == 200

        # 创建员工带出新字段，并支持按岗位/机构编码检索
        r_create = client.post(
            "/api/v1/admin/employees",
            json={
                "emp_no": emp_no,
                "name": "测试员",
                "department": "运营管理部",
                "dept_code": "320622044",
                "job_title": "风险经理",
                "seclevel": "50",
            },
            headers=adm_headers,
        )
        assert r_create.status_code == 200
        emp_id = r_create.json()["id"]

        r_list = client.get("/api/v1/admin/employees?keyword=320622044", headers=adm_headers)
        assert r_list.status_code == 200
        matched = [x for x in r_list.json()["items"] if x["id"] == emp_id]
        assert len(matched) == 1
        assert matched[0]["job_title"] == "风险经理"
        assert matched[0]["dept_code"] == "320622044"

        # 下载新模板包含机构编码和岗位列
        r_tpl = client.get("/api/v1/admin/employees/template", headers=adm_headers)
        assert r_tpl.status_code == 200
        wb = openpyxl.load_workbook(io.BytesIO(r_tpl.content))
        headers_row = [c.value for c in next(wb.active.iter_rows(min_row=1, max_row=1))]
        assert any("机构编码" in str(h) for h in headers_row)
        assert any("岗位" in str(h) for h in headers_row)

        # 老 4 列 CSV 重导不会清空已有 dept_code / job_title
        old_csv = f"工号,姓名,部门,手机号后4位\n{emp_no},测试员改,运营管理部,1234\n"
        r_imp_old = client.post(
            "/api/v1/admin/employees/import",
            files={"file": ("old.csv", io.BytesIO(old_csv.encode("utf-8")), "text/csv")},
            headers=adm_headers,
        )
        assert r_imp_old.status_code == 200
        db_session.expire_all()
        emp_obj = db_session.query(Employee).filter(Employee.emp_no == emp_no).one()
        assert emp_obj.dept_code == "320622044"
        assert emp_obj.job_title == "风险经理"

        # 新表头顺序 CSV 可更新岗位与机构编码
        new_csv = f"工号,姓名,岗位,机构编码,所属部门\n{emp_no},测试员新,资深风险经理,320699999,风险管理部\n"
        r_imp_new = client.post(
            "/api/v1/admin/employees/import",
            files={"file": ("new.csv", io.BytesIO(new_csv.encode("utf-8")), "text/csv")},
            headers=adm_headers,
        )
        assert r_imp_new.status_code == 200
        db_session.expire_all()
        emp_obj = db_session.query(Employee).filter(Employee.emp_no == emp_no).one()
        assert emp_obj.dept_code == "320699999"
        assert emp_obj.job_title == "资深风险经理"

        # 手动触发 /sync-oa 成功
        async def mock_oa_post(self, url, *args, **kwargs):
            return httpx.Response(
                status_code=200,
                json={
                    "data": [
                        {
                            "workcode": emp_no,
                            "lastname": "测试员OA",
                            "departmentname": "合规部",
                            "dept_code": "320611111",
                            "jobtitlename": "合规专员",
                            "seclevel": "70",
                            "status": "1",
                        }
                    ]
                },
            )

        monkeypatch.setattr(httpx.AsyncClient, "post", mock_oa_post)
        r_sync = client.post("/api/v1/admin/employees/sync-oa", headers=adm_headers)
        assert r_sync.status_code == 200
        data = r_sync.json()["data"]
        assert data["fetched"] == 1
        assert data["updated"] == 1
        assert data["deactivated"] == 0
    finally:
        db_session.query(Employee).filter(Employee.emp_no == emp_no).delete(synchronize_session=False)
        db_session.query(SystemSetting).filter(SystemSetting.key == "oa_user_sync_api").delete(synchronize_session=False)
        db_session.commit()


def test_seconds_until_next_bj_time():
    """验证每日北京时间 07:30 调度延时计算"""
    bj = timezone(timedelta(hours=8))
    before = datetime(2026, 12, 17, 7, 0, 0, tzinfo=bj)
    assert _seconds_until_next_bj_time(7, 30, now=before) == 1800.0

    after = datetime(2026, 12, 17, 7, 30, 5, tzinfo=bj)
    assert _seconds_until_next_bj_time(7, 30, now=after) == 86395.0


def test_oa_user_sync_missing_employee_auto_deactivate_and_safety_guard(db_session, monkeypatch):
    """验证 OA 全量快照缺失员工自动停用（覆盖率 >= 80%）及截断响应安全阈值保护"""
    emp_nos = [f"__OA_MISS_{i:02d}" for i in range(1, 7)]  # 6 名测试员工，其中 __OA_MISS_06 缺失
    missing_no = emp_nos[-1]
    try:
        db_session.query(Employee).filter(Employee.emp_no.in_(emp_nos)).delete(synchronize_session=False)
        db_session.query(SystemSetting).filter(SystemSetting.key == "oa_user_sync_api").delete(synchronize_session=False)
        # 兼容测试库内已存在的其他在职员工，避免覆盖率分母受历史种子数据干扰
        other_active_nos = [
            no for (no,) in db_session.query(Employee.emp_no).filter(Employee.is_active.is_(True)).all()
        ]
        for no in emp_nos:
            db_session.add(Employee(emp_no=no, name=f"员工{no[-2:]}", department="总行", is_active=True))
        db_session.add(SystemSetting(key="oa_user_sync_api", value="http://db-oa-miss.internal/sync"))
        db_session.commit()

        monkeypatch.setattr(settings, "CAPABILITY_HUB_BASE_URL", "http://mock-hub.internal:8080")
        monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "hub-secret-miss")

        hub_revokes = []
        state = {"mode": "partial"}

        async def mock_post(self, url, *args, **kwargs):
            url_str = str(url)
            if "db-oa-miss.internal" in url_str:
                if state["mode"] == "partial":
                    # 仅返回 1 条（远低于 80% 覆盖率），应触发安全保护跳过自动停用
                    rows = [{"workcode": emp_nos[0], "status": "1"}]
                else:
                    # 除 missing_no 外其余在职员工全部返回（覆盖率 >= 80%），missing_no 应被自动停用
                    rows = [{"workcode": no, "status": "1"} for no in [*other_active_nos, *emp_nos[:-1]]]
                return httpx.Response(status_code=200, json={"flag": True, "code": 0, "data": rows})
            if "mock-hub.internal" in url_str:
                hub_revokes.append((url_str, kwargs.get("json")))
                return httpx.Response(status_code=200, json={"ok": True})
            raise AssertionError(f"Unexpected URL: {url_str}")

        monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

        # 1. 截断响应（覆盖率 < 80%）：绝不误停
        res_partial = asyncio.run(sync_employees_from_oa(db=db_session))
        assert res_partial["deactivated"] == 0
        assert any("安全阈值" in w for w in res_partial["warnings"])
        db_session.expire_all()
        assert db_session.query(Employee).filter(Employee.emp_no == missing_no).one().is_active is True

        # 2. 正常全量返回（覆盖率 >= 80%）：缺失员工自动停用并联动 Hub 吊销
        state["mode"] = "missing_one"
        res_full = asyncio.run(sync_employees_from_oa(db=db_session))
        assert res_full["deactivated"] == 1
        assert any(missing_no in w and "自动停用" in w for w in res_full["warnings"])
        db_session.expire_all()
        miss_emp = db_session.query(Employee).filter(Employee.emp_no == missing_no).one()
        assert miss_emp.is_active is False
        assert any(
            u.endswith(f"/internal/users/{missing_no}/revoke") and payload == {"reason": "oa_sync_missing"}
            for u, payload in hub_revokes
        )
    finally:
        db_session.query(Employee).filter(Employee.emp_no.in_(emp_nos)).delete(synchronize_session=False)
        db_session.query(SystemSetting).filter(SystemSetting.key == "oa_user_sync_api").delete(synchronize_session=False)
        db_session.commit()
