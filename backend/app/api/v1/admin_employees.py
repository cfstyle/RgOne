from __future__ import annotations
import csv
import io
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, File, HTTPException, Query, Request, UploadFile, status
from fastapi.responses import StreamingResponse
import openpyxl
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session
from backend.app.core.config import settings
from backend.app.core.database import get_db
from backend.app.core.datetime_utils import to_utc_iso
from backend.app.api.deps import (
    get_current_admin,
    is_admin_record_effective,
    require_operator_or_super,
    require_super_admin,
)
from backend.app.models.employee import Employee
from backend.app.models.admin_user import ADMIN_ROLES, AdminUser, normalize_admin_role
from backend.app.models.token import UserToken
from backend.app.services.audit_service import AuditService
from backend.app.services.hub_client import CapabilityHubClient
from backend.app.services.new_api_client import new_api_client
from backend.app.services.oa_user_sync_service import (
    _get_config as get_oa_user_sync_api,
    deactivate_employee_cascade,
    sync_employees_from_oa,
)

router = APIRouter(prefix="/admin/employees", tags=["管理员员工白名单管理"])


@router.get("/name-map", summary="获取全量员工工号与姓名映射字典")
def get_employee_name_map(
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db),
):
    """不过滤离职/禁用状态，确保历史审计记录仍可还原员工姓名"""
    rows = db.query(Employee.emp_no, Employee.name).all()
    return {emp_no: name for emp_no, name in rows if emp_no}


class EmployeeCreate(BaseModel):
    emp_no: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=64)
    department: str = Field(..., min_length=1, max_length=128)
    dept_code: Optional[str] = Field(None, max_length=32)
    job_title: Optional[str] = Field(None, max_length=128)
    seclevel: Optional[str] = Field(None, max_length=16)
    phone_last4: Optional[str] = Field(None, max_length=4)
    is_active: bool = True


class EmployeeUpdate(BaseModel):
    name: Optional[str] = None
    department: Optional[str] = None
    dept_code: Optional[str] = Field(None, max_length=32)
    job_title: Optional[str] = Field(None, max_length=128)
    seclevel: Optional[str] = Field(None, max_length=16)
    phone_last4: Optional[str] = None
    is_active: Optional[bool] = None


class EmployeeAdminRoleUpdate(BaseModel):
    role: Optional[str] = Field(None, description="null/'none' 撤销后台权限，或 auditor / operator / super_admin")


def _count_effective_super_admins(db: Session, exclude_emp_no: Optional[str] = None) -> int:
    rows = db.query(AdminUser).filter(AdminUser.is_active.is_(True)).all()
    count = 0
    for row in rows:
        if normalize_admin_role(row.role) != "super_admin":
            continue
        # 关闭密码登录时，本地应急账号不可登录，不计入可兜底超管
        if not settings.ADMIN_PASSWORD_LOGIN_ENABLED and not row.emp_no:
            continue
        if exclude_emp_no and row.emp_no == exclude_emp_no:
            continue
        if is_admin_record_effective(db, row):
            count += 1
    return count


def _normalize_optional_str(val: Optional[str]) -> Optional[str]:
    if val is None:
        return None
    cleaned = val.strip()
    return cleaned if cleaned else None


