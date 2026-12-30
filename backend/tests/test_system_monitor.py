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
