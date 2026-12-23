from datetime import datetime

import pytest

from backend.app.core.config import settings
from backend.app.core.security import create_access_token
from backend.app.models.employee import Employee
from backend.app.models.log_cache import UsageLogCache
from backend.app.models.workbench_tile import WorkbenchTile, WorkbenchTileStar, WorkbenchTileUsageLog
from backend.app.services import log_sync
from backend.app.services.init_db import seed_workbench_tiles

TILES = "/api/v1/workbench/tiles"
PRESETS = "/api/v1/admin/workbench/presets"


def auth(subject, role="employee"):
    return {"Authorization": f"Bearer {create_access_token({'sub': subject, 'role': role})}"}


@pytest.fixture
def employee():
    return auth("06700956")


@pytest.fixture
def colleague():
    return auth("06701099")


@pytest.fixture
def admin():
    return auth(settings.INIT_ADMIN_USERNAME, "admin")


def prompt(title="测试提示词", **fields):
    return {"title": title, "tile_type": "prompt", "payload": "请总结以下内容。", **fields}


def ids(items):
    return [item["id"] for item in items]


def create(client, endpoint, headers, tile):
    response = client.post(endpoint, headers=headers, json=tile)
    assert response.status_code == 201, response.text
    return response.json()


def test_initial_presets(client, db_session, admin, employee):
    expected_titles = {
        "PPT 汇报大师",
        "SQL 慢查询调优专家",
        "深度代码审查",
        "技术方案与需求拆解",
        "深度决策与 OKR 拆解",
        "银行内部审计报告辅助",
        "对公授信尽调：行业与风险分析",
        "银行标准会议纪要",
        "监管新规/制度一线指南",
        "支行/部门工作总结与汇报",
        "银行周报速成",
        "去除文章 AI 味",
        "专业文章润色",
        "朋友圈合规营销文案",
        "存量贵宾客户微信唤醒",
        "企业财报风控快读",
        "网点绩效公式与面谈话术",
        "Excel 公式与清洗顾问",
        "生产报错根因排查",
        "能力中心 (MCP)",
    }
    initial = client.get(PRESETS, headers=admin).json()
    assert len(initial) == 20
    assert {tile["title"] for tile in initial} == expected_titles
    assert {tile["category"] for tile in initial} >= {"办公", "开发", "合规", "营销", "信贷", "工具"}
    assert all(tile["owner_emp_no"] is None and tile["is_public"] is True for tile in initial)
    assert any(tile["tile_type"] == "skill" and tile["title"] == "PPT 汇报大师" for tile in initial)
    assert any(tile["tile_type"] == "link" and tile["payload"] == "/capabilities" for tile in initial)

    # Idempotent re-run does not mutate existing presets
    seed_workbench_tiles(db_session)
    db_session.commit()
    assert client.get(PRESETS, headers=admin).json() == initial

    # Smooth upgrade of legacy preset titles & backfill without touching personal tiles
    personal = create(client, TILES, employee, prompt("员工自建私密磁贴"))
    legacy_meeting = db_session.query(WorkbenchTile).filter_by(owner_emp_no=None, title="银行标准会议纪要").one()
    legacy_rule = db_session.query(WorkbenchTile).filter_by(owner_emp_no=None, title="监管新规/制度一线指南").one()
    extra_new = db_session.query(WorkbenchTile).filter_by(owner_emp_no=None, title="银行周报速成").one()
    legacy_meeting_id = legacy_meeting.id
    legacy_rule_id = legacy_rule.id
    legacy_meeting.title = "会议纪要与行动项"
    legacy_rule.title = "制度条款与职责拆解"
    db_session.delete(extra_new)
    db_session.commit()

    seed_workbench_tiles(db_session)
    db_session.commit()

    upgraded = client.get(PRESETS, headers=admin).json()
    assert len(upgraded) == 20
    assert {tile["title"] for tile in upgraded} == expected_titles
    assert next(t for t in upgraded if t["id"] == legacy_meeting_id)["title"] == "银行标准会议纪要"
    assert next(t for t in upgraded if t["id"] == legacy_rule_id)["title"] == "监管新规/制度一线指南"
    assert db_session.query(WorkbenchTile).filter_by(id=personal["id"]).one().title == "员工自建私密磁贴"
    assert client.delete(f"{TILES}/{personal['id']}", headers=employee).status_code == 204


