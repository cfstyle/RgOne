from __future__ import annotations

import importlib.util
import sqlite3
import sys
import time
from pathlib import Path

import pytest

from backend.app.core.config import settings
from backend.app.core.security import create_access_token
from backend.app.services.system_monitor_service import get_system_monitor_overview

COLLECTOR_PATH = Path(__file__).resolve().parents[2] / "deploy" / "collect-system-metrics.py"


def _load_collector():
    spec = importlib.util.spec_from_file_location("collect_system_metrics", COLLECTOR_PATH)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod
    spec.loader.exec_module(mod)
    return mod


def _admin_headers() -> dict[str, str]:
    token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
    return {"Authorization": f"Bearer {token}"}


def test_collector_schema_write_cleanup_and_delete_mode(tmp_path, monkeypatch):
    mod = _load_collector()
    db_path = tmp_path / "monitor" / "metrics.db"
    now_ts = 1_760_000_000
    old_ts = now_ts - 91 * 86400

    conn = sqlite3.connect(str(db_path.parent.mkdir(parents=True, exist_ok=True) or db_path))
    mod.ensure_schema(conn)
    journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
    assert journal_mode.lower() == "delete"

    host_old = {
        "cpu_pct": 10.0, "load_1m": 0.5, "mem_total_mb": 15360.0,
        "mem_used_mb": 4000.0, "mem_avail_mb": 11360.0, "mem_pct": 26.0,
        "swap_total_mb": 0.0, "disk_path": "/data", "disk_total_gb": 200.0,
        "disk_used_gb": 40.0, "disk_pct": 20.0,
    }
    container_old = [{
        "name": "librechat-librechat-1", "group_name": "OneChat", "status": "running",
        "cpu_pct": 5.0, "mem_used_mb": 512.0, "mem_limit_mb": 4096.0, "mem_pct": 12.5,
        "restart_count": 0, "oom_killed": 0, "started_at": "2026-01-01T00:00:00Z",
    }]
    mod.store_snapshot(conn, old_ts, host_old, container_old)
    mod.store_snapshot(conn, now_ts, {**host_old, "mem_pct": 85.0}, container_old)

    del_h, del_c = mod.cleanup_old_records(conn, now_ts, retention_days=90)
    assert del_h == 1
    assert del_c == 1
    assert conn.execute("SELECT COUNT(*) FROM host_metrics").fetchone()[0] == 1
    conn.close()

    # 测试 docker stats + inspect 解析
    stats_out = '{"Name":"rgone-backend-1","CPUPerc":"12.50%","MemUsage":"256MiB / 2GiB","MemPerc":"12.50%"}\n'
    parsed_stats = mod.parse_docker_stats_lines(stats_out)
    assert len(parsed_stats) == 1
    assert parsed_stats[0]["group_name"] == "RgOne"
    assert parsed_stats[0]["mem_used_mb"] == 256.0
    assert parsed_stats[0]["mem_limit_mb"] == 2048.0

    # 测试仅 HTTP 2xx 成功后才记录冷却时间
    conn2 = sqlite3.connect(str(db_path))
    alerts = mod.evaluate_alerts({**host_old, "mem_pct": 85.0}, container_old, {"librechat-librechat-1": 0}, 82.0)
    assert len(alerts) == 1

    monkeypatch.setattr(mod, "post_alert", lambda *_a, **_kw: False)
    sent_fail = mod.dispatch_alerts(conn2, now_ts, alerts, "http://127.0.0.1/alert", "k")
    assert sent_fail == 0
    assert conn2.execute("SELECT COUNT(*) FROM alert_state").fetchone()[0] == 0

    monkeypatch.setattr(mod, "post_alert", lambda *_a, **_kw: True)
    sent_ok = mod.dispatch_alerts(conn2, now_ts, alerts, "http://127.0.0.1/alert", "k")
    assert sent_ok == 1
    sent_dedupe = mod.dispatch_alerts(conn2, now_ts + 60, alerts, "http://127.0.0.1/alert", "k")
    assert sent_dedupe == 0
    conn2.close()


def test_collector_reads_rgone_port_from_dotenv(tmp_path):
    mod = _load_collector()
    env_file = tmp_path / ".env"
    env_file.write_text('RGONE_PORT=8001\nRGONE_NOTIFY_API_KEY="notify-xyz"\n', encoding="utf-8")
    loaded = mod.load_dotenv(env_file)
    assert loaded["RGONE_PORT"] == "8001"
    assert loaded["RGONE_NOTIFY_API_KEY"] == "notify-xyz"


def test_monitor_service_missing_db_returns_not_configured(tmp_path):
    missing = tmp_path / "does-not-exist" / "metrics.db"
    res = get_system_monitor_overview("24h", db_path=missing)
    assert res["collector_status"] == "not_configured"
    assert res["latest_host"] is None
    assert res["host_series"] == []
    assert res["containers"] == []


