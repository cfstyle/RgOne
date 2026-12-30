from __future__ import annotations
from fastapi import APIRouter
from backend.app.api.v1.auth import router as auth_router
from backend.app.api.v1.me import router as me_router
from backend.app.api.v1.guide import router as guide_router
from backend.app.api.v1.admin import router as admin_router
from backend.app.api.v1.usage import router as usage_router
from backend.app.api.v1.files import router as files_router
from backend.app.api.v1.admin_employees import router as admin_employees_router
from backend.app.api.v1.admin_tokens import router as admin_tokens_router
from backend.app.api.v1.articles import router as articles_router
from backend.app.api.v1.market import admin_plugins_router, portal_market_router
from backend.app.api.v1.workbench import admin_router as admin_workbench_router
from backend.app.api.v1.workbench import router as workbench_router
from backend.app.api.v1.feedback import admin_router as admin_feedback_router
from backend.app.api.v1.feedback import router as feedback_router
from backend.app.api.v1.internal_mcp import router as internal_mcp_router
from backend.app.api.v1.internal_proxy import router as internal_proxy_router
from backend.app.api.v1.shares import router as shares_router
from backend.app.api.v1.admin_shares import router as admin_shares_router
from backend.app.api.v1.audit_logs import router as audit_logs_router
from backend.app.api.v1.admin_monitor import router as admin_monitor_router
from backend.app.api.v1.oidc import router as oidc_router

api_router = APIRouter(prefix="/v1")
api_router.include_router(auth_router)
api_router.include_router(me_router)
api_router.include_router(usage_router)
api_router.include_router(guide_router)
api_router.include_router(files_router)
api_router.include_router(articles_router)
api_router.include_router(portal_market_router)
api_router.include_router(admin_router)
api_router.include_router(admin_employees_router)
api_router.include_router(admin_tokens_router)
api_router.include_router(admin_plugins_router)
api_router.include_router(workbench_router)
api_router.include_router(admin_workbench_router)
api_router.include_router(feedback_router)
api_router.include_router(admin_feedback_router)
api_router.include_router(internal_mcp_router)
api_router.include_router(internal_proxy_router)
api_router.include_router(shares_router)
api_router.include_router(admin_shares_router)
api_router.include_router(audit_logs_router)
api_router.include_router(admin_monitor_router)
api_router.include_router(oidc_router)