def test_skill_tile_crud_and_validation(client, employee, admin):
    skill_payload = {"title": "需求拆解技能", "subtitle": "测试技能", "tile_type": "skill", "icon": "Briefcase", "category": "开发", "payload": "请拆解需求"}
    created = create(client, TILES, employee, skill_payload)
    assert created["tile_type"] == "skill"
    tile_id = created["id"]
    path = f"{TILES}/{tile_id}"
    assert client.patch(path, headers=employee, json={"tile_type": "prompt"}).json()["tile_type"] == "prompt"
    assert client.patch(path, headers=employee, json={"tile_type": "skill", "payload": "x" * 10000}).status_code == 200
    assert client.patch(path, headers=employee, json={"tile_type": "skill", "payload": "x" * 10001}).status_code == 422
    assert client.post(PRESETS, headers=admin, json={**skill_payload, "payload": "   "}).status_code == 422
    assert client.delete(path, headers=employee).status_code == 204


def test_admin_preset_lifecycle(client, admin, employee):
    assert client.get(PRESETS).status_code == 401
    assert client.get(PRESETS, headers=employee).status_code == 403
    assert client.post(PRESETS, headers=employee, json=prompt()).status_code == 403
    assert client.get(TILES, headers=admin).status_code == 401
    preset = create(client, PRESETS, admin, prompt(icon="Database", sort_order=-30))
    tile_id = preset["id"]
    path = f"{PRESETS}/{tile_id}"
    assert preset["owner_emp_no"] is None and preset["is_enabled"] is True
    assert client.get(PRESETS, headers=admin).json()[0]["id"] == tile_id
    assert client.get(TILES, headers=employee).json()["tiles"][0]["id"] == tile_id
    assert client.patch(path, headers=employee, json={"title": "越权编辑"}).status_code == 403
    edited = client.patch(path, headers=admin, json={"subtitle": "测试描述", "is_enabled": False})
    assert edited.status_code == 200
    assert edited.json()["subtitle"] == "测试描述"
    assert tile_id not in ids(client.get(TILES, headers=employee).json()["tiles"])
    assert tile_id in ids(client.get(PRESETS, headers=admin).json())
    assert client.patch(path, headers=admin, json={"is_enabled": True}).status_code == 200
    assert tile_id in ids(client.get(TILES, headers=employee).json()["tiles"])
    assert client.delete(path, headers=admin).status_code == 204
    assert tile_id not in ids(client.get(PRESETS, headers=admin).json())


def test_personal_crud_and_ownership(client, employee, colleague, admin):
    assert client.get(TILES).status_code == 401
    assert client.post(TILES, headers=employee, json=prompt(owner_emp_no="06701099")).status_code == 422
    personal = create(client, TILES, employee, prompt())
    assert personal["owner_emp_no"] == "06700956"
    assert personal["owner_name"] == "陈飞"
    assert personal["is_mine"] is True
    assert personal["is_public"] is False
    assert personal["star_count"] == 0
    assert personal["use_count"] == 0
    assert personal["starred"] is False
    assert personal["sort_order"] == 0 and personal["created_at"] and personal["updated_at"]
    tile_id = personal["id"]
    path = f"{TILES}/{tile_id}"
    list_res = client.get(TILES, headers=employee).json()
    assert "hidden_presets" not in list_res
    assert tile_id in ids(list_res["tiles"])
    assert tile_id not in ids(client.get(TILES, headers=colleague).json()["tiles"])
    assert client.patch(path, headers=employee, json={"title": "已修改", "category": "开发"}).json()["title"] == "已修改"
    assert client.patch(path, headers=employee, json={"category": None}).json()["category"] is None
    assert client.patch(path, headers=employee, json={"title": None}).status_code == 422
    assert client.patch(path, headers=colleague, json={"title": "越权"}).status_code == 404
    assert client.delete(path, headers=colleague).status_code == 404
    assert client.patch(f"{PRESETS}/{tile_id}", headers=admin, json={"title": "越权"}).status_code == 404
    assert client.delete(f"{PRESETS}/{tile_id}", headers=admin).status_code == 404
    preset_id = client.get(PRESETS, headers=admin).json()[0]["id"]
    assert client.patch(f"{TILES}/{preset_id}", headers=employee, json={"title": "越权"}).status_code == 404
    assert client.delete(f"{TILES}/{preset_id}", headers=employee).status_code == 404
    assert client.delete(path, headers=employee).status_code == 204
    assert tile_id not in ids(client.get(TILES, headers=employee).json()["tiles"])


