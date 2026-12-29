from __future__ import annotations

import json
from datetime import datetime, timedelta

import httpx
import pytest

from backend.app.core.config import settings
from backend.app.core.security import create_access_token, encrypt_secret
from backend.app.models.article import Article
from backend.app.models.employee import Employee
from backend.app.models.setting import SystemSetting
from backend.app.models.shared_snapshot import SharedSnapshot
from backend.app.models.token import UserToken


def _auth(subject: str, role: str = "employee") -> dict[str, str]:
    return {"Authorization": f"Bearer {create_access_token({'sub': subject, 'role': role})}"}


@pytest.fixture
def emp_headers() -> dict[str, str]:
    return _auth("06700956", "employee")


@pytest.fixture
def colleague_headers() -> dict[str, str]:
    return _auth("06701099", "employee")


@pytest.fixture
def admin_headers() -> dict[str, str]:
    return _auth(settings.INIT_ADMIN_USERNAME, "admin")


def _sample_payload(markdown: str = "### 存款趋势\n同比上升 12.5%", with_chart: bool = True) -> dict:
    charts = (
        [
            {
                "id": "chart-1",
                "title": "各月存款余额趋势",
                "option": {
                    "xAxis": {"type": "category", "data": ["1月", "2月"]},
                    "yAxis": {"type": "value"},
                    "series": [{"type": "bar", "data": [100, 120]}],
                },
                "summary": {"total": 220},
            }
        ]
        if with_chart
        else []
    )
    return {
        "question": "帮我分析近两个月存款变化并画图",
        "markdown": markdown,
        "charts": charts,
        "used_services": [{"id": "db-query", "name": "多源数据库查询"}],
    }


def test_create_share_short_code_and_public_view_count(client, emp_headers, monkeypatch):
    monkeypatch.setattr(settings, "RGONE_PUBLIC_URL", "https://rgone.bank.internal")

    resp = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={
            "title": "近两月存款趋势分析",
            "description": "零售条线专项复盘",
            "payload": _sample_payload(),
        },
    )
    assert resp.status_code == 201, resp.text
    created = resp.json()
    code = created["short_code"]
    assert len(code) == 8
    assert not any(ch in code for ch in "0O1lI")
    assert created["share_url"] == f"https://rgone.bank.internal/s/{code}"
    assert created["external_share_url"] == f"https://rgone.bank.internal/s/{code}"
    assert created["access_scope"] == "intranet"
    assert created["expires_at"] is None

    # 行内免登可读取并原子递增 view_count
    pub1 = client.get(f"/api/v1/shares/public/{code}")
    assert pub1.status_code == 200
    d1 = pub1.json()
    assert d1["view_count"] == 1
    assert d1["payload"]["markdown"].startswith("### 存款趋势")
    assert len(d1["payload"]["charts"]) == 1

    pub2 = client.get(f"/api/v1/shares/public/{code}")
    assert pub2.status_code == 200
    assert pub2.json()["view_count"] == 2

    # 点赞递增 like_count
    like_res = client.post(f"/api/v1/shares/public/{code}/like")
    assert like_res.status_code == 200
    assert like_res.json()["like_count"] == 1


def test_short_code_uniqueness_and_pure_markdown_or_chart(client, emp_headers):
    codes = set()
    for idx in range(5):
        res = client.post(
            "/api/v1/shares",
            headers=emp_headers,
            json={
                "title": f"纯文本分析-{idx}",
                "payload": _sample_payload(markdown=f"结论 {idx}", with_chart=False),
            },
        )
        assert res.status_code == 201
        codes.add(res.json()["short_code"])
    assert len(codes) == 5

    # 纯图表（无 markdown）也允许
    chart_only = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={"title": "纯图表", "payload": _sample_payload(markdown="", with_chart=True)},
    )
    assert chart_only.status_code == 201

    # 两者均空拦截
    empty_res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={"title": "空内容", "payload": _sample_payload(markdown="   ", with_chart=False)},
    )
    assert empty_res.status_code == 422