@router.get("", summary="分页获取员工名单列表")
def list_employees(
    page: int = Query(1, ge=1),
    page_size: int = Query(15, ge=1, le=100),
    keyword: Optional[str] = Query(None),
    is_active: Optional[bool] = Query(None),
    admin_role: Optional[str] = Query("all", description="all / any_admin / super_admin / operator / auditor / none"),
    admin: AdminUser = Depends(get_current_admin),
    db: Session = Depends(get_db)
):
    query = db.query(Employee)
    if keyword:
        kw = f"%{keyword.strip()}%"
        query = query.filter(
            (Employee.emp_no.ilike(kw))
            | (Employee.name.ilike(kw))
            | (Employee.department.ilike(kw))
            | (Employee.dept_code.ilike(kw))
            | (Employee.job_title.ilike(kw))
        )
    if is_active is not None:
        query = query.filter(Employee.is_active == is_active)

    role_filter = (admin_role or "all").strip().lower()
    if role_filter and role_filter != "all":
        active_admin_rows = db.query(AdminUser).filter(
            AdminUser.emp_no.isnot(None),
            AdminUser.is_active.is_(True),
        ).all()
        matched_emp_nos: List[str] = []
        all_admin_emp_nos: List[str] = []
        for adm_row in active_admin_rows:
            if not adm_row.emp_no:
                continue
            all_admin_emp_nos.append(adm_row.emp_no)
            if normalize_admin_role(adm_row.role) == role_filter:
                matched_emp_nos.append(adm_row.emp_no)

        if role_filter == "any_admin":
            query = query.filter(Employee.emp_no.in_(all_admin_emp_nos)) if all_admin_emp_nos else query.filter(Employee.id == -1)
        elif role_filter == "none":
            if all_admin_emp_nos:
                query = query.filter(~Employee.emp_no.in_(all_admin_emp_nos))
        elif role_filter in ADMIN_ROLES:
            query = query.filter(Employee.emp_no.in_(matched_emp_nos)) if matched_emp_nos else query.filter(Employee.id == -1)

    total = query.count()
    records = query.order_by(Employee.id.desc()).offset((page - 1) * page_size).limit(page_size).all()

    emp_nos = [r.emp_no for r in records if r.emp_no]
    admin_map: Dict[str, AdminUser] = {}
    if emp_nos:
        for adm in db.query(AdminUser).filter(AdminUser.emp_no.in_(emp_nos)).all():
            if adm.emp_no:
                admin_map[adm.emp_no] = adm

    items = []
    for r in records:
        adm = admin_map.get(r.emp_no)
        items.append({
            "id": r.id,
            "emp_no": r.emp_no,
            "name": r.name,
            "department": r.department,
            "dept_code": r.dept_code,
            "job_title": r.job_title,
            "seclevel": r.seclevel,
            "phone_last4": r.phone_last4,
            "is_active": r.is_active,
            "hub_sync_status": r.hub_sync_status,
            "has_token": r.token is not None,
            "token_id": r.token.id if r.token else None,
            "token_status": r.token.status if r.token else None,
            "admin_role": normalize_admin_role(adm.role) if (adm and adm.is_active) else None,
            "admin_is_active": bool(adm.is_active) if adm else False,
            "created_at": to_utc_iso(r.created_at),
        })

    return {
        "success": True,
        "total": total,
        "page": page,
        "page_size": page_size,
        "items": items,
    }


