from __future__ import annotations
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Literal, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session
from backend.app.core.database import get_db
from backend.app.core.security import encrypt_secret, decrypt_secret
from backend.app.api.deps import get_current_admin, require_operator_or_super, require_super_admin
from backend.app.models.admin_user import AdminUser, normalize_admin_role
from backend.app.models.employee import Employee
from backend.app.models.token import UserToken
from backend.app.models.setting import SystemSetting
from backend.app.models.log_cache import UsageLogCache
from backend.app.services.audit_service import AuditService, mask_secret_display, secret_fingerprint
from backend.app.services.hub_client import CapabilityHubClient
from backend.app.services.new_api_client import new_api_client, NewApiClient
from backend.app.services.log_sync import LogSyncService, UsageRankingDimension, UsageRankingRange

router = APIRouter(prefix="/admin", tags=["管理员后台接口"])

_SECRET_SETTING_KEYS = {"new_api_access_token"}


def _is_masked_placeholder(val: str) -> bool:
    s = (val or "").strip()
    return not s or "****" in s


class SystemSettingsUpdate(BaseModel):
    new_api_base_url: Optional[str] = None
    new_api_access_token: Optional[str] = None
    new_api_user_id: Optional[str] = None
    default_provider_id: Optional[str] = None
    default_provider_name: Optional[str] = None
    default_agent_model: Optional[str] = None
    xiaomishu_api: Optional[str] = None
    xiaomishu_send_user: Optional[str] = None
    xiaomishu_source: Optional[str] = None
    oa_user_sync_api: Optional[str] = None
    mcp_permission_reviewers: Optional[str] = None


class TestGatewayRequest(BaseModel):
    base_url: Optional[str] = None
    access_token: Optional[str] = None
    user_id: Optional[int] = None