def test_public_sharing_star_usage_and_popularity_order(client, db_session, employee, colleague, admin):
    private_tile = create(client, TILES, employee, prompt("我的私密磁贴"))
    public_tile = create(client, TILES, employee, prompt("我的共享磁贴", is_public=True, sort_order=20))
    second_public = create(client, TILES, employee, prompt("次热共享磁贴", is_public=True, sort_order=10))
    try:
        assert private_tile["is_public"] is False
        assert public_tile["is_public"] is True
        assert public_tile["owner_name"] == "陈飞"

        # Private tile is invisible to colleague and cannot be starred or used by colleague
        assert client.post(f"{TILES}/{private_tile['id']}/star", headers=colleague).status_code == 404
        assert client.post(f"{TILES}/{private_tile['id']}/use", headers=colleague).status_code == 404

        colleague_tiles = client.get(TILES, headers=colleague).json()["tiles"]
        assert private_tile["id"] not in ids(colleague_tiles)
        shared_view = next(t for t in colleague_tiles if t["id"] == public_tile["id"])
        assert shared_view["is_mine"] is False
        assert shared_view["is_public"] is True
        assert shared_view["owner_name"] == "陈飞"
        assert shared_view["starred"] is False

        # Colleague cannot edit/delete employee's public tile
        assert client.patch(f"{TILES}/{public_tile['id']}", headers=colleague, json={"title": "篡改"}).status_code == 404
        assert client.delete(f"{TILES}/{public_tile['id']}", headers=colleague).status_code == 404

        # Toggle private -> public via PATCH
        toggled_pub = client.patch(f"{TILES}/{private_tile['id']}", headers=employee, json={"is_public": True})
        assert toggled_pub.status_code == 200
        assert toggled_pub.json()["is_public"] is True
        assert private_tile["id"] in ids(client.get(TILES, headers=colleague).json()["tiles"])

        # Disabled public tile is hidden from colleague
        assert client.patch(f"{TILES}/{private_tile['id']}", headers=employee, json={"is_enabled": False}).status_code == 200
        assert private_tile["id"] not in ids(client.get(TILES, headers=colleague).json()["tiles"])
        assert private_tile["id"] in ids(client.get(TILES, headers=employee).json()["tiles"])

        # Star toggle & atomic star_count
        star_res = client.post(f"{TILES}/{public_tile['id']}/star", headers=colleague)
        assert star_res.status_code == 200
        assert star_res.json() == {"tile_id": public_tile["id"], "starred": True, "star_count": 1}
        star_res2 = client.post(f"{TILES}/{public_tile['id']}/star", headers=employee)
        assert star_res2.json() == {"tile_id": public_tile["id"], "starred": True, "star_count": 2}
        # Toggle off
        unstar = client.post(f"{TILES}/{public_tile['id']}/star", headers=employee)
        assert unstar.json() == {"tile_id": public_tile["id"], "starred": False, "star_count": 1}

        # Usage recording writes log & increments use_count
        for _ in range(2):
            use_res = client.post(f"{TILES}/{second_public['id']}/use", headers=colleague)
            assert use_res.status_code == 200
        assert use_res.json() == {"tile_id": second_public["id"], "use_count": 2}
        logs = db_session.query(WorkbenchTileUsageLog).filter_by(tile_id=second_public["id"]).all()
        assert len(logs) == 2
        assert all(row.emp_no == "06701099" and row.used_at is not None for row in logs)

        # Sorting: star_count DESC, use_count DESC, sort_order ASC, id ASC
        ordered = client.get(TILES, headers=colleague).json()["tiles"]
        pos_pub = next(i for i, t in enumerate(ordered) if t["id"] == public_tile["id"])
        pos_sec = next(i for i, t in enumerate(ordered) if t["id"] == second_public["id"])
        assert pos_pub < pos_sec  # 1 star beats 0 star even with lower use_count
        top_tile = ordered[pos_pub]
        assert top_tile["starred"] is True
        assert top_tile["star_count"] == 1
        assert ordered[pos_sec]["use_count"] == 2
        # second_public (0 star, 2 uses) beats default presets (0 star, 0 uses)
        preset_id = client.get(PRESETS, headers=admin).json()[0]["id"]
        pos_preset = next(i for i, t in enumerate(ordered) if t["id"] == preset_id)
        assert pos_sec < pos_preset
    finally:
        for t in (private_tile, public_tile, second_public):
            client.delete(f"{TILES}/{t['id']}", headers=employee)
        assert db_session.query(WorkbenchTileStar).filter_by(tile_id=public_tile["id"]).count() == 0
        assert db_session.query(WorkbenchTileUsageLog).filter_by(tile_id=second_public["id"]).count() == 0