@router.post("", summary="单条新增员工")
def create_employee(
    emp_data: EmployeeCreate,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    emp_no = emp_data.emp_no.strip()
    exists = db.query(Employee).filter(Employee.emp_no == emp_no).first()
    if exists:
        raise HTTPException(status_code=400, detail=f"工号 {emp_no} 已存在")

    new_emp = Employee(
        emp_no=emp_no,
        name=emp_data.name.strip(),
        department=emp_data.department.strip(),
        dept_code=_normalize_optional_str(emp_data.dept_code),
        job_title=_normalize_optional_str(emp_data.job_title),
        seclevel=_normalize_optional_str(emp_data.seclevel),
        phone_last4=_normalize_optional_str(emp_data.phone_last4),
        is_active=emp_data.is_active
    )
    db.add(new_emp)
    db.flush()
    AuditService.record_admin_action(
        db,
        admin,
        action="employee.create",
        category="config",
        target_type="employee",
        target_id=new_emp.emp_no,
        target_name=new_emp.name,
        detail={"department": new_emp.department, "is_active": new_emp.is_active},
        request=request,
    )
    db.commit()
    db.refresh(new_emp)

    return {"success": True, "message": "员工已新增", "id": new_emp.id}


@router.put("/{emp_id}/admin-role", summary="一键授权/切换员工 One Console 后台角色（仅 super_admin）")
def update_employee_admin_role(
    emp_id: int,
    body: EmployeeAdminRoleUpdate,
    request: Request,
    admin: AdminUser = Depends(require_super_admin),
    db: Session = Depends(get_db),
):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="员工记录未找到")

    raw_role = (body.role or "").strip().lower()
    target_role: Optional[str] = None if raw_role in ("", "none", "null") else raw_role
    if target_role is not None and target_role not in ADMIN_ROLES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"无效角色: {body.role}，仅允许 none / auditor / operator / super_admin",
        )

    if target_role is not None and not emp.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="已停用员工不可授予后台权限",
        )

    existing = db.query(AdminUser).filter(
        (AdminUser.emp_no == emp.emp_no) | (AdminUser.username == emp.emp_no)
    ).first()
    before_role = normalize_admin_role(existing.role) if (existing and existing.is_active) else None

    if (
        before_role == "super_admin"
        and target_role != "super_admin"
        and _count_effective_super_admins(db, exclude_emp_no=emp.emp_no) == 0
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不能撤销或降级最后一个活跃的 super_admin，以免后台锁死",
        )

    if target_role is None:
        if existing:
            existing.is_active = False
    else:
        if existing:
            existing.username = emp.emp_no
            existing.emp_no = emp.emp_no
            existing.display_name = emp.name or emp.emp_no
            existing.password_hash = ""
            existing.role = target_role
            existing.is_active = True
        else:
            db.add(
                AdminUser(
                    username=emp.emp_no,
                    emp_no=emp.emp_no,
                    display_name=emp.name or emp.emp_no,
                    password_hash="",
                    role=target_role,
                    is_active=True,
                )
            )

    AuditService.record_admin_action(
        db,
        admin,
        action="admin_user.role.update",
        category="security",
        target_type="employee",
        target_id=emp.emp_no,
        target_name=emp.name,
        detail={"before_role": before_role, "after_role": target_role},
        request=request,
    )
    db.commit()

    return {
        "success": True,
        "message": "后台授权已更新",
        "emp_no": emp.emp_no,
        "admin_role": target_role,
    }


@router.put("/{emp_id}", summary="修改员工信息")
async def update_employee(
    emp_id: int,
    emp_data: EmployeeUpdate,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="员工记录未找到")

    updates = emp_data.model_dump(exclude_unset=True)
    status_warning = ""
    before_active = bool(emp.is_active)

    if updates.get("is_active") is False and emp.is_active is True:
        bound_admin = db.query(AdminUser).filter(
            AdminUser.emp_no == emp.emp_no,
            AdminUser.is_active.is_(True),
        ).first()
        if (
            bound_admin
            and normalize_admin_role(bound_admin.role) == "super_admin"
            and _count_effective_super_admins(db, exclude_emp_no=emp.emp_no) == 0
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="不能停用最后一个活跃的 super_admin 对应员工",
            )

    if "is_active" in updates:
        target_active = updates["is_active"]
        if target_active is False and emp.is_active is True:
            cascade_warnings = await deactivate_employee_cascade(emp, reason="employee_disabled")
            if cascade_warnings:
                status_warning = "".join(f"；但{w}" for w in cascade_warnings)
        elif target_active is True and emp.is_active is False:
            if emp.token and emp.token.new_api_token_id and emp.token.status in ("disabled", "gateway_disable_pending"):
                try:
                    await new_api_client.update_token_status(emp.token.new_api_token_id, 1)
                    emp.token.status = "active"
                except Exception as e:
                    status_warning = f"；但网关恢复启用失败 ({str(e)})"
            hub_ok, hub_msg = await CapabilityHubClient.sync_employee_status(
                emp.emp_no, is_active=True, reason="employee_restored"
            )
            if hub_ok:
                emp.hub_sync_status = "synced"
            else:
                emp.hub_sync_status = "hub_restore_pending"
                status_warning += f"；但能力中心恢复失败 ({hub_msg})，已标记待重试"

    for k, v in updates.items():
        if k in ("dept_code", "job_title", "seclevel", "phone_last4"):
            v = _normalize_optional_str(v)
        elif k in ("name", "department") and isinstance(v, str):
            v = v.strip()
        setattr(emp, k, v)

    AuditService.record_admin_action(
        db,
        admin,
        action="employee.update",
        category="security" if ("is_active" in updates and updates["is_active"] != before_active) else "config",
        target_type="employee",
        target_id=emp.emp_no,
        target_name=emp.name,
        detail={"updates": updates, "before_is_active": before_active, "warning": status_warning},
        request=request,
    )
    db.commit()
    msg = "员工信息已修改" + status_warning
    return {"success": True, "message": msg}