@pytest.mark.parametrize("range_key,bucket_sec,count_points", [
    ("24h", 300, 12),
    ("7d", 3600, 10),
    ("30d", 14400, 8),
    ("90d", 43200, 6),
])
def test_monitor_service_downsampling_buckets(tmp_path, range_key, bucket_sec, count_points):
    mod = _load_collector()
    db_path = tmp_path / "metrics.db"
    now_ts = (int(time.time()) // bucket_sec) * bucket_sec
    conn = sqlite3.connect(str(db_path))
    mod.ensure_schema(conn)

    base_host = {
        "load_1m": 1.0, "mem_total_mb": 15360.0, "mem_avail_mb": 8000.0,
        "mem_used_mb": 7360.0, "swap_total_mb": 0.0, "disk_path": "/data",
        "disk_total_gb": 200.0, "disk_used_gb": 50.0, "disk_pct": 25.0,
    }
    for i in range(count_points):
        b_ts = now_ts - i * bucket_sec
        mod.store_snapshot(conn, b_ts, {**base_host, "cpu_pct": 20.0, "mem_pct": 40.0}, [])
        mod.store_snapshot(conn, b_ts + 60, {**base_host, "cpu_pct": 60.0, "mem_pct": 80.0}, [
            {
                "name": "ai-capability-hub-hub-core-1", "group_name": "AI Capability Hub",
                "status": "running", "cpu_pct": 8.0, "mem_used_mb": 1024.0,
                "mem_limit_mb": 4096.0, "mem_pct": 25.0, "restart_count": 0,
                "oom_killed": 0, "started_at": "2026-12-30T00:00:00Z",
            }
        ])
    conn.close()

    res = get_system_monitor_overview(range_key, db_path=db_path, now_ts=now_ts + 90)
    assert res["collector_status"] == "ok"
    assert len(res["host_series"]) == count_points
    sample = res["host_series"][0]
    assert sample["cpu_avg"] == 40.0
    assert sample["cpu_max"] == 60.0
    assert sample["mem_avg"] == 60.0
    assert sample["mem_max"] == 80.0
    assert len(res["containers"]) == 1
    assert res["container_series"][0]["name"] == "ai-capability-hub-hub-core-1"


def test_admin_monitor_endpoint_auth_and_overview(client, tmp_path, monkeypatch):
    assert client.get("/api/v1/admin/monitor/overview").status_code == 401

    monkeypatch.setenv("SYSTEM_MONITOR_DB_PATH", str(tmp_path / "none.db"))
    resp = client.get("/api/v1/admin/monitor/overview?range=7d", headers=_admin_headers())
    assert resp.status_code == 200
    body = resp.json()
    assert body["range"] == "7d"
    assert body["collector_status"] == "not_configured"


def test_internal_system_alert_auth_and_notify(client, monkeypatch):
    monkeypatch.setattr(settings, "RGONE_NOTIFY_API_KEY", "test-notify-key")
    monkeypatch.setattr(settings, "HUB_ADMIN_API_KEY", "")
    monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "")

    payload = {
        "level": "warning",
        "title": "宿主机内存水位过高 (85.0%)",
        "lines": ["当前内存: 13000 / 15360 MiB"],
        "alert_key": "host_mem_high",
    }
    assert client.post("/api/v1/internal/system-alert", json=payload).status_code == 403
    assert client.post(
        "/api/v1/internal/system-alert",
        headers={"X-Internal-Api-Key": "wrong"},
        json=payload,
    ).status_code == 403

    called = {}

    async def fake_notify(cls, db, recipients, lines):
        called["recipients"] = recipients
        called["lines"] = lines

    from backend.app.services.xiaomishu_service import XiaomishuService
    monkeypatch.setattr(XiaomishuService, "notify_users", classmethod(fake_notify))

    ok = client.post(
        "/api/v1/internal/system-alert",
        headers={"X-Internal-Api-Key": "test-notify-key"},
        json=payload,
    )
    assert ok.status_code == 200
    assert ok.json()["success"] is True
    assert called["recipients"]
    assert "预警" in called["lines"][0]