def test_reorder_is_atomic_and_personal(client, employee, admin):
    first = create(client, TILES, employee, prompt("甲"))
    second = create(client, TILES, employee, prompt("乙"))
    preset_id = client.get(PRESETS, headers=admin).json()[0]["id"]
    reorder = f"{TILES}/reorder"
    new_items = [{"id": first["id"], "sort_order": 200}, {"id": second["id"], "sort_order": 100}]
    assert client.post(reorder, headers=employee, json={"items": [new_items[0], {
        "id": preset_id, "sort_order": -1,
    }]}).status_code == 404
    visible = client.get(TILES, headers=employee).json()["tiles"]
    assert next(tile for tile in visible if tile["id"] == first["id"])["sort_order"] == 0
    assert client.post(reorder, headers=employee, json={"items": [new_items[0]] * 2}).status_code == 422
    assert client.post(reorder, headers=employee, json={"items": new_items}).status_code == 204
    visible = client.get(TILES, headers=employee).json()["tiles"]
    assert ids(visible[-2:]) == [second["id"], first["id"]]
    for tile in (first, second):
        assert client.delete(f"{TILES}/{tile['id']}", headers=employee).status_code == 204


@pytest.mark.parametrize("url", [
    " javascript:alert(1)", "data:text/html,example", "//example.test", "/\\example.test",
    "/\texample.test", "https:///example.test", "https://name@example.test",
])
def test_links_reject_unsafe_targets(client, employee, admin, url):
    draft = prompt(tile_type="link", payload=url)
    assert client.post(TILES, headers=employee, json=draft).status_code == 422
    assert client.post(PRESETS, headers=admin, json=draft).status_code == 422


def test_patch_validates_final_tile_type_and_payload(client, employee):
    tile = create(client, TILES, employee, prompt(payload="javascript:alert(1)"))
    path = f"{TILES}/{tile['id']}"
    assert client.patch(path, headers=employee, json={"tile_type": "link"}).status_code == 422
    assert client.patch(path, headers=employee, json={"icon": "Arbitrary"}).status_code == 422
    for url in ("/capabilities?tab=mine", "https://example.test/path", "http://example.test:8080/"):
        changed = client.patch(path, headers=employee, json={"tile_type": "link", "payload": url})
        assert changed.status_code == 200
        assert changed.json()["payload"] == url
    assert client.patch(path, headers=employee, json={"payload": " JAVASCRIPT:alert(1)"}).status_code == 422
    assert client.delete(path, headers=employee).status_code == 204