def test_login_scope_access_and_like_auth(client, emp_headers, admin_headers):
    res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={
            "title": "内部敏感分析",
            "payload": _sample_payload(),
            "access_scope": "login",
        },
    )
    assert res.status_code == 201
    code = res.json()["short_code"]

    # 未登录返回 401
    assert client.get(f"/api/v1/shares/public/{code}").status_code == 401
    assert client.post(f"/api/v1/shares/public/{code}/like").status_code == 401

    # 员工或管理员登录后可访问与点赞
    assert client.get(f"/api/v1/shares/public/{code}", headers=emp_headers).status_code == 200
    assert client.get(f"/api/v1/shares/public/{code}", headers=admin_headers).status_code == 200
    like_res = client.post(f"/api/v1/shares/public/{code}/like", headers=emp_headers)
    assert like_res.status_code == 200
    assert like_res.json()["like_count"] == 1


def test_revoke_expiry_and_not_found_responses(client, db_session, emp_headers):
    assert client.get("/api/v1/shares/public/NOTEXIST").status_code == 404

    res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={"title": "待撤销分享", "payload": _sample_payload()},
    )
    code = res.json()["short_code"]

    # 一键撤销后返回 410
    revoked = client.patch(f"/api/v1/shares/{code}", headers=emp_headers, json={"is_revoked": True})
    assert revoked.status_code == 200
    assert revoked.json()["is_revoked"] is True

    pub_revoked = client.get(f"/api/v1/shares/public/{code}")
    assert pub_revoked.status_code == 410
    assert "已撤销或已过期" in pub_revoked.json()["detail"]
    assert client.post(f"/api/v1/shares/public/{code}/like").status_code == 410

    # 恢复后可用；设置过期时间后返回 410
    client.patch(f"/api/v1/shares/{code}", headers=emp_headers, json={"is_revoked": False})
    row = db_session.query(SharedSnapshot).filter(SharedSnapshot.short_code == code).first()
    row.expires_at = datetime.utcnow() - timedelta(minutes=5)
    db_session.commit()

    pub_expired = client.get(f"/api/v1/shares/public/{code}")
    assert pub_expired.status_code == 410
    assert "已撤销或已过期" in pub_expired.json()["detail"]

    # 已过期的分享不应出现在 status=active 的“我的分享”列表中
    active_mine = client.get("/api/v1/shares/mine", headers=emp_headers, params={"status": "active"})
    assert active_mine.status_code == 200
    assert all(item["short_code"] != code for item in active_mine.json()["items"])

    all_mine = client.get("/api/v1/shares/mine", headers=emp_headers, params={"status": "all"})
    assert all_mine.status_code == 200
    assert any(item["short_code"] == code and item["is_expired"] is True for item in all_mine.json()["items"])


def test_mine_list_owner_admin_permissions_and_delete(client, emp_headers, colleague_headers, admin_headers):
    res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={"title": "我的专属报告", "description": "初版", "payload": _sample_payload()},
    )
    code = res.json()["short_code"]

    # 我的列表不返回大体积 payload_json
    mine = client.get("/api/v1/shares/mine", headers=emp_headers, params={"q": "专属"})
    assert mine.status_code == 200
    items = mine.json()["items"]
    assert any(item["short_code"] == code and "payload_json" not in item and "payload" not in item for item in items)

    # 他人不可编辑或删除
    assert client.patch(f"/api/v1/shares/{code}", headers=colleague_headers, json={"title": "越权"}).status_code == 403
    assert client.delete(f"/api/v1/shares/{code}", headers=colleague_headers).status_code == 403

    # 管理员可查看全行列表及统计并下架/删除
    admin_list = client.get("/api/v1/admin/shares", headers=admin_headers)
    assert admin_list.status_code == 200
    assert admin_list.json()["stats"]["total_shares"] >= 1

    admin_patch = client.patch(f"/api/v1/shares/{code}", headers=admin_headers, json={"is_revoked": True})
    assert admin_patch.status_code == 200
    assert admin_patch.json()["is_revoked"] is True

    # 本人可恢复、编辑并物理删除
    edit_res = client.patch(
        f"/api/v1/shares/{code}",
        headers=emp_headers,
        json={"title": "修订后报告", "is_revoked": False, "access_scope": "login"},
    )
    assert edit_res.status_code == 200
    assert edit_res.json()["title"] == "修订后报告"
    assert edit_res.json()["access_scope"] == "login"

    del_res = client.delete(f"/api/v1/shares/{code}", headers=emp_headers)
    assert del_res.status_code == 200
    assert client.get(f"/api/v1/shares/public/{code}").status_code == 404


