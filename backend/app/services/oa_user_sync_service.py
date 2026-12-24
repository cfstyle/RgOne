from __future__ import annotations
import asyncio
from datetime import datetime, timedelta, timezone
import logging
from typing import Any, Dict, List, Optional
import httpx
from sqlalchemy.orm import Session, joinedload

from backend.app.core.config import settings
from backend.app.core.database import SessionLocal
from backend.app.models.employee import Employee
from backend.app.models.setting import SystemSetting
from backend.app.services.hub_client import CapabilityHubClient
from backend.app.services.new_api_client import new_api_client

logger = logging.getLogger("oa_user_sync")
SHANGHAI_TIME = timezone(timedelta(hours=8))

_sync_lock = asyncio.Lock()


def _clean_str(value: Any) -> Optional[str]:
    if value is None:
        return None
    text = str(value).strip()
    return text if text else None


async def deactivate_employee_cascade(
    emp: Employee,
    reason: str = "employee_disabled",
) -> List[str]:
    """停用员工下游联动：禁用 new-api 网关 Token，并通知 Capability Hub 吊销凭证。"""
    warnings: List[str] = []

    if emp.token and emp.token.new_api_token_id:
        try:
            await new_api_client.update_token_status(emp.token.new_api_token_id, 2)
            emp.token.status = "disabled"
        except Exception as e:
            emp.token.status = "gateway_disable_pending"
            warnings.append(f"网关禁用失败 ({str(e)})，已标记为待重试")

    hub_ok, hub_msg = await CapabilityHubClient.sync_employee_status(
        emp.emp_no, is_active=False, reason=reason
    )
    if hub_ok:
        emp.hub_sync_status = "synced"
    else:
        emp.hub_sync_status = "hub_revoke_pending"
        warnings.append(f"能力中心吊销失败 ({hub_msg})，已标记待重试")

    return warnings


def _get_config(db: Optional[Session] = None) -> str:
    """优先从数据库 SystemSetting 读取 oa_user_sync_api，缺省回退环境变量 OA_USER_SYNC_API。"""
    api_url = (settings.OA_USER_SYNC_API or "").strip()
    if db is not None:
        try:
            url_rec = db.query(SystemSetting).filter(SystemSetting.key == "oa_user_sync_api").first()
            if url_rec and url_rec.value and url_rec.value.strip():
                api_url = url_rec.value.strip()
        except Exception as e:
            logger.warning("读取数据库 OA 同步配置异常: %s", e)
    return api_url