def test_realtime_activity_tracker_windows_and_probe_filtering(client, tmp_path, monkeypatch):
    from backend.app.services.realtime_activity_service import (
        get_realtime_activity_snapshot,
        record_onechat_activity,
        reset_realtime_activity,
    )

    reset_realtime_activity()
    base_ts = 1_760_100_000.0

    # /v1/models 探活请求不应计入活跃对话
    record_onechat_activity(
        emp_no="06700001",
        name="探活账号",
        department="测试部",
        original_uri="/v1/models",
        now_ts=base_ts - 10,
    )
    # 30 秒前活跃（计入 2m / 15m / 60m / 5m 请求）
    record_onechat_activity(
        emp_no="06700956",
        name="陈飞",
        department="信息科技部",
        original_uri="/v1/chat/completions",
        now_ts=base_ts - 30,
    )
    # 8 分钟前活跃（仅计入 15m / 60m）
    record_onechat_activity(
        emp_no="06700957",
        name="张三",
        department="公司金融部",
        original_uri="/v1/chat/completions",
        now_ts=base_ts - 480,
    )
    # 40 分钟前活跃（仅计入 60m）
    record_onechat_activity(
        emp_no="06700958",
        name="李四",
        department="运营管理部",
        original_uri="/v1/chat/completions",
        now_ts=base_ts - 2400,
    )
    # 超过 60 分钟的旧记录应自动淘汰
    record_onechat_activity(
        emp_no="06700959",
        name="王五",
        department="零售部",
        original_uri="/v1/chat/completions",
        now_ts=base_ts - 3700,
    )

    snap = get_realtime_activity_snapshot(now_ts=base_ts)
    assert snap["active_2m"] == 1
    assert snap["active_5m"] == 1
    assert snap["active_15m"] == 2
    assert snap["active_60m"] == 3
    assert snap["requests_5m"] == 1
    assert snap["safe_to_restart"] is False
    assert [u["emp_no"] for u in snap["recent_users"]] == ["06700956", "06700957", "06700958"]
    assert snap["recent_users"][0]["is_active_5m"] is True
    assert snap["recent_users"][1]["is_active_5m"] is False

    # 3 分钟后再查：2m 归零但 5m 仍在保护期内（防止长思考流被误判）
    snap_3m = get_realtime_activity_snapshot(now_ts=base_ts + 180)
    assert snap_3m["active_2m"] == 0
    assert snap_3m["active_5m"] == 1
    assert snap_3m["safe_to_restart"] is False

    # 5 分钟后再查：5m 归零，可安全升级
    snap_later = get_realtime_activity_snapshot(now_ts=base_ts + 310)
    assert snap_later["active_5m"] == 0
    assert snap_later["safe_to_restart"] is True

    # 即使宿主机 metrics.db 未配置，监控接口仍返回 realtime_activity
    monkeypatch.setenv("SYSTEM_MONITOR_DB_PATH", str(tmp_path / "missing.db"))
    resp = client.get("/api/v1/admin/monitor/overview", headers=_admin_headers())
    assert resp.status_code == 200
    body = resp.json()
    assert "realtime_activity" in body
    assert isinstance(body["realtime_activity"]["active_5m"], int)
    reset_realtime_activity()


def test_resolve_sk_records_realtime_activity_end_to_end(client, db_session, tmp_path, monkeypatch):
    from backend.app.core.security import encrypt_secret
    from backend.app.models.employee import Employee
    from backend.app.models.token import UserToken
    from backend.app.services.oidc_service import oidc_service
    from backend.app.services.realtime_activity_service import reset_realtime_activity

    reset_realtime_activity()
    emp_no = "mon_rt_001"
    monkeypatch.setattr(settings, "OIDC_ENABLED", True)
    monkeypatch.setattr(settings, "OIDC_CLIENT_ID", "librechat")
    monkeypatch.setattr(settings, "INTERNAL_PROXY_SECRET", "mon-proxy-secret")
    monkeypatch.setenv("SYSTEM_MONITOR_DB_PATH", str(tmp_path / "missing.db"))

    emp = Employee(emp_no=emp_no, name="联调测试员", department="信息科技部", is_active=True)
    db_session.add(emp)
    db_session.flush()
    db_session.add(
        UserToken(
            emp_no=emp_no,
            new_api_token_id=9901,
            token_name="EMP_mon_rt_001_联调测试员",
            api_key_encrypted=encrypt_secret("sk-mon-rt-test-key"),
            status="active",
        )
    )
    db_session.commit()

    try:
        tok, _ = oidc_service.sign_access_token(emp_no=emp_no, name="联调测试员", client_id="librechat")
        # 1. /v1/models 探活放行但不计入活跃
        r_probe = client.get(
            "/api/v1/internal/resolve-sk",
            headers={
                "Authorization": f"Bearer {tok}",
                "X-Internal-Proxy-Secret": "mon-proxy-secret",
                "X-Original-URI": "/v1/models",
            },
        )
        assert r_probe.status_code == 204
        ov0 = client.get("/api/v1/admin/monitor/overview", headers=_admin_headers()).json()
        assert ov0["realtime_activity"]["active_5m"] == 0

        # 2. /v1/chat/completions 放行并计入实时活跃
        r_chat = client.get(
            "/api/v1/internal/resolve-sk",
            headers={
                "Authorization": f"Bearer {tok}",
                "X-Internal-Proxy-Secret": "mon-proxy-secret",
                "X-Original-URI": "/v1/chat/completions",
            },
        )
        assert r_chat.status_code == 204
        ov1 = client.get("/api/v1/admin/monitor/overview", headers=_admin_headers()).json()
        rt = ov1["realtime_activity"]
        assert rt["active_5m"] == 1
        assert rt["safe_to_restart"] is False
        assert rt["recent_users"][0]["emp_no"] == emp_no
        assert rt["recent_users"][0]["name"] == "联调测试员"
    finally:
        reset_realtime_activity()
        db_session.query(UserToken).filter(UserToken.emp_no == emp_no).delete(synchronize_session=False)
        db_session.query(Employee).filter(Employee.emp_no == emp_no).delete(synchronize_session=False)
        db_session.commit()