def test_payload_exceeding_2mb_is_rejected(client, emp_headers):
    oversized_md = "A" * (2 * 1024 * 1024 + 1024)
    resp = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={"title": "超大载荷", "payload": _sample_payload(markdown=oversized_md)},
    )
    assert resp.status_code == 413


def test_submit_share_to_case_success_and_duplicate_guard(client, db_session, emp_headers, colleague_headers, admin_headers):
    payload = _sample_payload(
        markdown="## 核心结论\n\n[[RGONE_CHART:chart-1]]\n\n投放结构显著优化。",
    )
    res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={"title": "对公贷款实战复盘", "description": "", "payload": payload},
    )
    assert res.status_code == 201
    code = res.json()["short_code"]

    # 他人无权投稿
    forbidden = client.post(f"/api/v1/shares/{code}/submit-case", headers=colleague_headers, json={})
    assert forbidden.status_code == 403

    # 本人投稿成功，进入 pending 队列
    submit = client.post(f"/api/v1/shares/{code}/submit-case", headers=emp_headers)
    assert submit.status_code == 201, submit.text
    data = submit.json()
    assert data["title"] == "对公贷款实战复盘"
    assert data["review_status"] == "pending"
    article_id = data["article_id"]

    art = db_session.query(Article).filter(Article.id == article_id).first()
    assert art is not None
    assert art.category == "实战案例"
    assert art.is_published is False
    assert art.review_status == "pending"
    assert "核心结论" in art.summary
    assert "[[RGONE_CHART:chart-1]]" in art.content_md
    assert f"[查看交互式分析快照](/s/{code})" in art.content_md
    assert "多源数据库查询" in art.tags

    # 同一员工对同一短链重复投稿被拦截返回 409
    dup = client.post(f"/api/v1/shares/{code}/submit-case", headers=emp_headers, json={})
    assert dup.status_code == 409
    assert "无需重复提交" in dup.json()["detail"]

    # 管理员审核通过后可公开访问且仍禁止重复投稿
    approve = client.post(
        f"/api/v1/admin/articles/{article_id}/review",
        headers=admin_headers,
        json={"action": "approve", "comment": "优质实战案例"},
    )
    assert approve.status_code == 200
    assert approve.json()["is_published"] is True

    dup_after_publish = client.post(f"/api/v1/shares/{code}/submit-case", headers=emp_headers, json={})
    assert dup_after_publish.status_code == 409

    # 撤销后禁止投稿
    res2 = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={"title": "已撤销不可投稿", "payload": _sample_payload()},
    )
    code2 = res2.json()["short_code"]
    client.patch(f"/api/v1/shares/{code2}", headers=emp_headers, json={"is_revoked": True})
    revoked_submit = client.post(f"/api/v1/shares/{code2}/submit-case", headers=emp_headers, json={})
    assert revoked_submit.status_code == 410


