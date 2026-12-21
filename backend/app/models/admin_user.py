from __future__ import annotations
from datetime import datetime
from sqlalchemy import Column, Integer, String, Boolean, DateTime
from backend.app.core.database import Base

ADMIN_ROLES = ("super_admin", "operator", "auditor")


def normalize_admin_role(role: str | None) -> str:
    val = (role or "").strip().lower()
    if val in ADMIN_ROLES:
        return val
    # 兼容存量数据库旧值 "admin"
    if val == "admin" or not val:
        return "super_admin"
    return "auditor"


class AdminUser(Base):
    __tablename__ = "admin_users"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    username = Column(String(64), unique=True, index=True, nullable=False, comment="管理员登录用户名（工号管理员等于 emp_no）")
    emp_no = Column(String(64), unique=True, index=True, nullable=True, comment="绑定员工工号（本地应急账号为空）")
    display_name = Column(String(64), default="", nullable=False, comment="管理员展示名称")
    password_hash = Column(String(256), default="", nullable=False, comment="bcrypt 密码哈希（工号管理员为空串禁用密码登录）")
    role = Column(String(32), default="super_admin", nullable=False, comment="角色：super_admin / operator / auditor")
    is_active = Column(Boolean, default=True, nullable=False, comment="账号是否启用")
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
