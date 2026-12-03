import hashlib
import io
import json
import tarfile
from pathlib import Path
from unittest.mock import AsyncMock

import httpx
import pytest

from backend.app.core.config import settings
from backend.app.core.security import create_access_token
from backend.app.models.plugin import Plugin, PluginVersion
from backend.app.services.plugin_validator import extract_version_changelog
from backend.app.services.verdaccio_publisher import VerdaccioPublisher

SYNC = "/api/v1/admin/plugins/sync-builtin"


def auth(subject, role):
    return {"Authorization": f"Bearer {create_access_token({'sub': subject, 'role': role})}"}


@pytest.fixture
def admin():
    return auth(settings.INIT_ADMIN_USERNAME, "admin")


@pytest.fixture
def artifact_dir(tmp_path, monkeypatch):
    directory = tmp_path / "artifacts"
    directory.mkdir()
    monkeypatch.setattr(settings, "BUILTIN_PLUGINS_DIR", str(directory))
    monkeypatch.setattr(settings, "STORAGE_PLUGINS_DIR", str(tmp_path / "published"))
    monkeypatch.setattr(settings, "VERDACCIO_URL", "http://verdaccio.test:4873")
    return directory


@pytest.fixture
def publisher(monkeypatch):
    publisher = AsyncMock(return_value=(True, "published"))
    monkeypatch.setattr(VerdaccioPublisher, "publish_tarball", publisher)
    return publisher


def artifact(directory, slug, version="1.0.0", scripts=None, description="A builtin test package"):
    name = f"@rgone/{slug}"
    filename = f"rgone-{slug}-{version}.tgz"
    package = {"name": name, "version": version, "description": description, "scripts": scripts or {}}
    encoded = json.dumps(package).encode()
    file = directory / filename
    with tarfile.open(file, "w:gz") as archive:
        member = tarfile.TarInfo("package/package.json")
        member.size = len(encoded)
        archive.addfile(member, io.BytesIO(encoded))
    return {
        "name": name, "version": version, "file": filename, "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
        "display_name": slug, "category": "测试", "tags": ["官方"], "icon": "Puzzle", "sort_weight": 10,
    }


def manifest(directory, *packages):
    (directory / "manifest.json").write_text(json.dumps({"plugins": packages}), encoding="utf-8")


def sync(client, admin):
    response = client.post(SYNC, headers=admin)
    assert response.status_code == 200, response.text
    return response.json()


def records(db, entry):
    db.expire_all()
    plugin = db.query(Plugin).filter_by(name=entry["name"]).one()
    version = db.query(PluginVersion).filter_by(plugin_id=plugin.id, version=entry["version"]).one()
    return plugin, version


def test_publish_and_skip_identical_or_conflicting_version(client, admin, db_session, artifact_dir, publisher):
    entry = artifact(artifact_dir, "builtin-idempotent")
    manifest(artifact_dir, entry)
    assert sync(client, admin)["synced"] == ["@rgone/builtin-idempotent@1.0.0"]
    plugin, version = records(db_session, entry)
    assert (plugin.status, plugin.latest_version, plugin.author_emp_no) == ("published", "1.0.0", "system")
    assert (version.review_status, version.submit_source, version.reviewed_by) == ("approved", "builtin", "system")
    assert version.published_at and version.tarball_sha256 == entry["sha256"]
    assert Path(version.tarball_path).read_bytes() == (artifact_dir / entry["file"]).read_bytes()
    assert publisher.await_args.kwargs["public_registry_url"].endswith("/npm")
    assert sync(client, admin)["skipped"][0]["reason"] == "already_synced"

    replacement = artifact(artifact_dir, "builtin-idempotent", description="Different bytes")
    manifest(artifact_dir, replacement)
    assert sync(client, admin)["skipped"][0]["reason"] == "version_conflict"
    assert publisher.await_count == 1
    assert records(db_session, entry)[1].tarball_sha256 == entry["sha256"]