def test_polish_share_draft_requires_key_and_restores_missing_chart_placeholders(client, db_session, emp_headers, monkeypatch):
    # 未申领 API Key 时返回 400
    no_key_res = client.post(
        "/api/v1/shares/polish",
        headers=emp_headers,
        json={"question": "Q", "markdown": "冗长正文", "title": "原标题", "chart_ids": ["chart-1"]},
    )
    assert no_key_res.status_code == 400
    assert "API Key" in no_key_res.json()["detail"]

    # 准备员工加密 Key 与网关地址配置
    db_session.add(UserToken(
        emp_no="06700956",
        new_api_token_id=101,
        token_name="EMP_06700956",
        api_key_encrypted=encrypt_secret("sk-polish-test-key"),
        status="active",
    ))
    db_session.merge(SystemSetting(key="new_api_base_url", value="http://mock-llm.internal"))
    db_session.merge(SystemSetting(key="default_agent_model", value="DeepSeek-Test"))
    db_session.commit()

    captured = {}
    orig_post = httpx.AsyncClient.post

    async def mock_post(self, url, *args, **kwargs):
        if "mock-llm.internal" in str(url):
            captured["url"] = str(url)
            captured["headers"] = dict(kwargs.get("headers") or {})
            captured["json"] = kwargs.get("json") or {}
            # 同轮包含 <think> 思考标签以及代码围栏，且故意漏掉 chart-2，验证思考标签剥离与自动补回
            llm_json = {
                "title": "对公存款结构复盘",
                "description": "二季度对公存款余额稳步提升，核心客户贡献率超六成。",
                "markdown": "## 核心结论\n\n[[RGONE_CHART:chart-1]]\n\n- **存款余额**：同比增长 18%。",
            }
            content_with_think = f"<think>先提取核心数据并保留图表占位符 {{\"skip\": 1}}</think>\n```json\n{json.dumps(llm_json, ensure_ascii=False)}\n```"
            return httpx.Response(
                status_code=200,
                json={"choices": [{"message": {"content": content_with_think}}]},
            )
        return await orig_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)

    res = client.post(
        "/api/v1/shares/polish",
        headers=emp_headers,
        json={
            "question": "分析对公存款趋势",
            "markdown": "好的，我来帮你分析……[[RGONE_CHART:chart-1]]……[[RGONE_CHART:chart-2]]",
            "title": "分析对公存款趋势",
            "chart_ids": ["chart-1", "chart-2"],
            "charts": [{"id": "chart-1", "title": "对公存款趋势"}],
        },
    )
    assert res.status_code == 200, res.text
    data = res.json()
    assert captured["url"] == "http://mock-llm.internal/v1/chat/completions"
    assert captured["headers"]["Authorization"] == "Bearer sk-polish-test-key"
    assert captured["json"]["model"] == "DeepSeek-Test"
    assert captured["json"]["temperature"] == 0.2
    user_prompt = captured["json"]["messages"][1]["content"]
    assert "[[RGONE_CHART:chart-1]]：对公存款趋势" in user_prompt
    assert "[[RGONE_CHART:chart-2]]" in user_prompt
    assert data["title"] == "对公存款结构复盘"
    assert "对公存款余额稳步提升" in data["description"]
    assert "[[RGONE_CHART:chart-1]]" in data["markdown"]
    assert "[[RGONE_CHART:chart-2]]" in data["markdown"]


def test_public_share_track_view_false_skips_increment(client, emp_headers):
    res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={"title": "不计浏览量测试", "payload": _sample_payload()},
    )
    assert res.status_code == 201
    code = res.json()["short_code"]

    r_no_track = client.get(f"/api/v1/shares/public/{code}?track_view=false")
    assert r_no_track.status_code == 200
    assert r_no_track.json()["view_count"] == 0

    r_track = client.get(f"/api/v1/shares/public/{code}")
    assert r_track.status_code == 200
    assert r_track.json()["view_count"] == 1

    r_no_track_again = client.get(f"/api/v1/shares/public/{code}?track_view=false")
    assert r_no_track_again.status_code == 200
    assert r_no_track_again.json()["view_count"] == 1


def test_internal_create_share_rejects_missing_or_wrong_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "hub-secret-2026")
    payload = {"emp_no": "06700956", "title": "内部建链鉴权", "payload": _sample_payload()}

    r_missing = client.post("/api/v1/shares/internal/create", json=payload)
    assert r_missing.status_code == 403

    r_wrong = client.post(
        "/api/v1/shares/internal/create",
        headers={"X-Internal-Secret": "wrong-secret"},
        json=payload,
    )
    assert r_wrong.status_code == 403


def test_internal_create_share_rejects_inactive_employee(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "hub-secret-2026")
    inactive_emp = Employee(
        emp_no="06709999",
        name="已停用员工",
        department="测试部",
        is_active=False,
    )
    db_session.add(inactive_emp)
    db_session.commit()

    res = client.post(
        "/api/v1/shares/internal/create",
        headers={"X-Internal-Secret": "hub-secret-2026"},
        json={"emp_no": "06709999", "title": "停用拦截", "payload": _sample_payload()},
    )
    assert res.status_code == 403
    assert "停用" in res.json()["detail"]


