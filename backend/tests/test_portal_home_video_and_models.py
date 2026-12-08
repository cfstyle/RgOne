from __future__ import annotations
import sys
from pathlib import Path
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.app.core.config import settings
from backend.app.core.security import create_access_token
from backend.app.models.shared_file import SharedFile
from backend.app.services.new_api_client import new_api_client


def test_video_upload_stream_and_hero_video(client: TestClient, db_session):
    """验证 .mp4 上传放行、推荐视频唯一性、内联流式播放（不增下载计数）与 /guide/hero-video"""
    db_session.query(SharedFile).delete()
    db_session.commit()

    # 1. 无视频时 /guide/hero-video 返回 has_video=False
    r_empty = client.get("/api/v1/guide/hero-video")
    assert r_empty.status_code == 200
    assert r_empty.json() == {"has_video": False, "data": None}

    adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})

    # 2. 上传第一支推荐宣传视频
    fake_mp4_1 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom"
    r_up1 = client.post(
        "/api/v1/admin/files/upload",
        data={
            "category": "video",
            "title": "One 工作台宣传片 v1",
            "description": "第一版宣传视频",
            "is_recommended": "true",
        },
        files={"file": ("promo-v1.mp4", fake_mp4_1, "video/mp4")},
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert r_up1.status_code == 200, r_up1.text
    id1 = r_up1.json()["data"]["id"]

    # 3. 上传第二支推荐宣传视频，应自动取消第一支的 is_recommended
    fake_mp4_2 = b"\x00\x00\x00\x18ftypmp42\x00\x00\x00\x00mp42isom-v2"
    r_up2 = client.post(
        "/api/v1/admin/files/upload",
        data={
            "category": "video",
            "title": "One 工作台宣传片 v2",
            "description": "新版宣传视频",
            "is_recommended": "true",
        },
        files={"file": ("promo-v2.mp4", fake_mp4_2, "video/mp4")},
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert r_up2.status_code == 200, r_up2.text
    id2 = r_up2.json()["data"]["id"]

    rec1 = db_session.query(SharedFile).filter(SharedFile.id == id1).first()
    rec2 = db_session.query(SharedFile).filter(SharedFile.id == id2).first()
    assert rec1 is not None and rec1.is_recommended is False
    assert rec2 is not None and rec2.is_recommended is True

    # 4. /api/v1/files?category=video 可查到视频列表并带 stream_url
    r_list = client.get("/api/v1/files?category=video")
    assert r_list.status_code == 200
    assert len(r_list.json()["data"]) == 2
    assert r_list.json()["data"][0]["stream_url"] == f"/api/v1/files/stream/{id2}"

    # 5. /api/v1/guide/hero-video 返回推荐视频
    r_hero = client.get("/api/v1/guide/hero-video")
    assert r_hero.status_code == 200
    hero_body = r_hero.json()
    assert hero_body["has_video"] is True
    assert hero_body["data"]["id"] == id2
    assert hero_body["data"]["stream_url"] == f"/api/v1/files/stream/{id2}"

    # 6. /api/v1/files/stream/{id} 内联返回 video/mp4，且不递增 download_count
    r_stream = client.get(f"/api/v1/files/stream/{id2}")
    assert r_stream.status_code == 200
    assert r_stream.headers["content-type"].startswith("video/mp4")
    assert "attachment" not in r_stream.headers.get("content-disposition", "").lower()
    assert r_stream.content == fake_mp4_2

    db_session.refresh(rec2)
    assert rec2.download_count == 0


def test_guide_models_include_health_metrics(client: TestClient):
    """验证 /api/v1/guide/models 返回健康指标字段"""
    new_api_client._models_cache = None
    r = client.get("/api/v1/guide/models")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["success"] is True
    assert body["total"] >= 1
    first = body["data"][0]
    assert "availability_pct" in first
    assert "health_slots" in first
    assert isinstance(first["health_slots"], list)
    assert len(first["health_slots"]) == 20
    assert "avg_latency_sec" in first
    assert "throughput_tps" in first
    assert "group" in first
    assert "endpoint_type" in first