def test_registry_conflict_backfills_database(client, admin, db_session, artifact_dir, monkeypatch):
    entry = artifact(artifact_dir, "builtin-existing-registry")
    manifest(artifact_dir, entry)
    requests = []

    def registry(request):
        requests.append(request)
        return httpx.Response(409, json={"error": "version already exists"})

    async_client = httpx.AsyncClient
    monkeypatch.setattr(
        "backend.app.services.verdaccio_publisher.httpx.AsyncClient",
        lambda **kwargs: async_client(transport=httpx.MockTransport(registry), **kwargs),
    )
    assert sync(client, admin)["synced"] == ["@rgone/builtin-existing-registry@1.0.0"]
    assert len(requests) == 1 and requests[0].method == "PUT"
    assert records(db_session, entry)[1].review_status == "approved"


def test_invalid_and_unlisted_packages_do_not_block_publish(client, admin, db_session, artifact_dir, publisher):
    invalid = artifact(artifact_dir, "builtin-invalid", scripts={"postinstall": "echo unexpected"})
    good = artifact(artifact_dir, "builtin-good")
    unlisted = artifact(artifact_dir, "builtin-unlisted")
    manifest(artifact_dir, invalid, good)
    result = sync(client, admin)
    assert result["failed"][0]["file"] == invalid["file"]
    assert result["synced"] == ["@rgone/builtin-good@1.0.0"]
    assert publisher.await_args.kwargs["package_name"] == good["name"]
    assert db_session.query(Plugin).filter(Plugin.name.in_([invalid["name"], unlisted["name"]])).count() == 0


def test_deprecated_and_latest_version_are_preserved(client, admin, db_session, artifact_dir, publisher):
    stable = artifact(artifact_dir, "builtin-deprecated", "1.10.0")
    manifest(artifact_dir, stable)
    assert sync(client, admin)["synced"]
    plugin, _ = records(db_session, stable)
    plugin.status = "deprecated"
    db_session.commit()

    prerelease = artifact(artifact_dir, "builtin-deprecated", "1.10.0-rc.2")
    upgrade = artifact(artifact_dir, "builtin-deprecated", "2.0.0")
    manifest(artifact_dir, prerelease)
    assert sync(client, admin)["synced"]
    assert records(db_session, prerelease)[0].latest_version == "1.10.0"
    assert publisher.await_args.kwargs["dist_tag"] == "builtin"

    manifest(artifact_dir, upgrade)
    assert sync(client, admin)["synced"]
    plugin, version = records(db_session, upgrade)
    assert (plugin.status, plugin.latest_version) == ("deprecated", "2.0.0")
    assert version.review_status == "approved"


def test_sync_publishes_dependencies_before_plugins_and_allows_whitelisted_scripts(
    client, admin, db_session, artifact_dir, publisher
):
    deps_dir = artifact_dir / "deps"
    deps_dir.mkdir()
    dep_pkg = {"name": "zod", "version": "4.6.7", "description": "Schema validation"}
    dep_bytes_io = io.BytesIO()
    with tarfile.open(fileobj=dep_bytes_io, mode="w:gz") as archive:
        encoded = json.dumps(dep_pkg).encode()
        member = tarfile.TarInfo("package/package.json")
        member.size = len(encoded)
        archive.addfile(member, io.BytesIO(encoded))
    dep_bytes = dep_bytes_io.getvalue()
    dep_file = deps_dir / "zod-4.6.7.tgz"
    dep_file.write_bytes(dep_bytes)
    dep_entry = {
        "file": "zod-4.6.7.tgz",
        "name": "zod",
        "version": "4.6.7",
        "sha256": hashlib.sha256(dep_bytes).hexdigest(),
    }

    plugin_pkg = {
        "name": "dsh-context",
        "version": "0.90.0",
        "description": "Context inspector",
        "scripts": {"prepare": "husky && tsdown"},
    }
    plugin_io = io.BytesIO()
    with tarfile.open(fileobj=plugin_io, mode="w:gz") as archive:
        encoded = json.dumps(plugin_pkg).encode()
        member = tarfile.TarInfo("package/package.json")
        member.size = len(encoded)
        archive.addfile(member, io.BytesIO(encoded))
    plugin_bytes = plugin_io.getvalue()
    plugin_file = artifact_dir / "dsh-context-0.90.0.tgz"
    plugin_file.write_bytes(plugin_bytes)
    plugin_entry = {
        "name": "dsh-context",
        "version": "0.90.0",
        "file": "dsh-context-0.90.0.tgz",
        "sha256": hashlib.sha256(plugin_bytes).hexdigest(),
        "display_name": "上下文洞察",
        "category": "效率工具",
        "tags": ["精选"],
        "icon": "Activity",
        "sort_weight": 90,
        "allow_lifecycle_scripts": True,
    }

    (artifact_dir / "manifest.json").write_text(
        json.dumps({"plugins": [plugin_entry], "dependencies": [dep_entry]}),
        encoding="utf-8",
    )

    result = sync(client, admin)
    assert result["synced"] == ["dsh-context@0.90.0"]
    assert result["failed"] == []
    published_names = [call.kwargs["package_name"] for call in publisher.await_args_list]
    assert published_names == ["zod", "dsh-context"]
    assert db_session.query(Plugin).filter_by(name="zod").count() == 0
    plugin, version = records(db_session, plugin_entry)
    assert plugin.status == "published"
    assert version.has_lifecycle_scripts is True


