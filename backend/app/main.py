from __future__ import annotations
import asyncio
from datetime import datetime, timedelta, timezone
import logging
from pathlib import Path
from typing import Optional
from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, FileResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.database import SessionLocal, get_db
from backend.app.services.builtin_plugin_sync import sync_builtin_plugins
from backend.app.services.init_db import init_database
from backend.app.services.new_api_client import new_api_client
from backend.app.services.log_sync import LogSyncService
from backend.app.services.oa_user_sync_service import (
    _get_config as get_oa_user_sync_api,
    sync_employees_from_oa,
)
from backend.app.services.share_cover_service import render_share_cover
from backend.app.services.share_meta_service import render_share_ssr_html
from backend.app.api.v1.api import api_router
from backend.app.api.v1.market import public_market_router

# 配置日志
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s - %(message)s"
)
logger = logging.getLogger("rgone_portal")


async def _sync_builtin_plugins_on_startup() -> None:
    try:
        with SessionLocal() as db:
            summary = await sync_builtin_plugins(db)
        logger.info("内置插件同步结果: %s", summary)
    except Exception:
        logger.exception("内置插件启动同步失败")


async def _background_log_syncer():
    """后台定时增量同步消费日志任务 (每 5 分钟轮询一次，与前端手动刷新形成双轨兜底)"""
    logger.info("后台日志增量同步定时轮询任务已启动 (轮询周期: 300 秒)")
    while True:
        try:
            await asyncio.sleep(300)
            added = await LogSyncService.sync_incremental_logs()
            if added > 0:
                logger.info(f"后台自动定时增量同步完成，新增 {added} 条用量消费记录")
        except asyncio.CancelledError:
            logger.info("后台日志增量同步任务已安全终止")
            break
        except Exception as e:
            logger.warning(f"后台自动同步网关日志异常: {e}")


SHANGHAI_TIME = timezone(timedelta(hours=8))


def _seconds_until_next_bj_time(hour: int = 7, minute: int = 30, now: Optional[datetime] = None) -> float:
    current = now or datetime.now(SHANGHAI_TIME)
    target = current.replace(hour=hour, minute=minute, second=0, microsecond=0)
    if current >= target:
        target = target + timedelta(days=1)
    return max(1.0, (target - current).total_seconds())


async def _background_oa_user_syncer():
    """后台每日定时任务：每天北京时间 07:30 检查 oa_user_sync_api 配置并执行增量同步"""
    logger.info("后台 OA 人员组织定时同步任务已启动 (每日北京时间 07:30)")
    last_run_date: Optional[str] = None
    while True:
        try:
            await asyncio.sleep(_seconds_until_next_bj_time(7, 30))
            today_bj = datetime.now(SHANGHAI_TIME).strftime("%Y-%m-%d")
            if last_run_date == today_bj:
                await asyncio.sleep(60)
                continue
            with SessionLocal() as db:
                api_url = get_oa_user_sync_api(db)
            last_run_date = today_bj
            if not api_url:
                continue
            summary = await sync_employees_from_oa()
            logger.info(f"每日 OA 人员组织自动同步完成: {summary}")
        except asyncio.CancelledError:
            logger.info("后台 OA 人员组织同步任务已安全终止")
            break
        except Exception as e:
            logger.warning(f"后台 OA 人员组织同步异常: {e}")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # 启动前初始化
    logger.info("正在执行数据库检查与基础数据初始化...")
    init_database()
    
    # 尝试从持久化 DB 装载已保存的网关凭证与配置
    db = SessionLocal()
    try:
        new_api_client.load_from_db(db)
    finally:
        db.close()

    # 启动常驻后台轮询任务
    syncer_task = asyncio.create_task(_background_log_syncer())
    oa_syncer_task = asyncio.create_task(_background_oa_user_syncer())
    tasks = [syncer_task, oa_syncer_task]
    if settings.AUTO_SYNC_BUILTIN_PLUGINS:
        tasks.append(asyncio.create_task(_sync_builtin_plugins_on_startup()))

    logger.info(f"RgOne 服务已启动，网关运行时通信模式: {'MOCK' if new_api_client.is_mock else 'REAL (内网网关直连)'}")
    try:
        yield
    finally:
        logger.info("RgOne 服务正在安全关闭，注销后台任务...")
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        logger.info("RgOne 服务已安全关闭")


app = FastAPI(
    title="行内大模型自助接入与案例门户 API",
    description="支持 DeepSeek Harness 零门槛接入向导、工号双向核验签发、细颗粒度用量分析与全套管理后台",
    version="1.0.0",
    lifespan=lifespan
)

# 允许跨域（本地开发及内网环境）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 挂载业务路由与 DSH Format-1 插件市场公共索引
app.include_router(api_router, prefix="/api")
app.include_router(public_market_router)

# 挂载本地持久化静态资源目录
downloads_dir = settings.resolved_downloads_dir
images_dir = settings.resolved_images_dir

app.mount("/api/v1/static/downloads", StaticFiles(directory=str(downloads_dir)), name="static_downloads")
app.mount("/api/v1/static/images", StaticFiles(directory=str(images_dir)), name="static_images")


@app.get("/health", tags=["系统监控"])
def health_check():
    """轻量级健康检查端点"""
    return {
        "status": "healthy",
        "app_env": settings.APP_ENV,
        "mock_new_api": new_api_client.is_mock,
    }


@app.get("/s/{short_code}/cover.jpg", include_in_schema=False)
def serve_share_cover_image(short_code: str, db: Session = Depends(get_db)):
    """生成并返回企微卡片专用 1068x455 动态封面 JPEG"""
    jpeg_bytes = render_share_cover(short_code, db)
    if jpeg_bytes is None:
        return JSONResponse(status_code=404, content={"detail": "Not Found"})
    return Response(
        content=jpeg_bytes,
        media_type="image/jpeg",
        headers={"Cache-Control": "public, max-age=86400"},
    )


@app.get("/s/{short_code}", include_in_schema=False)
def serve_share_ssr_page(short_code: str, request: Request, db: Session = Depends(get_db)):
    """为企微/社交爬虫及直达链接注入真实快照 Meta 信息"""
    return render_share_ssr_html(short_code, request, db)


# 挂载生产模式前端构建产物（若存在 dist 目录）
dist_dir = (Path(__file__).resolve().parent.parent.parent / "frontend" / "dist").resolve()
if dist_dir.exists():
    app.mount("/assets", StaticFiles(directory=str(dist_dir / "assets")), name="frontend_assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def serve_spa_frontend(request: Request, full_path: str):
        # 排除 capability hub 代理路由（直连 8000 时禁止吞掉为 200 index.html）
        if full_path == "mcp" or full_path.startswith("mcp/") or full_path.startswith("mcp-api/"):
            return JSONResponse(
                status_code=503,
                content={"detail": "MCP 能力引擎代理未经过当前端口，请确认通过 Nginx 或 Vite 5173 访问"},
            )
        # 排除 API / Market 请求
        if full_path.startswith("api/") or full_path.startswith("market/"):
            return JSONResponse(status_code=404, content={"detail": "Not Found"})
        target_file = dist_dir / full_path
        if target_file.is_file():
            return FileResponse(str(target_file))
        return FileResponse(str(dist_dir / "index.html"))


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("backend.app.main:app", host="0.0.0.0", port=8000, reload=True)