@router.get("/overview", summary="管理员总览指标概况")
def get_admin_overview(
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    """获取全行申领覆盖率、员工数、已签发 Key 数、部门用量排行与最近同步状态"""
    total_employees = db.query(Employee).filter(Employee.is_active.is_(True)).count()
    claimed_tokens = db.query(UserToken).filter(UserToken.status == "active").count()
    disabled_tokens = db.query(UserToken).filter(UserToken.status == "disabled").count()

    claim_rate = 0.0
    if total_employees > 0:
        claim_rate = round((claimed_tokens / total_employees) * 100, 2)

    from sqlalchemy import func
    total_tokens_row = db.query(
        func.coalesce(func.sum(UsageLogCache.prompt_tokens + UsageLogCache.completion_tokens), 0)
    ).scalar()
    total_tokens = int(total_tokens_row or 0)

    dept_ranking = LogSyncService.get_department_usage_ranking(db)

    sync_status = db.query(SystemSetting).filter(SystemSetting.key == "last_sync_status").first()
    sync_time = db.query(SystemSetting).filter(SystemSetting.key == "last_sync_time").first()
    sync_msg = db.query(SystemSetting).filter(SystemSetting.key == "last_sync_message").first()
    raw_sync_time = sync_time.value if sync_time else "-"
    if raw_sync_time and raw_sync_time != "-" and "T" not in raw_sync_time and "+" not in raw_sync_time and not raw_sync_time.endswith("Z"):
        raw_sync_time = f"{raw_sync_time.replace(' ', 'T')}+08:00"

    return {
        "success": True,
        "data": {
            "total_employees": total_employees,
            "claimed_tokens": claimed_tokens,
            "disabled_tokens": disabled_tokens,
            "claim_rate": claim_rate,
            "total_tokens": total_tokens,
            "admin_user": admin.username,
            "admin_role": normalize_admin_role(admin.role),
            "admin_display_name": admin.display_name or admin.username,
            "department_ranking": dept_ranking,
            "last_sync_status": sync_status.value if sync_status else "never",
            "last_sync_time": raw_sync_time,
            "last_sync_message": sync_msg.value if sync_msg else "尚未执行同步",
        }
    }


@router.get("/usage/ranking", summary="管理员查看用户与模型 Token 用量排行")
def get_admin_usage_ranking(
    dimension: UsageRankingDimension = "user",
    range: UsageRankingRange = "7d",
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return {"success": True, "data": LogSyncService.get_usage_ranking(db, dimension, range)}


@router.get("/usage/weekly-trend", summary="管理员查看每周 Token 用量趋势")
def get_admin_weekly_usage_trend(
    weeks: int = Query(12, ge=4, le=52),
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    return {"success": True, "data": LogSyncService.get_weekly_usage_trend(db, weeks=weeks)}


_BJ_TZ = timezone(timedelta(hours=8))
_OTHER_MCP_DEPT = "其他 / 系统账号"


def _extract_hub_users_usage_rows(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    for key in ("users", "items"):
        val = payload.get(key)
        if isinstance(val, list):
            return [r for r in val if isinstance(r, dict)]
    data = payload.get("data")
    if isinstance(data, list):
        return [r for r in data if isinstance(r, dict)]
    if isinstance(data, dict):
        for key in ("users", "items"):
            val = data.get(key)
            if isinstance(val, list):
                return [r for r in val if isinstance(r, dict)]
    return []


@router.get("/mcp/department-ranking", summary="管理员查看部门 MCP 用量统计排行（三类管理员角色只读）")
async def get_admin_mcp_department_ranking(
    request: Request,
    range_key: Literal["today", "7d", "30d", "90d"] = Query("30d", alias="range"),
    _admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    authorization = request.headers.get("authorization", "")
    ok, payload, err_msg = await CapabilityHubClient.fetch_users_usage(range_key, authorization)
    if not ok or payload is None:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"获取 MCP 部门用量排行失败：{err_msg}",
        )

    usage_rows = _extract_hub_users_usage_rows(payload)

    # 全量员工索引（离职员工历史调用仍归属原部门/姓名，但在职总数仅统计 is_active=True）
    employees = db.query(Employee.emp_no, Employee.name, Employee.department, Employee.is_active).all()
    emp_by_no: Dict[str, Dict[str, Any]] = {}
    dept_buckets: Dict[str, Dict[str, Any]] = {}
    total_active_employees = 0

    for emp_no, name, department, is_active in employees:
        key_no = (emp_no or "").strip()
        if not key_no:
            continue
        dept_name = (department or "").strip() or "未分配部门"
        emp_by_no[key_no] = {
            "name": (name or "").strip() or key_no,
            "department": dept_name,
        }
        if is_active:
            total_active_employees += 1
            bucket = dept_buckets.setdefault(
                dept_name,
                {
                    "department": dept_name,
                    "total_calls": 0,
                    "success_calls": 0,
                    "failed_calls": 0,
                    "rejected_calls": 0,
                    "total_employees": 0,
                    "users_map": {},
                },
            )
            bucket["total_employees"] += 1

    for row in usage_rows:
        user_id = str(row.get("user_id") or row.get("emp_no") or "").strip()
        if not user_id:
            continue
        total_calls = int(row.get("total_calls") or 0)
        failed_calls = int(row.get("failed_calls") or 0)
        rejected_calls = int(row.get("rejected_calls") or 0)
        if "success_calls" in row and row.get("success_calls") is not None:
            success_calls = int(row.get("success_calls") or 0)
        else:
            success_calls = max(total_calls - failed_calls, 0)
        distinct_tools = int(row.get("distinct_tools") or 0)
        last_called_at = row.get("last_called_at")

        if total_calls <= 0:
            continue

        emp_info = emp_by_no.get(user_id)
        if emp_info:
            dept_name = emp_info["department"]
            display_name = emp_info["name"]
        else:
            dept_name = _OTHER_MCP_DEPT
            display_name = user_id

        bucket = dept_buckets.setdefault(
            dept_name,
            {
                "department": dept_name,
                "total_calls": 0,
                "success_calls": 0,
                "failed_calls": 0,
                "rejected_calls": 0,
                "total_employees": 0,
                "users_map": {},
            },
        )
        bucket["total_calls"] += total_calls
        bucket["success_calls"] += success_calls
        bucket["failed_calls"] += failed_calls
        bucket["rejected_calls"] += rejected_calls

        existing_user = bucket["users_map"].get(user_id)
        if existing_user is None:
            bucket["users_map"][user_id] = {
                "emp_no": user_id,
                "name": display_name,
                "total_calls": total_calls,
                "failed_calls": failed_calls,
                "rejected_calls": rejected_calls,
                "distinct_tools": distinct_tools,
                "last_called_at": last_called_at,
            }
        else:
            existing_user["total_calls"] += total_calls
            existing_user["failed_calls"] += failed_calls
            existing_user["rejected_calls"] += rejected_calls
            existing_user["distinct_tools"] = max(existing_user["distinct_tools"], distinct_tools)
            if last_called_at and (
                not existing_user["last_called_at"] or str(last_called_at) > str(existing_user["last_called_at"])
            ):
                existing_user["last_called_at"] = last_called_at

    departments: List[Dict[str, Any]] = []
    grand_total_calls = 0
    total_active_users = 0
    matched_active_users = 0

    for bucket in dept_buckets.values():
        users = sorted(
            bucket["users_map"].values(),
            key=lambda u: (-u["total_calls"], -u["failed_calls"], u["emp_no"]),
        )
        total_calls = bucket["total_calls"]
        success_calls = bucket["success_calls"]
        active_users = len(users)
        total_employees = bucket["total_employees"]

        grand_total_calls += total_calls
        total_active_users += active_users
        if bucket["department"] != _OTHER_MCP_DEPT:
            matched_active_users += active_users

        departments.append({
            "department": bucket["department"],
            "total_calls": total_calls,
            "success_calls": success_calls,
            "failed_calls": bucket["failed_calls"],
            "rejected_calls": bucket["rejected_calls"],
            "success_rate": round((success_calls / total_calls) * 100, 1) if total_calls > 0 else 0.0,
            "active_users": active_users,
            "total_employees": total_employees,
            "adoption_rate": round((active_users / total_employees) * 100, 1) if total_employees > 0 else None,
            "avg_calls_per_user": round(total_calls / active_users, 1) if active_users > 0 else 0.0,
            "users": users,
        })

    departments.sort(
        key=lambda d: (-d["total_calls"], -d["active_users"], -d["total_employees"], d["department"])
    )

    return {
        "success": True,
        "data": {
            "range": range_key,
            "start_at": payload.get("start_at"),
            "end_at": payload.get("end_at"),
            "departments": departments,
            "summary": {
                "total_departments": len(departments),
                "total_employees": total_active_employees,
                "active_users": total_active_users,
                "total_calls": grand_total_calls,
                "adoption_rate": (
                    round((matched_active_users / total_active_employees) * 100, 1)
                    if total_active_employees > 0
                    else None
                ),
            },
        },
    }


@router.get("/employees/{emp_no}/analytics", summary="管理员查看单员工 Token 全景统计（三类管理员角色只读）")
def get_admin_employee_analytics(
    emp_no: str,
    range_key: Literal["7d", "30d", "90d"] = Query("30d", alias="range"),
    _admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    cleaned_emp_no = emp_no.strip()
    emp = db.query(Employee).filter(Employee.emp_no == cleaned_emp_no).first()
    adm = db.query(AdminUser).filter(AdminUser.emp_no == cleaned_emp_no, AdminUser.is_active.is_(True)).first()
    tok = db.query(UserToken).filter(UserToken.emp_no == cleaned_emp_no).first()

    days = 7 if range_key == "7d" else (90 if range_key == "90d" else 30)
    now_bj = datetime.now(_BJ_TZ)
    start_day = now_bj.date() - timedelta(days=days - 1)
    start_dt_bj = datetime(start_day.year, start_day.month, start_day.day, tzinfo=_BJ_TZ)
    start_ts = int(start_dt_bj.timestamp())
    date_list = [(start_day + timedelta(days=i)).isoformat() for i in range(days)]

    # 复用索引 ix_usage_emp_time(emp_no, created_at)
    logs = (
        db.query(
            UsageLogCache.created_at,
            UsageLogCache.model_name,
            UsageLogCache.prompt_tokens,
            UsageLogCache.completion_tokens,
            UsageLogCache.use_time,
        )
        .filter(
            UsageLogCache.emp_no == cleaned_emp_no,
            UsageLogCache.created_at >= start_ts,
        )
        .all()
    )

    total_prompt = 0
    total_completion = 0
    total_requests = 0
    total_latency = 0
    daily_map: Dict[str, Dict[str, int]] = {
        d: {"prompt_tokens": 0, "completion_tokens": 0, "request_count": 0}
        for d in date_list
    }
    model_map: Dict[str, Dict[str, int]] = {}

    for created_at, model_name, p_tok, c_tok, use_time in logs:
        p = int(p_tok or 0)
        c = int(c_tok or 0)
        total_prompt += p
        total_completion += c
        total_requests += 1
        total_latency += int(use_time or 0)

        day_key = datetime.fromtimestamp(int(created_at), tz=_BJ_TZ).date().isoformat()
        if day_key in daily_map:
            daily_map[day_key]["prompt_tokens"] += p
            daily_map[day_key]["completion_tokens"] += c
            daily_map[day_key]["request_count"] += 1

        m_key = (model_name or "unknown").strip() or "unknown"
        bucket = model_map.setdefault(m_key, {"total_tokens": 0, "request_count": 0})
        bucket["total_tokens"] += p + c
        bucket["request_count"] += 1

    total_tokens = total_prompt + total_completion
    daily_trend: List[Dict[str, Any]] = []
    for d in date_list:
        b = daily_map[d]
        daily_trend.append({
            "date": d,
            "total_tokens": b["prompt_tokens"] + b["completion_tokens"],
            "prompt_tokens": b["prompt_tokens"],
            "completion_tokens": b["completion_tokens"],
            "request_count": b["request_count"],
        })

    model_breakdown = [
        {
            "model_name": m_name,
            "total_tokens": stats["total_tokens"],
            "request_count": stats["request_count"],
            "share_pct": round(stats["total_tokens"] / total_tokens * 100, 1) if total_tokens > 0 else 0.0,
        }
        for m_name, stats in sorted(model_map.items(), key=lambda kv: (-kv[1]["total_tokens"], kv[0]))
    ]

    return {
        "success": True,
        "data": {
            "range": range_key,
            "employee": {
                "emp_no": emp.emp_no if emp else cleaned_emp_no,
                "name": emp.name if emp else cleaned_emp_no,
                "department": emp.department if emp else "",
                "job_title": emp.job_title if emp else None,
                "is_active": bool(emp.is_active) if emp else False,
                "admin_role": normalize_admin_role(adm.role) if adm else None,
                "found": emp is not None,
            },
            "token": {
                "has_token": tok is not None,
                "status": tok.status if tok else None,
                "unlimited_quota": bool(tok.unlimited_quota) if (tok and tok.unlimited_quota is not None) else True,
                "token_quota": tok.token_quota if tok else None,
            },
            "summary": {
                "total_tokens": total_tokens,
                "prompt_tokens": total_prompt,
                "completion_tokens": total_completion,
                "request_count": total_requests,
                "avg_latency_ms": round(total_latency / total_requests, 1) if total_requests > 0 else 0.0,
            },
            "daily_trend": daily_trend,
            "model_breakdown": model_breakdown,
        },
    }


@router.post("/logs/sync", summary="管理员触发网关日志增量同步")
async def admin_sync_logs(
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    """管理员专属日志增量同步接口"""
    try:
        added = await LogSyncService.sync_incremental_logs(db)
        AuditService.record_admin_action(
            db,
            admin,
            action="gateway.logs.sync",
            category="config",
            result="success",
            target_type="gateway",
            detail={"added_count": added},
            request=request,
        )
        db.commit()
        return {
            "success": True,
            "message": f"网关日志同步成功，本次新增入库 {added} 条记录",
            "added_count": added,
        }
    except HTTPException:
        raise
    except Exception as e:
        AuditService.record_admin_action(
            db,
            admin,
            action="gateway.logs.sync",
            category="config",
            result="failed",
            target_type="gateway",
            request=request,
            error_reason=str(e),
            detached=True,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"网关日志同步失败: {str(e)}"
        )


@router.get("/settings", summary="获取全局系统与网关设置（敏感密钥脱敏掩码回显）")
def get_system_settings(
    admin: AdminUser = Depends(require_super_admin),
    db: Session = Depends(get_db)
):
    """读取当前持久化的系统配置，严禁返回明文密钥"""
    settings_records = db.query(SystemSetting).filter(
        SystemSetting.key != LogSyncService._LOCK_KEY,
        ~SystemSetting.key.startswith("token_claim_", autoescape=True),
    ).all()
    config_dict: Dict[str, Any] = {}
    for r in settings_records:
        if r.key in _SECRET_SETTING_KEYS:
            plaintext = decrypt_secret(r.value) if r.value else ""
            # 绝不回传明文，仅返回空占位值 + 掩码 + 是否已配置标记
            config_dict[r.key] = ""
            config_dict[f"{r.key}_configured"] = bool(plaintext)
            config_dict[f"{r.key}_masked"] = mask_secret_display(plaintext)
        else:
            config_dict[r.key] = r.value

    if "new_api_access_token_configured" not in config_dict:
        config_dict["new_api_access_token"] = ""
        config_dict["new_api_access_token_configured"] = False
        config_dict["new_api_access_token_masked"] = ""

    return {
        "success": True,
        "data": config_dict
    }


@router.put("/settings", summary="修改全局系统与网关设置")
def update_system_settings(
    update_data: SystemSettingsUpdate,
    request: Request,
    admin: AdminUser = Depends(require_super_admin),
    db: Session = Depends(get_db)
):
    """更新系统配置并同步生效；敏感密钥传空串或掩码占位符时保留库内原值"""
    updates = update_data.model_dump(exclude_unset=True)
    changes: Dict[str, Any] = {}

    for key, val in updates.items():
        if val is None:
            continue
        record = db.query(SystemSetting).filter(SystemSetting.key == key).first()

        if key in _SECRET_SETTING_KEYS:
            new_secret = str(val).strip()
            # 留空或传掩码占位符时保留原值不覆盖
            if _is_masked_placeholder(new_secret):
                continue
            old_plain = decrypt_secret(record.value) if record and record.value else ""
            if new_secret == old_plain:
                continue
            if not record:
                record = SystemSetting(key=key)
                db.add(record)
            record.value = encrypt_secret(new_secret)
            changes[key] = {
                "before": {"configured": bool(old_plain), "sha256_prefix": secret_fingerprint(old_plain)},
                "after": {"configured": True, "sha256_prefix": secret_fingerprint(new_secret)},
            }
        else:
            old_val = record.value if record else None
            new_val = str(val)
            if old_val == new_val:
                continue
            if not record:
                record = SystemSetting(key=key)
                db.add(record)
            record.value = new_val
            changes[key] = {"before": old_val, "after": new_val}

    AuditService.record_admin_action(
        db,
        admin,
        action="settings.update",
        category="config",
        result="success",
        target_type="system_settings",
        target_id="global",
        detail={"changed_keys": sorted(changes.keys()), "changes": changes},
        request=request,
    )
    db.commit()

    # 同步更新运行时 new-api 客户端配置
    if "new_api_base_url" in updates and updates["new_api_base_url"]:
        new_api_client.base_url = updates["new_api_base_url"].rstrip("/")
    raw_token_input = updates.get("new_api_access_token")
    if raw_token_input is not None and not _is_masked_placeholder(raw_token_input):
        new_api_client.access_token = raw_token_input.strip()
    if "new_api_user_id" in updates and updates["new_api_user_id"]:
        try:
            new_api_client.user_id = int(updates["new_api_user_id"])
        except ValueError:
            pass

    return {
        "success": True,
        "message": "系统设置已更新"
    }


@router.post("/test-gateway", summary="测试 new-api 网关连通性")
async def test_gateway_connection(
    req: TestGatewayRequest,
    request: Request,
    admin: AdminUser = Depends(require_super_admin),
    db: Session = Depends(get_db)
):
    """测试指定或当前存储的 new-api 连通性；access_token 为空或掩码时自动回退库内原密文"""
    base_url = req.base_url
    access_token = req.access_token
    user_id = req.user_id

    if not base_url:
        s_url = db.query(SystemSetting).filter(SystemSetting.key == "new_api_base_url").first()
        base_url = s_url.value if s_url else None
    used_stored_token = False
    if access_token is None or _is_masked_placeholder(access_token):
        s_token = db.query(SystemSetting).filter(SystemSetting.key == "new_api_access_token").first()
        access_token = decrypt_secret(s_token.value) if s_token and s_token.value else None
        used_stored_token = True
    if user_id is None:
        s_uid = db.query(SystemSetting).filter(SystemSetting.key == "new_api_user_id").first()
        if s_uid and s_uid.value:
            try:
                user_id = int(s_uid.value)
            except ValueError:
                user_id = 1

    temp_client = NewApiClient(
        base_url=base_url,
        access_token=access_token,
        user_id=user_id,
        mock=False
    )
    result = await temp_client.test_connection()
    AuditService.record_admin_action(
        db,
        admin,
        action="gateway.connection.test",
        category="config",
        result="success" if result.get("success") else "failed",
        target_type="gateway",
        detail={
            "base_url": base_url,
            "user_id": user_id,
            "used_stored_token": used_stored_token,
        },
        request=request,
        error_reason=None if result.get("success") else str(result.get("message") or ""),
        detached=True,
    )
    return result