def test_sync_requires_admin(client, admin, artifact_dir, publisher):
    assert client.post(SYNC).status_code == 401
    assert client.post(SYNC, headers=auth("06700956", "employee")).status_code == 403
    assert sync(client, admin) == {"synced": [], "skipped": [{"reason": "无内置插件包"}], "failed": []}
    publisher.assert_not_awaited()


def test_extract_version_changelog():
    md = """# 变更日志

## v1.0.15 (2026-12-03)

- 新增快速上手提示
- 修复路由参数丢失

## 1.0.14 (2026-12-02)

- 初始版本
"""
    assert extract_version_changelog(md, "1.0.15") == "- 新增快速上手提示\n- 修复路由参数丢失"
    assert extract_version_changelog(md, "1.0.14") == "- 初始版本"
    assert extract_version_changelog(md, "9.9.9") == ""
    long_md = "## v2.0.0\n\n" + ("a" * 1200)
    extracted = extract_version_changelog(long_md, "2.0.0")
    assert len(extracted) <= 1000 and extracted.endswith("...")


def test_builtin_sync_writes_and_backfills_changelog(client, admin, db_session, artifact_dir, publisher):
    name = "@rgone/builtin-changelog"
    version = "1.0.2"
    filename = f"rgone-builtin-changelog-{version}.tgz"
    pkg_bytes = json.dumps({"name": name, "version": version, "description": "changelog test"}).encode()
    changelog_bytes = (
        "# 变更日志\n\n"
        "## v1.0.2 (2026-12-03)\n\n"
        "- 支持从内置包自动提取真实变更日志\n\n"
        "## v1.0.1 (2026-12-02)\n\n"
        "- 旧版本变更\n"
    ).encode("utf-8")

    tgz_path = artifact_dir / filename
    with tarfile.open(tgz_path, "w:gz") as archive:
        m1 = tarfile.TarInfo("package/package.json")
        m1.size = len(pkg_bytes)
        archive.addfile(m1, io.BytesIO(pkg_bytes))
        m2 = tarfile.TarInfo("package/changelog.md")
        m2.size = len(changelog_bytes)
        archive.addfile(m2, io.BytesIO(changelog_bytes))

    entry = {
        "name": name,
        "version": version,
        "file": filename,
        "sha256": hashlib.sha256(tgz_path.read_bytes()).hexdigest(),
        "display_name": "changelog-test",
        "category": "测试",
        "tags": ["官方"],
        "icon": "Puzzle",
        "sort_weight": 10,
    }
    manifest(artifact_dir, entry)

    # 1. 首次发布写入 changelog
    assert sync(client, admin)["synced"] == [f"{name}@{version}"]
    _, ver_record = records(db_session, entry)
    assert ver_record.changelog == "- 支持从内置包自动提取真实变更日志"

    # 2. 模拟历史版本 changelog 为空，再次同步时在 already_synced 分支回填
    ver_record.changelog = ""
    db_session.commit()
    res2 = sync(client, admin)
    assert res2["skipped"][0]["reason"] == "already_synced"
    _, ver_after = records(db_session, entry)
    assert ver_after.changelog == "- 支持从内置包自动提取真实变更日志"