@router.post("/{emp_id}/retry-hub-sync", summary="重试同步员工状态至 Capability Hub")
async def retry_hub_sync(
    emp_id: int,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="员工记录未找到")

    hub_ok, hub_msg = await CapabilityHubClient.sync_employee_status(
        emp.emp_no,
        is_active=bool(emp.is_active),
        reason="retry_sync",
    )
    if not hub_ok:
        raise HTTPException(status_code=502, detail=f"能力中心同步失败: {hub_msg}")

    emp.hub_sync_status = "synced"
    AuditService.record_admin_action(
        db,
        admin,
        action="employee.retry_hub_sync",
        category="security",
        target_type="employee",
        target_id=emp.emp_no,
        target_name=emp.name,
        detail={"is_active": bool(emp.is_active)},
        request=request,
    )
    db.commit()
    return {"success": True, "message": "能力中心状态同步成功"}


@router.post("/{emp_id}/retry-disable-token", summary="重试吊销/禁用停用员工的网关 Token")
async def retry_disable_employee_token(
    emp_id: int,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="员工记录未找到")
    if emp.is_active:
        raise HTTPException(status_code=400, detail="该员工处于在职启用状态，无需重试吊销")
    if not emp.token or not emp.token.new_api_token_id:
        return {"success": True, "message": "该员工无关联网关 Token，无需处理"}

    try:
        await new_api_client.update_token_status(emp.token.new_api_token_id, 2)
        emp.token.status = "disabled"
        AuditService.record_admin_action(
            db,
            admin,
            action="employee.retry_disable_token",
            category="security",
            target_type="employee",
            target_id=emp.emp_no,
            target_name=emp.name,
            request=request,
        )
        db.commit()
        return {"success": True, "message": "网关 Token 已成功禁用"}
    except Exception as e:
        raise HTTPException(status_code=502, detail=f"网关调用失败: {str(e)}")


@router.delete("/{emp_id}", summary="删除员工")
async def delete_employee(
    emp_id: int,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    emp = db.query(Employee).filter(Employee.id == emp_id).first()
    if not emp:
        raise HTTPException(status_code=404, detail="员工记录未找到")

    bound_admin = db.query(AdminUser).filter(
        AdminUser.emp_no == emp.emp_no,
        AdminUser.is_active.is_(True),
    ).first()
    if (
        bound_admin
        and normalize_admin_role(bound_admin.role) == "super_admin"
        and _count_effective_super_admins(db, exclude_emp_no=emp.emp_no) == 0
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="不能删除最后一个活跃的 super_admin 对应员工",
        )

    if emp.token and emp.token.new_api_token_id:
        try:
            await new_api_client.delete_token(emp.token.new_api_token_id)
        except Exception as e:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"网关关联 Token 吊销失败，已中止删除以防止残留孤儿 Token: {str(e)}"
            )

    hub_ok, hub_msg = await CapabilityHubClient.sync_employee_status(
        emp.emp_no, is_active=False, reason="employee_deleted"
    )
    if not hub_ok:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"能力中心凭证吊销失败，已中止删除以防止残留权限: {hub_msg}"
        )

    emp_no_snap = emp.emp_no
    emp_name_snap = emp.name
    if bound_admin:
        bound_admin.is_active = False
    db.delete(emp)
    AuditService.record_admin_action(
        db,
        admin,
        action="employee.delete",
        category="security",
        target_type="employee",
        target_id=emp_no_snap,
        target_name=emp_name_snap,
        request=request,
    )
    db.commit()
    return {"success": True, "message": "员工及关联网关凭证已彻底删除"}


