from __future__ import annotations
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy.orm import Session
from backend.app.api.deps import get_optional_employee
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.datetime_utils import to_utc_iso
from backend.app.models.employee import Employee
from backend.app.models.shared_file import SharedFile
from backend.app.services.hub_client import CapabilityHubClient
from backend.app.services.new_api_client import new_api_client
from backend.app.services.patch_generator import PatchGenerator

router = APIRouter(prefix="/guide", tags=["接入向导与公共网关信息"])


@router.get("/models", summary="获取当前网关可用模型清单及能力标签")
async def get_available_models():
    """
    拉取当前接入内网网关的模型列表，包含推理类型、上下文长度、多模态支持（文本/图片）与推荐说明
    """
    models = await new_api_client.list_models()
    return {
        "success": True,
        "total": len(models),
        "data": models,
    }


@router.get("/status", summary="获取网关服务与连接健康状态")
async def get_gateway_status():
    """获取网关实时连通状态"""
    conn = await new_api_client.test_connection()
    return {
        "success": True,
        "gateway_connected": conn.get("success", False),
        "is_mock": conn.get("mock", False),
        "message": conn.get("message", ""),
    }


@router.get("/recommended-installer", summary="获取首页主推的客户端安装包信息")
def get_recommended_installer(db: Session = Depends(get_db)):
    """获取标记为 is_recommended=True 的最新真实安装包元数据（严格排除占位安装包）"""
    valid_filter = SharedFile.eligible_installer()

    installer = db.query(SharedFile).filter(
        valid_filter,
        SharedFile.is_recommended.is_(True)
    ).order_by(SharedFile.id.desc()).first()

    if not installer:
        # 降级：取任意最新的真实安装包（非占位）
        installer = db.query(SharedFile).filter(
            valid_filter
        ).order_by(SharedFile.id.desc()).first()

    if not installer:
        return {"has_installer": False, "data": None}

    return {
        "has_installer": True,
        "data": {
            "id": installer.id,
            "title": installer.title,
            "version": installer.version,
            "description": installer.description,
            "original_filename": installer.original_filename,
            "file_size": installer.file_size,
            "sha256": installer.sha256,
            "download_count": installer.download_count,
            "download_url": f"/api/v1/files/download/{installer.id}",
        }
    }


@router.get("/hero-video", summary="获取首页 Hero 剧场宣传视频")
def get_hero_video(db: Session = Depends(get_db)):
    """优先返回 category='video' 且 is_recommended=True 的最新视频，无推荐时回退最新 .mp4/.webm 文件"""
    video = db.query(SharedFile).filter(
        SharedFile.category == "video",
        SharedFile.is_recommended.is_(True),
    ).order_by(SharedFile.id.desc()).first()

    if not video:
        video = db.query(SharedFile).filter(
            (SharedFile.category == "video")
            | SharedFile.original_filename.ilike("%.mp4")
            | SharedFile.original_filename.ilike("%.webm")
        ).order_by(SharedFile.id.desc()).first()

    if not video:
        return {"has_video": False, "data": None}

    return {
        "has_video": True,
        "data": {
            "id": video.id,
            "title": video.title,
            "description": video.description,
            "stream_url": f"/api/v1/files/stream/{video.id}",
            "file_size": video.file_size,
            "created_at": to_utc_iso(video.created_at),
        },
    }


def _resolve_public_base_url(request: Request) -> str:
    if settings.RGONE_PUBLIC_URL and settings.RGONE_PUBLIC_URL.strip():
        return settings.RGONE_PUBLIC_URL.strip().rstrip("/")
    proto = request.headers.get("x-forwarded-proto") or request.url.scheme or "http"
    host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.url.netloc
        or "127.0.0.1:8000"
    )
    return f"{proto}://{host}".rstrip("/")


@router.get("/cordis-patch-yml", summary="下载动态生成的 cordis.patch.yml 客户端补丁文件")
async def download_cordis_patch(
    request: Request,
    db: Session = Depends(get_db),
    employee: Optional[Employee] = Depends(get_optional_employee),
):
    """
    生成模型、会话日志和插件市场配置。签发成功时附上个人 MCP 配置。
    """
    public_base = _resolve_public_base_url(request)
    mcp_token: Optional[str] = None
    mcp_url: Optional[str] = None

    if employee is not None and CapabilityHubClient.is_configured():
        ok, issued_token, issued_gw_url, _ = await CapabilityHubClient.issue_ide_token(
            employee.emp_no
        )
        if ok and issued_token:
            mcp_token = issued_token
            if issued_gw_url:
                mcp_url = issued_gw_url

    yaml_text = await PatchGenerator.generate_cordis_patch_yaml(
        db,
        public_base_url=public_base,
        mcp_url=mcp_url,
        mcp_token=mcp_token,
    )
    return PlainTextResponse(
        content=yaml_text,
        media_type="application/x-yaml",
        headers={
            "Content-Disposition": 'attachment; filename="cordis.patch.yml"',
            "Cache-Control": "no-store",
            "X-RgOne-MCP-Status": "included" if mcp_token else "unavailable" if employee else "login-required",
        }
    )

