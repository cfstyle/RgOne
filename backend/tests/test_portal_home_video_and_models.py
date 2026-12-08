from __future__ import annotations
import asyncio
import sys
from pathlib import Path
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.app.core.config import settings
from backend.app.core.security import create_access_token
from backend.app.models.log_cache import UsageLogCache
from backend.app.models.shared_file import SharedFile
from backend.app.services.new_api_client import NewApiClient, new_api_client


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


class _DummyResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


class _FakeAsyncClient:
    def __init__(self, logs_by_model: dict[str, list[dict]]):
        self.logs_by_model = logs_by_model
        self.requests: list[tuple[str, dict]] = []

    async def get(self, url: str, params=None, headers=None, timeout=None):
        params = dict(params or {})
        self.requests.append((url, params))
        mid = params.get("model_name", "")
        return _DummyResponse(200, {"success": True, "data": {"items": self.logs_by_model.get(mid, [])}})


def test_health_metrics_use_time_seconds_and_mock_logs():
    """验证 use_time 按秒计算延迟与吞吐，以及 mock 日志 use_time 为秒级"""
    client_inst = NewApiClient(base_url="http://mock-gateway", access_token="tk", user_id=1, mock=False)
    fake_http = _FakeAsyncClient({
        "DeepSeek-V4": [
            {"type": 2, "model_name": "DeepSeek-V4", "use_time": 10, "completion_tokens": 500},
        ]
    })

    metrics = asyncio.run(client_inst._collect_model_health_metrics(fake_http, ["DeepSeek-V4"]))
    assert "DeepSeek-V4" in metrics
    m = metrics["DeepSeek-V4"]
    assert m["avg_latency_sec"] == 10.0
    assert m["throughput_tps"] == 50.0
    assert m["availability_pct"] == 100.0
    assert m["health_slots"] == ([-1] * 19) + [1]

    # 验证 _generate_mock_logs 生成的 use_time 为合理秒数 (2~30)
    mock_logs = client_inst._generate_mock_logs(start_timestamp=0)
    assert len(mock_logs) > 0
    for row in mock_logs:
        assert 2 <= row["use_time"] <= 30


def test_health_metrics_per_model_fetch_and_partial_cache_fallback(db_session, monkeypatch):
    """验证多模型分别拉取互不遮蔽，且仅对远程缺失的模型回退本地 UsageLogCache"""
    db_session.query(UsageLogCache).delete()
    db_session.add(
        UsageLogCache(
            new_api_log_id=990001,
            token_name="EMP_0001",
            emp_no="0001",
            model_name="model-cache-only",
            prompt_tokens=100,
            completion_tokens=400,
            quota=1000,
            use_time=8,
            is_stream=True,
            created_at=1700000000,
        )
    )
    db_session.commit()

    class _NoCloseSession:
        def __init__(self, inner):
            self._inner = inner

        def query(self, *args, **kwargs):
            return self._inner.query(*args, **kwargs)

        def close(self):
            pass

    monkeypatch.setattr("backend.app.core.database.SessionLocal", lambda: _NoCloseSession(db_session))

    client_inst = NewApiClient(base_url="http://mock-gateway", access_token="tk", user_id=1, mock=False)
    fake_http = _FakeAsyncClient({
        "model-hot": [
            {"type": 2, "model_name": "model-hot", "use_time": 4, "completion_tokens": 200}
            for _ in range(100)
        ],
        "model-quiet": [
            {"type": 2, "model_name": "model-quiet", "use_time": 5, "completion_tokens": 250}
        ],
        "model-cache-only": [],
    })

    metrics = asyncio.run(
        client_inst._collect_model_health_metrics(
            fake_http, ["model-hot", "model-quiet", "model-cache-only"]
        )
    )

    # 验证每个模型独立发起 p=1, page_size=100 请求
    queried_models = {params["model_name"]: params for _, params in fake_http.requests}
    assert set(queried_models.keys()) == {"model-hot", "model-quiet", "model-cache-only"}
    for params in queried_models.values():
        assert params["p"] == 1
        assert params["page_size"] == 100

    assert metrics["model-hot"]["avg_latency_sec"] == 4.0
    assert metrics["model-hot"]["throughput_tps"] == 50.0
    assert metrics["model-quiet"]["avg_latency_sec"] == 5.0
    assert metrics["model-quiet"]["throughput_tps"] == 50.0
    assert metrics["model-cache-only"]["avg_latency_sec"] == 8.0
    assert metrics["model-cache-only"]["throughput_tps"] == 50.0


def test_health_metrics_only_count_inference_log_types():
    """验证仅统计 type=2(成功) 与 type=5(失败) 计算可用率与健康条，忽略其他非推理日志"""
    client_inst = NewApiClient(base_url="http://mock-gateway", access_token="tk", user_id=1, mock=False)
    # 模拟按时间倒序返回：最新是 type=5 失败，然后是 type=1 充值（忽略）、type=3 管理（忽略）、type=2 成功、type=4 系统（忽略）、type=2 成功
    fake_http = _FakeAsyncClient({
        "Qwen-Max": [
            {"type": 5, "model_name": "Qwen-Max", "use_time": 12, "completion_tokens": 0},
            {"type": 1, "model_name": "Qwen-Max", "use_time": 0, "completion_tokens": 0},
            {"type": 3, "model_name": "Qwen-Max", "use_time": 99, "completion_tokens": 999},
            {"type": 2, "model_name": "Qwen-Max", "use_time": 10, "completion_tokens": 300},
            {"type": 4, "model_name": "Qwen-Max", "use_time": 1, "completion_tokens": 100},
            {"type": 2, "model_name": "Qwen-Max", "use_time": 20, "completion_tokens": 600},
        ]
    })

    metrics = asyncio.run(client_inst._collect_model_health_metrics(fake_http, ["Qwen-Max"]))
    m = metrics["Qwen-Max"]
    # 仅 3 条推理日志（2 成功、1 失败）
    assert m["availability_pct"] == 66.67
    # 最近 3 次推理按时间正序填入右侧槽位（旧->新：1, 1, 0），左侧补 -1
    assert m["health_slots"] == ([-1] * 17) + [1, 1, 0]
    # 延迟与吞吐仅统计 type=2 成功样本：(10+20)/2=15.0s, (300+600)/(10+20)=30.0 t/s
    assert m["avg_latency_sec"] == 15.0
    assert m["throughput_tps"] == 30.0
