from __future__ import annotations

from backend.app.core.config import settings
from backend.app.core.security import create_access_token
from backend.app.models.article import Article
from backend.app.models.feedback import UserFeedback
from backend.app.services.xiaomishu_service import XiaomishuService


def _emp_headers(emp_no: str = "06700956") -> dict[str, str]:
    token = create_access_token({"sub": emp_no, "role": "employee"})
    return {"Authorization": f"Bearer {token}"}


def _admin_headers() -> dict[str, str]:
    token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
    return {"Authorization": f"Bearer {token}"}


def test_employee_jwt_expire_days_default_90():
    assert settings.JWT_EXPIRE_DAYS == 90
    assert settings.ADMIN_JWT_EXPIRE_HOURS == 24


def test_user_feedback_lifecycle_and_resilience(client, db_session, monkeypatch):
    assert client.post("/api/v1/feedback", json={"category": "suggestion", "content": "测试"}).status_code == 401
    assert client.post("/api/v1/feedback", headers=_emp_headers(), json={"category": "suggestion", "content": "   "}).status_code == 422

    monkeypatch.setattr(settings, "PLUGIN_REVIEWER_EMP_NOS", "06701099")

    async def broken_notify(*_args, **_kwargs):
        raise RuntimeError("mock xiaomishu network error")

    monkeypatch.setattr(XiaomishuService, "notify_users", broken_notify)

    created = client.post(
        "/api/v1/feedback",
        headers=_emp_headers("06700956"),
        json={
            "category": "wish",
            "content": "希望工作台支持快捷投稿到案例广场",
            "page_context": "/embed/workbench?tab=tiles",
        },
    )
    assert created.status_code == 201, created.text
    item = created.json()["item"]
    feedback_id = item["id"]
    try:
        assert item["emp_no"] == "06700956"
        assert item["emp_name"] == "陈飞"
        assert item["category"] == "wish"
        assert item["page_context"] == "/embed/workbench?tab=tiles"
        assert item["status"] == "open"

        assert client.get("/api/v1/admin/feedback", headers=_emp_headers()).status_code == 403
        listed = client.get("/api/v1/admin/feedback?status=open", headers=_admin_headers())
        assert listed.status_code == 200
        assert listed.json()["open_count"] >= 1
        assert any(row["id"] == feedback_id for row in listed.json()["items"])

        updated = client.patch(
            f"/api/v1/admin/feedback/{feedback_id}",
            headers=_admin_headers(),
            json={"status": "resolved", "admin_note": "已在 1.0.12 版本上线"},
        )
        assert updated.status_code == 200
        assert updated.json()["item"]["status"] == "resolved"
        assert updated.json()["item"]["admin_note"] == "已在 1.0.12 版本上线"

        resolved_list = client.get("/api/v1/admin/feedback?status=resolved", headers=_admin_headers()).json()
        assert any(row["id"] == feedback_id for row in resolved_list["items"])
    finally:
        db_session.query(UserFeedback).filter_by(id=feedback_id).delete()
        db_session.commit()


def test_article_internal_submit_and_admin_review_flow(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "")
    assert client.post(
        "/api/v1/articles/internal/submit",
        headers={"X-Internal-Secret": "any"},
        json={"emp_no": "06700956", "title": "无密钥", "content": "正文"},
    ).status_code == 503

    monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "hub-secret-2026")
    assert client.post(
        "/api/v1/articles/internal/submit",
        headers={"X-Internal-Secret": "wrong-secret"},
        json={"emp_no": "06700956", "title": "错误密钥", "content": "正文"},
    ).status_code == 403

    submitted = client.post(
        "/api/v1/articles/internal/submit",
        headers={"X-Internal-Secret": "hub-secret-2026"},
        json={
            "emp_no": "06700956",
            "title": "对公授信报告 AI 协同实战",
            "summary": "总结用 DSH 与 MCP 辅助生成授信行业分析的实践经验",
            "content": "# 实战背景\n\n完整实战内容。",
            "category": "实战案例",
            "tags": ["对公授信", "DSH"],
        },
    )
    assert submitted.status_code == 201, submitted.text
    payload = submitted.json()
    art_id = payload["id"]
    try:
        assert payload == {"id": art_id, "title": "对公授信报告 AI 协同实战", "review_status": "pending"}

        # Pending submission is hidden from public square
        public_list = client.get("/api/v1/articles").json()["items"]
        assert not any(item["id"] == art_id for item in public_list)
        assert client.get(f"/api/v1/articles/{art_id}").status_code == 404

        # Visible in admin pending queue and detail endpoint
        admin_pending = client.get("/api/v1/admin/articles?review_status=pending", headers=_admin_headers()).json()
        assert admin_pending["pending_count"] >= 1
        row = next(item for item in admin_pending["items"] if item["id"] == art_id)
        assert row["author_emp_no"] == "06700956"
        assert row["author_name"] == "陈飞"
        assert row["review_status"] == "pending"

        detail = client.get(f"/api/v1/admin/articles/{art_id}", headers=_admin_headers())
        assert detail.status_code == 200
        assert detail.json()["data"]["content_md"] == "# 实战背景\n\n完整实战内容。"

        # Reject keeps hidden
        rejected = client.post(
            f"/api/v1/admin/articles/{art_id}/review",
            headers=_admin_headers(),
            json={"action": "reject", "comment": "请补充脱敏示例"},
        )
        assert rejected.status_code == 200
        assert rejected.json()["review_status"] == "rejected"
        assert rejected.json()["is_published"] is False
        assert client.get(f"/api/v1/articles/{art_id}").status_code == 404

        # Approve publishes to square
        approved = client.post(
            f"/api/v1/admin/articles/{art_id}/review",
            headers=_admin_headers(),
            json={"action": "approve", "comment": "优质案例"},
        )
        assert approved.status_code == 200
        assert approved.json()["review_status"] == "published"
        assert approved.json()["is_published"] is True

        public_after = client.get("/api/v1/articles").json()["items"]
        assert any(item["id"] == art_id for item in public_after)
        assert client.get(f"/api/v1/articles/{art_id}").status_code == 200
    finally:
        db_session.query(Article).filter_by(id=art_id).delete()
        db_session.commit()