def test_internal_create_share_success_returns_share_url_and_owner(client, db_session, monkeypatch):
    monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "hub-secret-2026")
    monkeypatch.setattr(settings, "RGONE_PUBLIC_URL", "http://one.rg")

    emp = db_session.query(Employee).filter(Employee.emp_no == "06700956").first()
    if emp is None:
        emp = Employee(emp_no="06700956", name="张三", department="金融科技部", is_active=True)
        db_session.add(emp)
    else:
        emp.name = "张三"
        emp.department = "金融科技部"
        emp.is_active = True
    db_session.commit()

    res = client.post(
        "/api/v1/shares/internal/create",
        headers={"X-Internal-Secret": "hub-secret-2026"},
        json={
            "emp_no": "06700956",
            "title": "批处理巡检报告",
            "description": "昨日失败任务汇总",
            "payload": _sample_payload(),
        },
    )
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["short_code"]
    assert data["share_url"] == f"http://one.rg/s/{data['short_code']}"
    assert data["emp_no"] == "06700956"
    assert data["emp_name"] == "张三"
    assert data["department"] == "金融科技部"


def test_share_ssr_route_injects_escaped_meta_and_hides_revoked(client, db_session, emp_headers, monkeypatch):
    monkeypatch.setattr(settings, "RGONE_PUBLIC_URL", "https://zy.rgrcb.com:9540")
    res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={
            "title": '信贷<script>alert(1)</script> & "复盘"',
            "description": "",
            "payload": _sample_payload(markdown="## 核心结论\n\n[[RGONE_CHART:chart-1]]\n\n全行**普惠贷款**余额增长 `12.5%`。"),
        },
    )
    assert res.status_code == 201
    code = res.json()["short_code"]

    html_res = client.get(f"/s/{code}")
    assert html_res.status_code == 200
    body = html_res.text
    assert "<script>alert(1)</script>" not in body
    assert "信贷&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;复盘&quot;" in body
    assert 'property="og:image" content="https://zy.rgrcb.com:9540/share-logo.png"' in body
    assert "[[RGONE_CHART:chart-1]]" not in body
    assert "全行普惠贷款余额增长 12.5%" in body

    # 撤销后回退默认 Meta，不泄漏已下架标题
    client.patch(f"/api/v1/shares/{code}", headers=emp_headers, json={"is_revoked": True})
    revoked_html = client.get(f"/s/{code}")
    assert revoked_html.status_code == 200
    assert "<title>One工作台</title>" in revoked_html.text
    assert "普惠贷款" not in revoked_html.text


def test_share_public_url_overrides_and_falls_back(client, emp_headers, monkeypatch):
    monkeypatch.setattr(settings, "RGONE_PUBLIC_URL", "http://one.rg")
    monkeypatch.setattr(settings, "RGONE_SHARE_PUBLIC_URL", "https://zy.rgrcb.com:9540/")

    res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={"title": "外网分享域名测试", "payload": _sample_payload()},
    )
    assert res.status_code == 201
    code = res.json()["short_code"]
    assert res.json()["share_url"] == f"http://one.rg/s/{code}"
    assert res.json()["external_share_url"] == f"https://zy.rgrcb.com:9540/s/{code}"

    # SSR 元数据 og:image 仍指向外网域名
    ssr = client.get(f"/s/{code}")
    assert ssr.status_code == 200
    assert 'property="og:image" content="https://zy.rgrcb.com:9540/share-logo.png"' in ssr.text

    # 留空 RGONE_SHARE_PUBLIC_URL 时两者均回退 RGONE_PUBLIC_URL
    monkeypatch.setattr(settings, "RGONE_SHARE_PUBLIC_URL", "")
    mine = client.get("/api/v1/shares/mine", headers=emp_headers)
    assert mine.status_code == 200
    matched = next(item for item in mine.json()["items"] if item["short_code"] == code)
    assert matched["share_url"] == f"http://one.rg/s/{code}"
    assert matched["external_share_url"] == f"http://one.rg/s/{code}"

    # 仅配置 RGONE_SHARE_PUBLIC_URL、留空 RGONE_PUBLIC_URL 时两者均回退外网域名
    monkeypatch.setattr(settings, "RGONE_PUBLIC_URL", "")
    monkeypatch.setattr(settings, "RGONE_SHARE_PUBLIC_URL", "https://zy.rgrcb.com:9540/")
    mine_ext = client.get("/api/v1/shares/mine", headers=emp_headers)
    assert mine_ext.status_code == 200
    matched_ext = next(item for item in mine_ext.json()["items"] if item["short_code"] == code)
    assert matched_ext["share_url"] == f"https://zy.rgrcb.com:9540/s/{code}"
    assert matched_ext["external_share_url"] == f"https://zy.rgrcb.com:9540/s/{code}"