@router.get("/template", summary="下载员工名单 Excel 批量导入模板")
def download_import_template(admin: AdminUser = Depends(get_current_admin)):
    """生成并导出标准的 .xlsx 格式模版"""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "员工白名单导入"

    # 表头
    headers = ["工号*", "姓名*", "所属部门*", "手机号后4位(可选)", "机构编码(可选)", "岗位(可选)"]
    ws.append(headers)

    # 示范数据（行内 8 位工号格式）
    ws.append(["06700956", "陈飞", "金融科技部 · 核心架构组", "0956", "320600001", "架构师"])
    ws.append(["06701099", "李华", "运营管理部 · 结算清算组", "1099", "320622044", "运营专员"])

    # 调整列宽
    for col in ws.columns:
        max_len = max(len(str(cell.value or '')) for cell in col)
        col_letter = openpyxl.utils.get_column_letter(col[0].column)
        ws.column_dimensions[col_letter].width = max(max_len * 2 + 4, 15)

    buffer = io.BytesIO()
    wb.save(buffer)
    buffer.seek(0)

    return StreamingResponse(
        buffer,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={
            "Content-Disposition": 'attachment; filename="employee_import_template.xlsx"'
        }
    )


@router.post("/import", summary="批量导入员工白名单 (支持 .xlsx 与 .csv)")
async def import_employees(
    request: Request,
    file: UploadFile = File(...),
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db)
):
    """
    解析 Excel 或 CSV 文件，支持增量新建与已有工号覆盖更新
    返回导入报告：新建数、更新数、跳过数及错误明细
    """
    filename = file.filename or ""
    content = await file.read()

    created_count = 0
    updated_count = 0
    skipped_count = 0
    errors: List[str] = []

    rows: List[List[str]] = []

    if filename.endswith(".xlsx") or filename.endswith(".xls"):
        try:
            wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
            ws = wb.active
            for row in ws.iter_rows(values_only=True):
                rows.append([str(c).strip() if c is not None else "" for c in row])
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"解析 Excel 失败: {str(e)}")
    elif filename.endswith(".csv"):
        try:
            text = content.decode("utf-8-sig")
            reader = csv.reader(io.StringIO(text))
            for row in reader:
                rows.append([c.strip() for c in row])
        except Exception as e:
            raise HTTPException(status_code=400, detail=f"解析 CSV 失败: {str(e)}")
    else:
        raise HTTPException(status_code=400, detail="仅支持上传 .xlsx 或 .csv 格式的文件")

    if not rows or len(rows) < 2:
        raise HTTPException(status_code=400, detail="文件内容为空或仅包含表头")

    # 识别表头映射（兼容老 4 列模板与新增可选列，未匹配表头时回退固定位置下标）
    col_map = _resolve_import_columns(rows[0])

    # 跳过第 1 行表头
    for idx, r in enumerate(rows[1:], start=2):
        if not r or not any(r):
            continue
        emp_no = _cell_at(r, col_map.get("emp_no"))
        name = _cell_at(r, col_map.get("name"))
        dept = _cell_at(r, col_map.get("department")) or "科技部"
        phone = _cell_at(r, col_map.get("phone_last4")) or None
        dept_code = _cell_at(r, col_map.get("dept_code")) or None
        job_title = _cell_at(r, col_map.get("job_title")) or None

        if not emp_no or not name:
            skipped_count += 1
            errors.append(f"第 {idx} 行：工号或姓名为空，已跳过")
            continue

        emp = db.query(Employee).filter(Employee.emp_no == emp_no).first()
        if emp:
            emp.name = name
            emp.department = dept
            if phone:
                emp.phone_last4 = phone[:4]
            if dept_code:
                emp.dept_code = dept_code[:32]
            if job_title:
                emp.job_title = job_title[:128]
            # 保持原有 is_active 状态，严禁普通名册批量导入自动复职！复职必须通过显式操作
            updated_count += 1
        else:
            new_emp = Employee(
                emp_no=emp_no,
                name=name,
                department=dept,
                dept_code=dept_code[:32] if dept_code else None,
                job_title=job_title[:128] if job_title else None,
                phone_last4=phone[:4] if phone else None,
                is_active=True
            )
            db.add(new_emp)
            created_count += 1

    AuditService.record_admin_action(
        db,
        admin,
        action="employee.import",
        category="config",
        target_type="employee_batch",
        target_name=filename,
        detail={
            "filename": filename,
            "created": created_count,
            "updated": updated_count,
            "skipped": skipped_count,
        },
        request=request,
    )
    db.commit()

    return {
        "success": True,
        "message": f"导入完成：新增 {created_count} 条，更新 {updated_count} 条，跳过 {skipped_count} 条",
        "data": {
            "created": created_count,
            "updated": updated_count,
            "skipped": skipped_count,
            "errors": errors[:10],
        }
    }


