from __future__ import annotations
import hmac
import logging
from typing import List, Optional
from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.models.admin_user import AdminUser, normalize_admin_role
from backend.app.models.employee import Employee
from backend.app.models.setting import SystemSetting
from backend.app.services.audit_service import AuditService, resolve_client_ip
from backend.app.services.xiaomishu_service import XiaomishuService

logger = logging.getLogger("internal_mcp")

router = APIRouter(prefix="/internal", tags=["内部服务回调"])


class McpNotifyPayload(BaseModel):
    event: str
    request_id: Optional[str] = None
    user_id: Optional[str] = None
    user_name: Optional[str] = None
    service_id: Optional[str] = None
    service_name: Optional[str] = None
    tool_names: Optional[List[str]] = None
    tool_ids: Optional[List[str]] = None
    tool_name: Optional[str] = None
    tool_id: Optional[str] = None
    reason: Optional[str] = None
    status: Optional[str] = None
    reviewer: Optional[str] = None
    reviewer_ip: Optional[str] = None
    comment: Optional[str] = None
    review_comment: Optional[str] = None


class SystemAlertPayload(BaseModel):
    level: str = "warning"
    title: str
    lines: List[str] = []
    alert_key: str = ""


def _verify_internal_api_key(x_internal_api_key: Optional[str]) -> None:
    candidates = [
        k.strip()
        for k in (
            settings.RGONE_NOTIFY_API_KEY,
            settings.HUB_ADMIN_API_KEY,
            settings.CAPABILITY_HUB_INTERNAL_SECRET,
        )
        if k and k.strip()
    ]
    if not candidates:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="未配置 RGONE_NOTIFY_API_KEY、HUB_ADMIN_API_KEY 或 CAPABILITY_HUB_INTERNAL_SECRET，内部通知接口未开启",
        )
    provided = (x_internal_api_key or "").strip()
    if not provided or not any(hmac.compare_digest(provided, expected) for expected in candidates):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="无效的 X-Internal-Api-Key",
        )


def _get_mcp_permission_reviewers(db: Session) -> List[str]:
    rec = db.query(SystemSetting).filter(SystemSetting.key == "mcp_permission_reviewers").first()
    raw = (rec.value if rec and rec.value else settings.MCP_PERMISSION_REVIEWERS) or "06700956,06701005"
    return [x.strip() for x in raw.split(",") if x.strip()]


@router.post("/mcp-notify", summary="接收 ai-capability-hub 权限事件并推送小秘书通知")
async def handle_mcp_notify(
    payload: McpNotifyPayload,
    request: Request,
    x_internal_api_key: Optional[str] = Header(None, alias="X-Internal-Api-Key"),
    db: Session = Depends(get_db),
):
    _verify_internal_api_key(x_internal_api_key)

    applicant_no = (payload.user_id or "").strip()
    emp = db.query(Employee).filter(Employee.emp_no == applicant_no).first() if applicant_no else None
    applicant_name = (emp.name if emp and emp.name else None) or (payload.user_name or "").strip() or applicant_no or "未知员工"
    applicant_dept = (emp.department if emp and emp.department else "") or "未知部门"

    service_label = (payload.service_name or payload.service_id or "未知服务").strip()
    tools_list = [t.strip() for t in (payload.tool_names or payload.tool_ids or []) if t and t.strip()]
    if not tools_list:
        raw_single = payload.tool_name or payload.tool_id or ""
        tools_list = [t.strip() for t in raw_single.split(",") if t.strip()]
    tools_label = "、".join(tools_list) if tools_list else "未指定工具"

    notified: List[str] = []
    if payload.event == "permission_requested":
        reviewers = _get_mcp_permission_reviewers(db)
        if reviewers:
            lines = [
                "【MCP 工具权限待审批提醒】",
                f"申请人: {applicant_name} ({applicant_no or '-'}) · {applicant_dept}",
                f"目标服务: {service_label}",
                f"申请工具: {tools_label}",
                f"申请理由: {(payload.reason or '').strip() or '无'}",
            ]
            await XiaomishuService.notify_users(db, reviewers, lines)
            notified = reviewers
    elif payload.event == "permission_reviewed":
        reviewer_id = (payload.reviewer or "").strip() or "unknown"
        reviewer_adm = (
            db.query(AdminUser)
            .filter((AdminUser.emp_no == reviewer_id) | (AdminUser.username == reviewer_id))
            .first()
            if reviewer_id != "unknown"
            else None
        )
        reviewer_emp = (
            db.query(Employee).filter(Employee.emp_no == reviewer_id).first()
            if reviewer_id != "unknown"
            else None
        )
        reviewer_name = (
            (reviewer_emp.name if reviewer_emp and reviewer_emp.name else None)
            or (reviewer_adm.display_name if reviewer_adm and reviewer_adm.display_name else None)
            or reviewer_id
        )
        reviewer_role = normalize_admin_role(reviewer_adm.role) if reviewer_adm else "admin"
        approved = (payload.status or "").lower() == "approved"
        review_note = (payload.comment or payload.review_comment or "").strip()
        AuditService.record_detached(
            actor_type="hub_callback",
            actor_id=reviewer_id,
            actor_name=reviewer_name,
            actor_role=reviewer_role,
            action="mcp.permission.approve" if approved else "mcp.permission.reject",
            category="approval",
            result="success",
            target_type="mcp_permission_request",
            target_id=payload.request_id or f"{applicant_no}:{payload.service_id or ''}",
            target_name=f"{service_label} ({applicant_name})",
            detail={
                "applicant_emp_no": applicant_no,
                "applicant_name": applicant_name,
                "service_id": payload.service_id,
                "service_name": service_label,
                "tools": tools_list,
                "status": "approved" if approved else "rejected",
                "comment": review_note,
            },
            ip=(payload.reviewer_ip or "").strip() or resolve_client_ip(request),
            request_id=payload.request_id or "",
        )
        if applicant_no:
            status_text = "已通过" if approved else "已驳回"
            lines = [
                f"【MCP 工具权限审批结果：{status_text}】",
                f"目标服务: {service_label}",
                f"申请工具: {tools_label}",
                f"审批人: {(payload.reviewer or '').strip() or '管理员'}",
                f"审批意见: {review_note or '无'}",
            ]
            await XiaomishuService.notify_users(db, [applicant_no], lines)
            notified = [applicant_no]
    else:
        logger.debug("忽略未处理的 MCP 通知事件: %s", payload.event)

    return {
        "success": True,
        "event": payload.event,
        "notified": notified,
    }


@router.post("/system-alert", summary="接收宿主机采集脚本的系统/容器阈值告警并推送小秘书通知")
async def handle_system_alert(
    payload: SystemAlertPayload,
    x_internal_api_key: Optional[str] = Header(None, alias="X-Internal-Api-Key"),
    db: Session = Depends(get_db),
):
    _verify_internal_api_key(x_internal_api_key)

    level = (payload.level or "warning").strip().lower()
    badge = "严重告警" if level == "critical" else "预警"
    title = (payload.title or "系统监控异常").strip()[:120]
    reviewers = _get_mcp_permission_reviewers(db)
    if reviewers:
        lines = [
            f"【RgOne 系统监控{badge}】{title}",
            *[str(line).strip() for line in (payload.lines or []) if str(line).strip()][:12],
        ]
        await XiaomishuService.notify_users(db, reviewers, lines)

    return {
        "success": True,
        "alert_key": (payload.alert_key or "").strip(),
        "level": level,
        "notified": reviewers,
    }
