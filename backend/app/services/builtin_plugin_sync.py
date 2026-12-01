from __future__ import annotations

import asyncio
import json
import logging
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.models.plugin import Plugin, PluginVersion
from backend.app.services.plugin_validator import validate_plugin_tgz
from backend.app.services.verdaccio_publisher import VerdaccioPublisher

logger = logging.getLogger(__name__)
_sync_lock = asyncio.Lock()


class BuiltinArtifact(BaseModel):
    file: str
    name: str
    version: str
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    display_name: str
    category: str
    tags: list[str]
    icon: str
    sort_weight: int


def _semver_key(version: str) -> tuple:
    core, _, prerelease = version.partition("+")[0].partition("-")
    identifiers = tuple(
        (0, int(value)) if value.isascii() and value.isdecimal() else (1, value)
        for value in prerelease.split(".") if value
    )
    return tuple(map(int, core.split("."))), not prerelease, identifiers


def _persist_tarball(file: Path, contents: bytes) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = NamedTemporaryFile(dir=file.parent, delete=False)
    temp_path = Path(temporary.name)
    try:
        with temporary:
            temporary.write(contents)
        temp_path.replace(file)
    finally:
        temp_path.unlink(missing_ok=True)


async def _sync_artifact(db: Session, directory: Path, entry: BuiltinArtifact, public_base: str) -> str:
    file = directory / entry.file
    if (
        file.name != entry.file or file.suffix != ".tgz"
        or file.is_symlink() or file.resolve().parent != directory.resolve()
    ):
        raise ValueError("内置插件包路径无效")
    raw = file.read_bytes()
    package = validate_plugin_tgz(raw, allow_lifecycle_scripts=False)
    if (entry.name, entry.version, entry.sha256) != (package.name, package.version, package.sha256):
        raise ValueError("插件包与发布清单不匹配")

    plugin = db.query(Plugin).filter_by(name=package.name).one_or_none()
    version = None
    if plugin is not None:
        versions = db.query(PluginVersion).filter_by(plugin_id=plugin.id, version=package.version).all()
        if any(record.tarball_sha256 != package.sha256 for record in versions):
            logger.warning("内置插件 %s@%s 内容已变更，请递增版本号", package.name, package.version)
            return "version_conflict"
        if any(record.review_status == "approved" for record in versions):
            return "already_synced"
        version = next(iter(versions), None)

    safe_name = package.name.replace("@", "").replace("/", "-")
    storage = settings.resolved_plugins_dir.resolve()
    target = storage / safe_name / f"{safe_name}-{package.version}.tgz"
    if target.resolve() != target:
        raise ValueError("插件持久化目录无效")
    _persist_tarball(target, raw)
    update_latest = not plugin or not plugin.latest_version or (
        _semver_key(package.version) >= _semver_key(plugin.latest_version)
    )
    registry_url = f"{public_base.rstrip('/')}/npm" if public_base else None
    for delay in (0, 1.5, 3):
        if delay:
            await asyncio.sleep(delay)
        ok, message = await VerdaccioPublisher.publish_tarball(
            package_name=package.name, version=package.version, tarball_bytes=raw,
            package_json=package.package_json, public_registry_url=registry_url,
            accept_version_conflict=True, dist_tag="latest" if update_latest else "builtin",
        )
        if ok:
            break
    if not ok:
        raise RuntimeError(message)
    if message == "verdaccio_not_configured":
        raise RuntimeError("未配置 Verdaccio")

    if plugin is None:
        plugin = Plugin(name=package.name)
        db.add(plugin)
    else:
        db.refresh(plugin)
    plugin.display_name = entry.display_name
    plugin.description = package.description
    plugin.category = entry.category
    plugin.tags_json = json.dumps(entry.tags, ensure_ascii=False)
    plugin.icon = entry.icon
    plugin.sort_weight = entry.sort_weight
    plugin.author_emp_no = "system"
    plugin.author_name = "RgOne 官方"
    if plugin.status != "deprecated":
        plugin.status = "published"
    if not plugin.latest_version or _semver_key(package.version) > _semver_key(plugin.latest_version):
        plugin.latest_version = package.version
    db.flush()

    if version is None:
        version = PluginVersion(plugin_id=plugin.id, version=package.version)
        db.add(version)
    version.tarball_path = str(target)
    version.tarball_sha256 = package.sha256
    version.package_json_snapshot = json.dumps(package.package_json, ensure_ascii=False)
    version.submit_source = "builtin"
    version.has_lifecycle_scripts = False
    version.review_status = "approved"
    version.reviewed_by = "system"
    version.review_comment = "官方内置插件自动校验并发布"
    version.published_at = datetime.utcnow()
    db.commit()
    return "published"


async def sync_builtin_plugins(db: Session, public_base: str = "") -> dict[str, list]:
    """Publish the allowlisted artifacts produced by the application build."""
    summary: dict[str, list] = {"synced": [], "skipped": [], "failed": []}
    async with _sync_lock:
        directory = settings.resolved_builtin_plugins_dir
        if not directory.is_dir() or not any(directory.glob("*.tgz")):
            summary["skipped"].append({"reason": "无内置插件包"})
            return summary
        try:
            manifest = directory / "manifest.json"
            if manifest.is_symlink():
                raise ValueError("发布清单路径无效")
            entries = json.loads(manifest.read_text(encoding="utf-8"))["plugins"]
            if not isinstance(entries, list):
                raise ValueError("plugins 必须为数组")
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("无法读取内置插件发布清单: %s", exc)
            summary["failed"].append({"reason": "内置插件发布清单无效"})
            return summary
        for item in entries:
            filename = item.get("file", "") if isinstance(item, dict) else ""
            try:
                entry = BuiltinArtifact.model_validate(item)
                result = await _sync_artifact(db, directory, entry, public_base or settings.RGONE_PUBLIC_URL)
                if result == "published":
                    summary["synced"].append(f"{entry.name}@{entry.version}")
                else:
                    summary["skipped"].append({"file": filename, "reason": result})
            except Exception as exc:
                db.rollback()
                logger.warning("内置插件 %s 同步失败: %s", filename, exc)
                summary["failed"].append({"file": filename, "reason": "插件校验或发布失败"})
    return summary