def test_month_kpi_uses_shanghai_calendar(client, db_session, monkeypatch):
    employee = Employee(emp_no="phase3a-kpi-test", name="工作台统计测试员工")

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            local = datetime(2026, 11, 2, 0, 30, tzinfo=log_sync.SHANGHAI_TIME)
            return local.astimezone(tz)

    def log(identity, month, day):
        return UsageLogCache(
            emp_no=employee.emp_no, new_api_log_id=identity, token_name="test", model_name="test",
            prompt_tokens=10, completion_tokens=2,
            created_at=int(datetime(2026, month, day, 0, 5, tzinfo=log_sync.SHANGHAI_TIME).timestamp()),
        )

    rows = [log(93001, 10, 31), log(93002, 11, 1), log(93003, 11, 2)]
    db_session.add_all([employee, *rows])
    db_session.commit()
    monkeypatch.setattr(log_sync, "datetime", FixedDateTime)
    try:
        for period, expected in (("today", 1), ("month", 2)):
            response = client.get(f"/api/v1/me/usage/overview?range={period}", headers=auth(employee.emp_no))
            assert response.status_code == 200
            assert response.json()["data"]["total_requests"] == expected
            assert response.json()["data"]["total_tokens"] == expected * 12
    finally:
        for row in rows:
            db_session.delete(row)
        db_session.delete(employee)
        db_session.commit()


def test_user_trend_models_and_logs_use_shanghai_timezone(client, db_session, monkeypatch):
    employee = Employee(emp_no="phase3a-tz-test", name="工作台时区回归测试")

    class FixedDateTime(datetime):
        @classmethod
        def now(cls, tz=None):
            local = datetime(2026, 11, 2, 2, 30, tzinfo=log_sync.SHANGHAI_TIME)
            return local.astimezone(tz) if tz else local.replace(tzinfo=None)

    def make_log(identity, day, hour, minute, model="DeepSeek-V4"):
        return UsageLogCache(
            emp_no=employee.emp_no,
            new_api_log_id=identity,
            token_name="test-tz",
            model_name=model,
            prompt_tokens=10,
            completion_tokens=5,
            created_at=int(datetime(2026, 11, day, hour, minute, tzinfo=log_sync.SHANGHAI_TIME).timestamp()),
        )

    # 11-01 00:05 +08:00 (UTC 10-31 16:05), 11-01 23:55 +08:00, 11-02 01:05 +08:00 (UTC 11-01 17:05)
    rows = [
        make_log(94001, 1, 0, 5, model="Model-A"),
        make_log(94002, 1, 23, 55, model="Model-A"),
        make_log(94003, 2, 1, 5, model="Model-B"),
    ]
    db_session.add_all([employee, *rows])
    db_session.commit()
    monkeypatch.setattr(log_sync, "datetime", FixedDateTime)
    headers = auth(employee.emp_no)
    try:
        # today 趋势：仅含 11-02 01:05 (+08:00)，小时桶必须为 "01:00"（非 UTC "17:00"）
        r_today = client.get("/api/v1/me/usage/trend?range=today", headers=headers)
        assert r_today.status_code == 200
        assert r_today.json()["data"]["categories"] == ["01:00"]
        assert r_today.json()["data"]["series"]["requests"] == [1]

        # 7d 趋势：按北京时间自然日分桶，11-01 00:05 必须归入 2026-11-01（非 10-31），11-02 01:05 归入 2026-11-02
        r_7d = client.get("/api/v1/me/usage/trend?range=7d", headers=headers)
        assert r_7d.status_code == 200
        assert r_7d.json()["data"]["categories"] == ["2026-11-01", "2026-11-02"]
        assert r_7d.json()["data"]["series"]["requests"] == [2, 1]

        # today 模型分布：仅含 Model-B
        r_models = client.get("/api/v1/me/usage/models?range=today", headers=headers)
        assert r_models.status_code == 200
        assert [m["model_name"] for m in r_models.json()["data"]] == ["Model-B"]

        # overview.last_active_time 与 logs.created_at 均返回显式 +08:00 北京时间
        r_ov = client.get("/api/v1/me/usage/overview?range=today", headers=headers)
        assert r_ov.status_code == 200
        assert r_ov.json()["data"]["last_active_time"] == "2026-11-02T01:05:00+08:00"

        r_logs = client.get("/api/v1/me/usage/logs?page=1&page_size=10", headers=headers)
        assert r_logs.status_code == 200
        assert r_logs.json()["data"]["items"][0]["created_at"] == "2026-11-02T01:05:00+08:00"
    finally:
        for row in rows:
            db_session.delete(row)
        db_session.delete(employee)
        db_session.commit()
