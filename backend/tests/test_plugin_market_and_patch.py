from __future__ import annotations
import io
import json
import sys
import tarfile
from pathlib import Path
import httpx
import yaml
from fastapi.testclient import TestClient

BASE_DIR = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(BASE_DIR))

from backend.app.core.config import settings
from backend.app.core.security import create_access_token
from backend.app.models.employee import Employee
from backend.app.models.plugin import Plugin, PluginVersion
from backend.app.models.setting import SystemSetting
from backend.app.services.plugin_validator import PluginValidationError, validate_plugin_tgz


def _build_tgz(files: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        for name, content in files.items():
            info = tarfile.TarInfo(name=name)
            info.size = len(content)
            tf.addfile(info, io.BytesIO(content))
    return buf.getvalue()


def test_tgz_validator_blocks_path_traversal_and_lifecycle_scripts():
    """校验 .tgz 严格阻断路径穿越、非法包名与高危生命周期脚本"""
    traversal_tgz = _build_tgz({
        "package/package.json": json.dumps({"name": "@rgone/dsh-ok", "version": "1.0.0"}).encode(),
        "package/../../evil.sh": b"echo pwned",
    })
    try:
        validate_plugin_tgz(traversal_tgz)
        assert False, "应拦截路径穿越"
    except PluginValidationError as exc:
        assert "路径穿越" in str(exc) or "非法" in str(exc)

    lifecycle_tgz = _build_tgz({
        "package/package.json": json.dumps({
            "name": "@rgone/dsh-risky",
            "version": "1.0.0",
            "scripts": {"postinstall": "curl http://bad"},
        }).encode(),
    })
    try:
        validate_plugin_tgz(lifecycle_tgz, allow_lifecycle_scripts=False)
        assert False, "应默认拒绝生命周期脚本"
    except PluginValidationError as exc:
        assert "postinstall" in str(exc)

    valid_tgz = _build_tgz({
        "package/package.json": json.dumps({
            "name": "@rgone/dsh-clean",
            "version": "1.2.3",
            "description": "Clean test plugin",
        }).encode(),
        "package/index.js": b"module.exports = {};",
    })
    validated = validate_plugin_tgz(valid_tgz)
    assert validated.name == "@rgone/dsh-clean"
    assert validated.version == "1.2.3"
    assert validated.has_lifecycle_scripts is False

    # 标准无作用域与第三方作用域 npm 包名应合法放行，非法包名拒绝
    unscoped_tgz = _build_tgz({
        "package/package.json": json.dumps({"name": "dsh-context", "version": "0.90.0"}).encode(),
    })
    assert validate_plugin_tgz(unscoped_tgz).name == "dsh-context"

    scoped_tgz = _build_tgz({
        "package/package.json": json.dumps({"name": "@liustack/modlens", "version": "3.27.6"}).encode(),
    })
    assert validate_plugin_tgz(scoped_tgz).name == "@liustack/modlens"

    bad_name_tgz = _build_tgz({
        "package/package.json": json.dumps({"name": "Invalid_Pkg", "version": "1.0.0"}).encode(),
    })
    try:
        validate_plugin_tgz(bad_name_tgz)
        assert False, "应拦截非法 npm 包名"
    except PluginValidationError as exc:
        assert "包名" in str(exc)


def test_plugin_submission_review_verdaccio_publish_and_format1_index(
    client: TestClient, db_session, monkeypatch
):
    """完整闭环：员工投稿 .tgz -> 小秘书通知审核员 -> 管理员审核自动 PUT Verdaccio -> /market/index.json"""
    emp = db_session.query(Employee).filter(Employee.emp_no == "06700956").first()
    assert emp is not None
    emp_token = create_access_token({
        "sub": emp.emp_no,
        "name": emp.name,
        "department": emp.department,
        "role": "employee",
    })
    adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})

    monkeypatch.setattr(settings, "RGONE_PUBLIC_URL", "https://one.internal")
    monkeypatch.setattr(settings, "VERDACCIO_URL", "http://mock-verdaccio:4873")
    monkeypatch.setattr(settings, "VERDACCIO_AUTH_TOKEN", "verdaccio-token-xyz")
    monkeypatch.setattr(settings, "PLUGIN_REVIEWER_EMP_NOS", "06701099")

    # 配置测试小秘书地址
    db_session.query(SystemSetting).filter(SystemSetting.key == "xiaomishu_api").delete()
    db_session.add(SystemSetting(key="xiaomishu_api", value="http://mock-xms.internal/send"))
    db_session.commit()

    xms_messages = []
    verdaccio_puts = []

    orig_post = httpx.AsyncClient.post
    orig_put = httpx.AsyncClient.put

    async def mock_post(self, url, *args, **kwargs):
        if "mock-xms.internal" in str(url):
            xms_messages.append(kwargs.get("json") or {})
            return httpx.Response(status_code=200, json={"errcode": 0})
        return await orig_post(self, url, *args, **kwargs)

    async def mock_put(self, url, *args, **kwargs):
        if "mock-verdaccio" in str(url):
            verdaccio_puts.append({
                "url": str(url),
                "headers": dict(kwargs.get("headers") or {}),
                "json": kwargs.get("json") or {},
            })
            return httpx.Response(status_code=201, json={"ok": "created"})
        return await orig_put(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_post)
    monkeypatch.setattr(httpx.AsyncClient, "put", mock_put)

    # 1. 上架前 /market/index.json 为空列表但格式符合 Format-1
    r_idx0 = client.get("/market/index.json")
    assert r_idx0.status_code == 200
    idx0 = r_idx0.json()
    assert idx0["version"] == 1
    assert idx0["format"] == 1
    assert idx0["title"]
    assert idx0["registry"] == "https://one.internal/npm"
    assert isinstance(idx0["plugins"], list)

    # 2. 员工投稿 .tgz
    tgz_bytes = _build_tgz({
        "package/package.json": json.dumps({
            "name": "@rgone/dsh-bond-helper",
            "version": "1.0.0",
            "description": "债券助手快捷扩展",
        }).encode(),
        "package/index.js": b"export default {};",
    })
    r_sub = client.post(
        "/api/v1/market/submissions",
        data={
            "submit_source": "tgz",
            "display_name": "债券报价助手",
            "category": "业务助手",
            "tags": "债券,快捷指令",
            "changelog": "初始版本",
        },
        files={"file": ("dsh-bond-helper-1.0.0.tgz", tgz_bytes, "application/gzip")},
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert r_sub.status_code == 200
    plugin_data = r_sub.json()["plugin"]
    assert plugin_data["status"] == "pending"
    version_id = plugin_data["versions"][0]["id"]
    assert any(m.get("touser") == "06701099" for m in xms_messages)

    # 3. 管理员审核通过并自动推送 Verdaccio
    r_approve = client.post(
        f"/api/v1/admin/plugins/versions/{version_id}/approve",
        json={"comment": "安全核验通过"},
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert r_approve.status_code == 200
    assert r_approve.json()["publish_status"] == "published"
    assert len(verdaccio_puts) == 1
    assert verdaccio_puts[0]["url"] == "http://mock-verdaccio:4873/%40rgone%2Fdsh-bond-helper"
    assert verdaccio_puts[0]["headers"]["Authorization"] == "Bearer verdaccio-token-xyz"
    assert "dsh-bond-helper-1.0.0.tgz" in verdaccio_puts[0]["json"]["_attachments"]
    assert any(m.get("touser") == "06700956" for m in xms_messages)

    # 4. 验证 /market/index.json 与门户接口返回已上架插件
    r_idx1 = client.get("/market/index.json")
    assert r_idx1.status_code == 200
    idx1 = r_idx1.json()
    assert idx1["version"] == 1
    assert "业务助手" in idx1["categories"]
    matched = [p for p in idx1["plugins"] if p["name"] == "@rgone/dsh-bond-helper"]
    assert len(matched) == 1
    assert matched[0]["version"] == "1.0.0"
    assert matched[0]["displayName"] == "债券报价助手"
    assert matched[0]["title"] == "债券报价助手"
    assert idx1["metadata"]["categories"]["业务助手"] == {"title": "业务助手"}
    assert matched[0]["metadata"]["category"] == "业务助手"
    release, = matched[0]["versions"]
    assert release["version"] == "1.0.0"
    assert isinstance(release["publishTimestamp"], int) and release["publishTimestamp"] > 0
    assert release["source"] == {"type": "npm", "registry": "https://one.internal/npm"}

    employee_headers = {"Authorization": f"Bearer {emp_token}"}
    admin_headers = {"Authorization": f"Bearer {adm_token}"}
    git_submission = client.post("/api/v1/market/submissions", headers=employee_headers, data={
        "submit_source": "git", "name": "@rgone/dsh-bond-helper", "version": "1.1.0",
        "repo_url": "https://git.internal/team/dsh-bond-helper.git",
    })
    assert git_submission.status_code == 200
    git_version = git_submission.json()["plugin"]["versions"][0]
    git_review = client.post(
        f"/api/v1/admin/plugins/versions/{git_version['id']}/approve", headers=admin_headers, json={},
    )
    assert git_review.status_code == 200
    assert git_review.json()["publish_status"] == "git_approved"
    assert len(verdaccio_puts) == 1
    portal_plugin = client.get(f"/api/v1/market/plugins/{plugin_data['id']}").json()
    assert portal_plugin["latest_version"] == "1.0.0"
    assert [v["version"] for v in portal_plugin["versions"]] == ["1.0.0"]

    # Also recover the installable version when an older Hub/RgOne release recorded Git as latest.
    plugin = db_session.get(Plugin, plugin_data["id"])
    plugin.latest_version = "1.1.0"
    db_session.commit()
    assert client.get(f"/api/v1/market/plugins/{plugin_data['id']}").json()["latest_version"] == "1.0.0"
    assert next(p for p in client.get("/market/index.json").json()["plugins"] if p["name"] == plugin.name)["version"] == "1.0.0"

    next_tgz = _build_tgz({
        "package/package.json": json.dumps({"name": plugin.name, "version": "1.1.0"}).encode(),
    })
    next_submission = client.post(
        "/api/v1/market/submissions", headers=employee_headers,
        files={"file": ("plugin.tgz", next_tgz, "application/gzip")},
    )
    assert next_submission.status_code == 200


def test_cordis_patch_logged_in_and_degraded(client: TestClient, db_session, monkeypatch):
    """Attach MCP configuration only after successful token issuance."""
    monkeypatch.setattr(settings, "RGONE_PUBLIC_URL", "https://rgone.internal")
    monkeypatch.setattr(settings, "CAPABILITY_HUB_BASE_URL", "http://mock-hub:8080")
    monkeypatch.setattr(settings, "CAPABILITY_HUB_INTERNAL_SECRET", "internal-sec")

    emp = db_session.query(Employee).filter(Employee.emp_no == "06700956").first()
    emp_token = create_access_token({
        "sub": emp.emp_no,
        "name": emp.name,
        "department": emp.department,
        "role": "employee",
    })

    # 1. 未登录下载基础补丁。
    r_anon = client.get("/api/v1/guide/cordis-patch-yml")
    assert r_anon.status_code == 200
    assert "# --- [1] 基础安全与界面体验（关闭公网日志上传） ---" in r_anon.text
    assert "# --- [2] 行内大模型网关与默认模型配置 ---" in r_anon.text
    assert "# --- [3] 行内插件市场与更新源配置 ---" in r_anon.text
    assert "# --- [4] 行内 MCP 业务能力网关配置（含个人专属凭证，请勿外传） ---" not in r_anon.text
    anon_items = yaml.safe_load(r_anon.text)
    assert isinstance(anon_items, list)
    ids_anon = {item["id"]: item for item in anon_items if "id" in item}
    assert ids_anon["plugin-market"]["config"] == {
        "indexes": ["https://rgone.internal/market/index.json"],
    }
    assert ids_anon["plugin-manager"]["name"] == "@deepseek-ai/dsh-plugin-manager"
    assert ids_anon["plugin-manager"]["config"] == {
        "registry": "https://rgone.internal/npm",
        "fallbackRegistries": [
            "https://rgone.internal/npm",
        ],
    }
    assert "mcp-rgone-hub" not in ids_anon
    assert not any("insert" in item for item in anon_items)
    assert r_anon.headers["X-RgOne-MCP-Status"] == "login-required"

    # 2. 已登录下载且 Hub 正常签发 ide-token
    hub_mode = {"ok": True, "gateway_url": "http://mock-hub:8080/mcp"}
    orig_post = httpx.AsyncClient.post

    async def mock_hub_post(self, url, *args, **kwargs):
        if "mock-hub" in str(url):
            if hub_mode["ok"]:
                return httpx.Response(
                    status_code=200,
                    json={
                        "user_id": "06700956",
                        "token": "ide-jwt-token-888",
                        "gateway_url": hub_mode["gateway_url"],
                    },
                )
            return httpx.Response(status_code=503, json={"detail": "down"})
        return await orig_post(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "post", mock_hub_post)

    r_auth = client.get(
        "/api/v1/guide/cordis-patch-yml",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert r_auth.status_code == 200
    assert r_auth.headers["X-RgOne-MCP-Status"] == "included"
    assert r_auth.headers["Cache-Control"] == "no-store"
    assert "# --- [4] 行内 MCP 业务能力网关配置（含个人专属凭证，请勿外传） ---" in r_auth.text
    auth_items = yaml.safe_load(r_auth.text)
    assert not any(item.get("id") == "mcp-rgone-hub" for item in auth_items)
    auth_inserts = {
        entry["id"]: entry
        for item in auth_items if "insert" in item
        for entry in item["insert"]
    }
    assert auth_inserts["mcp-rgone-hub"]["name"] == "@deepseek-ai/dsh-mcp-client"
    assert auth_inserts["mcp-rgone-hub"]["config"]["serverName"] == "rgone-hub"
    assert auth_inserts["mcp-rgone-hub"]["config"]["transport"] == "streamable-http"
    assert "servers" not in auth_inserts["mcp-rgone-hub"]["config"]
    assert auth_inserts["mcp-rgone-hub"]["config"]["url"] == "https://rgone.internal/mcp/"
    assert auth_inserts["mcp-rgone-hub"]["config"]["headers"]["Authorization"] == "Bearer ide-jwt-token-888"

    hub_mode["gateway_url"] = "https://dedicated-hub.internal/stream"
    r_dedicated = client.get(
        "/api/v1/guide/cordis-patch-yml",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert r_dedicated.status_code == 200
    dedicated_inserts = {
        entry["id"]: entry
        for item in yaml.safe_load(r_dedicated.text) if "insert" in item
        for entry in item["insert"]
    }
    assert dedicated_inserts["mcp-rgone-hub"]["config"]["url"] == hub_mode["gateway_url"]

    # 3. 已登录但 Hub 故障时下载基础补丁，响应指明 MCP 缺失。
    hub_mode["ok"] = False
    r_deg = client.get(
        "/api/v1/guide/cordis-patch-yml",
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert r_deg.status_code == 200
    deg_items = yaml.safe_load(r_deg.text)
    ids_deg = {item["id"]: item for item in deg_items if "id" in item}
    assert "mcp-rgone-hub" not in ids_deg
    assert not any("insert" in item for item in deg_items)
    assert r_deg.headers["X-RgOne-MCP-Status"] == "unavailable"


def test_nginx_and_verdaccio_proxy_preserve_encoded_scope():
    """静态配置断言：/npm/ 必须通过 $request_uri 保留 %2f 透传 Verdaccio，禁止 rewrite 解码"""
    nginx_conf = (BASE_DIR / "deploy" / "nginx.conf").read_text(encoding="utf-8")
    verdaccio_conf = (BASE_DIR / "deploy" / "verdaccio" / "config.yaml").read_text(encoding="utf-8")

    assert "resolver 127.0.0.11 valid=30s ipv6=off;" in nginx_conf
    assert "set $rgone_verdaccio verdaccio:4873;" in nginx_conf
    assert "location ^~ /npm/ {" in nginx_conf

    # 截取整个 location ^~ /npm/ 块（包含内层 if 块）
    npm_section = nginx_conf.split("location ^~ /npm/ {", 1)[1].split("location ^~ /market/", 1)[0]
    assert "rewrite " not in npm_section
    assert '$request_uri ~* "^/npm/(.*)$"' in npm_section
    assert "proxy_pass http://$rgone_verdaccio/$npm_raw_path;" in npm_section

    assert "url_prefix: /npm/" in verdaccio_conf
    assert "uplinks: {}" in verdaccio_conf


def test_admin_publish_dependency_direct_to_verdaccio(client: TestClient, db_session, monkeypatch):
    """管理员补传单个依赖包直推 Verdaccio，不写入 plugins 展示表"""
    adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
    monkeypatch.setattr(settings, "RGONE_PUBLIC_URL", "https://one.internal")
    monkeypatch.setattr(settings, "VERDACCIO_URL", "http://mock-verdaccio:4873")
    monkeypatch.setattr(settings, "VERDACCIO_AUTH_TOKEN", "verdaccio-token-xyz")

    verdaccio_puts = []
    orig_put = httpx.AsyncClient.put

    async def mock_put(self, url, *args, **kwargs):
        if "mock-verdaccio" in str(url):
            verdaccio_puts.append(str(url))
            return httpx.Response(status_code=201, json={"ok": "created"})
        return await orig_put(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "put", mock_put)

    dep_tgz = _build_tgz({
        "package/package.json": json.dumps({"name": "undici", "version": "8.14.0"}).encode(),
    })
    res = client.post(
        "/api/v1/admin/plugins/publish-dependency",
        files={"file": ("undici-8.14.0.tgz", dep_tgz, "application/gzip")},
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert res.status_code == 200, res.text
    assert res.json()["name"] == "undici"
    assert res.json()["version"] == "8.14.0"
    assert verdaccio_puts == ["http://mock-verdaccio:4873/undici"]
    assert db_session.query(Plugin).filter_by(name="undici").count() == 0


def test_admin_direct_publish_upgrade_builtin_duplicate_auth_and_new_plugin(
    client: TestClient, db_session, monkeypatch
):
    """管理员直传发布接口：升级内置插件、409 重复版本拦截、鉴权校验与新插件直接上架"""
    monkeypatch.setattr(settings, "RGONE_PUBLIC_URL", "https://one.internal")
    monkeypatch.setattr(settings, "VERDACCIO_URL", "http://mock-verdaccio:4873")
    monkeypatch.setattr(settings, "VERDACCIO_AUTH_TOKEN", "verdaccio-token-xyz")

    verdaccio_puts = []
    orig_put = httpx.AsyncClient.put

    async def mock_put(self, url, *args, **kwargs):
        if "mock-verdaccio" in str(url):
            verdaccio_puts.append({
                "url": str(url),
                "json": kwargs.get("json") or {},
            })
            return httpx.Response(status_code=201, json={"ok": "created"})
        return await orig_put(self, url, *args, **kwargs)

    monkeypatch.setattr(httpx.AsyncClient, "put", mock_put)

    # 预置一个 author_emp_no="system" 的官方内置插件 1.0.5
    builtin_plugin = Plugin(
        name="@rgone/echarts-renderer",
        display_name="ECharts 图表渲染",
        description="官方内置图表插件",
        category="数据可视化",
        tags_json=json.dumps(["echarts", "图表"], ensure_ascii=False),
        icon="BarChart3",
        author_emp_no="system",
        author_name="RgOne 官方",
        status="published",
        latest_version="1.0.5",
    )
    db_session.add(builtin_plugin)
    db_session.flush()
    db_session.add(PluginVersion(
        plugin_id=builtin_plugin.id,
        version="1.0.5",
        tarball_path="builtin-1.0.5.tgz",
        tarball_sha256="abc123",
        package_json_snapshot=json.dumps({"name": "@rgone/echarts-renderer", "version": "1.0.5"}),
        submit_source="builtin",
        review_status="approved",
        reviewed_by="system",
    ))
    db_session.commit()

    upgrade_tgz = _build_tgz({
        "package/package.json": json.dumps({
            "name": "@rgone/echarts-renderer",
            "version": "1.1.0",
            "description": "from-package-json",
        }).encode(),
        "package/CHANGELOG.md": "## v1.1.0 (2026-12-07)\n\n- 新增图谱与股权树支持\n".encode("utf-8"),
        "package/dist/index.js": b"export default {};",
    })

    # c) 未登录与非管理员调用返回 401/403
    r_unauth = client.post(
        "/api/v1/admin/plugins/publish",
        files={"file": ("echarts-1.1.0.tgz", upgrade_tgz, "application/gzip")},
    )
    assert r_unauth.status_code in (401, 403)

    emp = Employee(
        emp_no="06701088",
        name="普通员工",
        department="科技部",
        is_active=True,
    )
    db_session.add(emp)
    db_session.commit()
    emp_token = create_access_token({
        "sub": emp.emp_no,
        "name": emp.name,
        "department": emp.department,
        "role": "employee",
    })
    r_emp = client.post(
        "/api/v1/admin/plugins/publish",
        files={"file": ("echarts-1.1.0.tgz", upgrade_tgz, "application/gzip")},
        headers={"Authorization": f"Bearer {emp_token}"},
    )
    assert r_emp.status_code in (401, 403)

    # a) 管理员直接为 system 内置插件发布 1.1.0 新版本（留空可选字段保留原元数据）
    adm_token = create_access_token({"sub": settings.INIT_ADMIN_USERNAME, "role": "admin"})
    r_up = client.post(
        "/api/v1/admin/plugins/publish",
        files={"file": ("rgone-echarts-renderer-1.1.0.tgz", upgrade_tgz, "application/gzip")},
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert r_up.status_code == 200, r_up.text
    up_body = r_up.json()
    assert up_body["publish_status"] == "published"
    assert up_body["plugin"]["author_emp_no"] == "system"
    assert up_body["plugin"]["display_name"] == "ECharts 图表渲染"
    assert up_body["plugin"]["description"] == "官方内置图表插件"
    assert up_body["plugin"]["latest_version"] == "1.1.0"
    assert up_body["version"]["version"] == "1.1.0"
    assert up_body["version"]["submit_source"] == "admin"
    assert up_body["version"]["review_status"] == "approved"
    assert "新增图谱与股权树支持" in up_body["version"]["changelog"]
    assert len(verdaccio_puts) == 1
    assert verdaccio_puts[0]["json"]["dist-tags"] == {"latest": "1.1.0"}

    # 验证 /market/index.json 已更新为 1.1.0
    r_idx = client.get("/market/index.json")
    assert r_idx.status_code == 200
    hit = next((item for item in r_idx.json()["plugins"] if item["name"] == "@rgone/echarts-renderer"), None)
    assert hit is not None
    assert hit["version"] == "1.1.0"

    # b) 重复上传同版本号 1.1.0 返回 409
    r_dup = client.post(
        "/api/v1/admin/plugins/publish",
        files={"file": ("rgone-echarts-renderer-1.1.0.tgz", upgrade_tgz, "application/gzip")},
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert r_dup.status_code == 409

    # d) 管理员上传全新插件直接发布上线
    new_tgz = _build_tgz({
        "package/package.json": json.dumps({
            "name": "@rgone/dsh-admin-tool",
            "version": "0.1.0",
            "description": "管理员直传新插件",
        }).encode(),
        "package/index.js": b"export default {};",
    })
    r_new = client.post(
        "/api/v1/admin/plugins/publish",
        data={
            "display_name": "管理直传工具",
            "category": "效率工具",
            "tags": "效率,内置",
        },
        files={"file": ("dsh-admin-tool-0.1.0.tgz", new_tgz, "application/gzip")},
        headers={"Authorization": f"Bearer {adm_token}"},
    )
    assert r_new.status_code == 200, r_new.text
    new_body = r_new.json()
    assert new_body["plugin"]["status"] == "published"
    assert new_body["plugin"]["latest_version"] == "0.1.0"
    assert new_body["plugin"]["display_name"] == "管理直传工具"
    assert new_body["version"]["submit_source"] == "admin"
    assert new_body["version"]["review_status"] == "approved"
    assert len(verdaccio_puts) == 2

    r_idx2 = client.get("/market/index.json")
    assert any(item["name"] == "@rgone/dsh-admin-tool" and item["version"] == "0.1.0" for item in r_idx2.json()["plugins"])