def _cell_at(row: List[str], idx: Optional[int]) -> str:
    if idx is None or idx < 0 or idx >= len(row):
        return ""
    return row[idx].strip()


def _resolve_import_columns(header_row: List[str]) -> Dict[str, Optional[int]]:
    """按表头关键词匹配列下标；若未识别出工号与姓名列，回退至标准位置下标。"""
    mapped: Dict[str, Optional[int]] = {}
    for idx, raw_cell in enumerate(header_row):
        h = raw_cell.strip().lower().replace("*", "").replace("（", "(").replace("）", ")")
        if not h:
            continue
        if "emp_no" in h or "工号" in h or "workcode" in h:
            mapped.setdefault("emp_no", idx)
        elif "dept_code" in h or "机构编码" in h or "部门编码" in h:
            mapped.setdefault("dept_code", idx)
        elif "job_title" in h or "jobtitlename" in h or "job" in h or "岗位" in h or "职务" in h:
            mapped.setdefault("job_title", idx)
        elif "department" in h or "所属部门" in h or "部门" in h:
            mapped.setdefault("department", idx)
        elif "phone" in h or "手机" in h:
            mapped.setdefault("phone_last4", idx)
        elif "姓名" in h or h in ("name", "lastname") or ("name" in h and "dept" not in h and "job" not in h):
            mapped.setdefault("name", idx)

    if "emp_no" not in mapped or "name" not in mapped:
        return {
            "emp_no": 0,
            "name": 1,
            "department": 2,
            "phone_last4": 3,
            "dept_code": 4,
            "job_title": 5,
        }
    return mapped


@router.post("/sync-oa", summary="手动触发 OA 人员组织增量同步")
async def trigger_oa_sync(
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db),
):
    api_url = get_oa_user_sync_api(db)
    if not api_url:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="尚未配置 OA 人员同步接口地址 (oa_user_sync_api)，请先在系统设置中保存配置",
        )
    try:
        result = await sync_employees_from_oa(db=db)
        AuditService.record_admin_action(
            db,
            admin,
            action="employee.oa_sync",
            category="config",
            target_type="oa_sync",
            detail=result,
            request=request,
            detached=True,
        )
        return {
            "success": True,
            "message": f"OA 同步完成：拉取 {result['fetched']} 条，更新 {result['updated']} 人，停用 {result['deactivated']} 人",
            "data": result,
        }
    except Exception as e:
        AuditService.record_admin_action(
            db,
            admin,
            action="employee.oa_sync",
            category="config",
            result="failed",
            target_type="oa_sync",
            request=request,
            error_reason=str(e),
            detached=True,
        )
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"OA 人员同步失败: {str(e)}",
        )