async def sync_employees_from_oa(db: Optional[Session] = None) -> Dict[str, Any]:
    """
    从接口平台增量同步员工组织字段与离职停用状态。
    - 仅更新已在本地白名单中的员工，不扩增白名单
    - 上游异常、无效 JSON、业务失败或空列表直接报错中止，避免误停本地白名单
    - 已被管理员手工停用的员工不自动重新激活
    """
    async with _sync_lock:
        own_session = db is None
        session = SessionLocal() if own_session else db
        try:
            api_url = _get_config(session)
            today_str = datetime.now(SHANGHAI_TIME).strftime("%Y-%m-%d")
            if not api_url:
                return {
                    "fetched": 0,
                    "updated": 0,
                    "deactivated": 0,
                    "skipped": 0,
                    "snapshot_date": today_str,
                    "warnings": [],
                }

            async with httpx.AsyncClient(trust_env=False, timeout=15.0) as client:
                resp = await client.post(api_url, json={"include_inactive": True})

            if resp.status_code != 200:
                raise RuntimeError(f"OA 人员同步接口返回异常状态码 HTTP {resp.status_code}")

            try:
                body = resp.json()
            except Exception as e:
                raise RuntimeError(f"OA 人员同步接口返回无效 JSON: {e}") from e

            snapshot_date = today_str
            if isinstance(body, dict):
                if body.get("flag") is False or body.get("success") is False:
                    raise RuntimeError(
                        f"OA 人员同步接口返回业务失败: {body.get('message') or body.get('detail') or 'flag/success=false'}"
                    )
                if body.get("code") not in (None, 0, "0"):
                    raise RuntimeError(f"OA 人员同步接口返回错误码 code={body.get('code')}")
                if body.get("errcode") not in (None, 0, "0"):
                    raise RuntimeError(f"OA 人员同步接口返回错误码 errcode={body.get('errcode')}")
                snap_val = _clean_str(body.get("snapshot_date"))
                if snap_val:
                    snapshot_date = snap_val
                raw_list = body.get("data")
            elif isinstance(body, list):
                raw_list = body
            else:
                raise RuntimeError("OA 人员同步接口返回结构无效")

            if not isinstance(raw_list, list) or len(raw_list) == 0:
                raise RuntimeError("OA 人员同步接口返回空列表，已触发安全熔断中止同步")

            employees = session.query(Employee).options(joinedload(Employee.token)).all()
            employees_by_no = {emp.emp_no: emp for emp in employees}

            updated = 0
            deactivated = 0
            skipped = 0
            warnings: List[str] = []
            seen_workcodes: set[str] = set()

            for row in raw_list:
                if not isinstance(row, dict):
                    skipped += 1
                    warnings.append("存在非对象格式的人员记录，已跳过")
                    continue

                workcode = _clean_str(row.get("workcode"))
                if not workcode:
                    skipped += 1
                    continue

                seen_workcodes.add(workcode)

                emp = employees_by_no.get(workcode)
                if not emp:
                    skipped += 1
                    continue

                profile_changed = False
                new_name = _clean_str(row.get("lastname"))
                if new_name and new_name != emp.name:
                    emp.name = new_name
                    profile_changed = True

                new_dept = _clean_str(row.get("departmentname"))
                if new_dept and new_dept != emp.department:
                    emp.department = new_dept
                    profile_changed = True

                new_dept_code = _clean_str(row.get("dept_code"))
                if new_dept_code and new_dept_code != emp.dept_code:
                    emp.dept_code = new_dept_code
                    profile_changed = True

                new_job_title = _clean_str(row.get("jobtitlename"))
                if new_job_title and new_job_title != emp.job_title:
                    emp.job_title = new_job_title
                    profile_changed = True

                raw_seclevel = row.get("seclevel")
                if raw_seclevel is not None:
                    seclevel_str = str(raw_seclevel).strip()
                    if seclevel_str != "" and seclevel_str != emp.seclevel:
                        emp.seclevel = seclevel_str
                        profile_changed = True

                if profile_changed:
                    updated += 1

                raw_status = row.get("status")
                if raw_status is None or str(raw_status).strip() == "":
                    warnings.append(f"工号 {workcode} 缺少 status 字段，已跳过状态变更")
                else:
                    status_str = str(raw_status).strip()
                    if status_str != "1" and emp.is_active is True:
                        emp.is_active = False
                        cascade_warnings = await deactivate_employee_cascade(
                            emp, reason="oa_sync_inactive"
                        )
                        for w in cascade_warnings:
                            warnings.append(f"工号 {workcode}: {w}")
                        deactivated += 1

            # 对账本地在职但已从 OA 全量返回中消失的人员（如物理删除的离职人员）
            active_before = [emp for emp in employees if emp.is_active is True]
            missing_active = [
                emp for emp in active_before if emp.emp_no not in seen_workcodes
            ]
            if missing_active:
                covered_count = len(active_before) - len(missing_active)
                # 安全阈值：至少覆盖 80% 本地当前在职人员（防止接口截断或异常过滤导致批量误停）
                if active_before and covered_count > 0 and (covered_count / len(active_before)) >= 0.8:
                    for emp in missing_active:
                        emp.is_active = False
                        cascade_warnings = await deactivate_employee_cascade(
                            emp, reason="oa_sync_missing"
                        )
                        warnings.append(
                            f"工号 {emp.emp_no} ({emp.name}) 未出现在 OA 返回列表中，已自动停用"
                        )
                        for w in cascade_warnings:
                            warnings.append(f"工号 {emp.emp_no}: {w}")
                        deactivated += 1
                else:
                    warnings.append(
                        f"检测到 {len(missing_active)}/{len(active_before)} 名在职员工未出现在 OA 返回列表中"
                        "（缺失比例超过 20% 安全阈值），已跳过自动停用以防误伤"
                    )

            session.commit()
            return {
                "fetched": len(raw_list),
                "updated": updated,
                "deactivated": deactivated,
                "skipped": skipped,
                "snapshot_date": snapshot_date,
                "warnings": warnings,
            }
        except Exception:
            session.rollback()
            raise
        finally:
            if own_session:
                session.close()