def test_share_cover_jpg_renders_caches_revokes_and_protects_login_scope(client, emp_headers, tmp_path, monkeypatch):
    from io import BytesIO
    from PIL import Image
    from backend.app.services import share_cover_service

    monkeypatch.setattr(settings, "DEPLOYMENT_DATA_DIR", tmp_path)

    res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={
            "title": "📈 2026年Q2对公贷款结构分析报告",
            "description": "全行对公贷款余额稳健增长，制造业占比显著提升。",
            "payload": _sample_payload(),
        },
    )
    assert res.status_code == 201
    code = res.json()["short_code"]

    render_calls = 0
    orig_gen = share_cover_service.generate_cover_jpeg_bytes

    def spy_gen(*args, **kwargs):
        nonlocal render_calls
        render_calls += 1
        return orig_gen(*args, **kwargs)

    monkeypatch.setattr(share_cover_service, "generate_cover_jpeg_bytes", spy_gen)

    first = client.get(f"/s/{code}/cover.jpg")
    assert first.status_code == 200
    assert first.headers["content-type"].startswith("image/jpeg")
    assert first.content.startswith(b"\xff\xd8\xff")
    with Image.open(BytesIO(first.content)) as im:
        assert im.size == (1068, 455)
    assert render_calls == 1

    cache_file = settings.deployment_data_dir / "share_covers" / f"{code}.jpg"
    assert cache_file.is_file()

    # 二次请求命中磁盘缓存，不再重绘
    second = client.get(f"/s/{code}/cover.jpg")
    assert second.status_code == 200
    assert second.content == first.content
    assert render_calls == 1

    # 修改标题后，旧缓存失效并重新生成新封面
    title_patch = client.patch(
        f"/api/v1/shares/{code}",
        headers=emp_headers,
        json={"title": "2026年Q3零售存款结构分析报告"},
    )
    assert title_patch.status_code == 200
    assert not cache_file.exists()

    after_title = client.get(f"/s/{code}/cover.jpg")
    assert after_title.status_code == 200
    assert after_title.content != first.content
    assert render_calls == 2
    assert cache_file.is_file()

    # 将 access_scope 从 public 收紧为 login 后，旧缓存失效并重绘脱敏封面
    scope_patch = client.patch(
        f"/api/v1/shares/{code}",
        headers=emp_headers,
        json={"access_scope": "login"},
    )
    assert scope_patch.status_code == 200
    assert not cache_file.exists()

    after_scope = client.get(f"/s/{code}/cover.jpg")
    assert after_scope.status_code == 200
    assert after_scope.content != after_title.content
    assert render_calls == 3

    # 撤销后返回 404（并清理缓存）
    client.patch(f"/api/v1/shares/{code}", headers=emp_headers, json={"is_revoked": True})
    assert not cache_file.exists()
    revoked_cov = client.get(f"/s/{code}/cover.jpg")
    assert revoked_cov.status_code == 404

    # login 权限快照不泄露正文或说明摘要
    login_res = client.post(
        "/api/v1/shares",
        headers=emp_headers,
        json={
            "title": "内部敏感经营简报",
            "description": "机密财务指标：9999万元",
            "access_scope": "login",
            "payload": _sample_payload(markdown="机密核心客户清单：A公司"),
        },
    )
    assert login_res.status_code == 201
    login_code = login_res.json()["short_code"]

    captured_subtitles = []

    def capture_gen(*args, **kwargs):
        captured_subtitles.append(kwargs.get("subtitle", ""))
        return orig_gen(*args, **kwargs)

    monkeypatch.setattr(share_cover_service, "generate_cover_jpeg_bytes", capture_gen)
    login_cov = client.get(f"/s/{login_code}/cover.jpg")
    assert login_cov.status_code == 200
    assert captured_subtitles == ["请登录 One工作台 查看完整交互图表与明细"]
    assert "机密" not in captured_subtitles[0]
