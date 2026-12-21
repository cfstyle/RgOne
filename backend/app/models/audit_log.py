from __future__ import annotations
from datetime import datetime
from sqlalchemy import Column, Integer, String, DateTime, Text
from backend.app.core.database import Base


class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    occurred_at = Column(DateTime, default=datetime.utcnow, index=True, nullable=False, comment="事件发生时间(UTC)")
    actor_type = Column(String(32), nullable=False, comment="主体类型: admin / employee / hub_callback / system")
    actor_id = Column(String(64), index=True, nullable=False, comment="操作人标识（工号或管理员用户名）")
    actor_name = Column(String(64), default="", nullable=False, comment="操作人姓名快照")
    actor_role = Column(String(32), default="", nullable=False, comment="操作时角色快照")
    action = Column(String(64), index=True, nullable=False, comment="规范事件动作枚举")
    category = Column(String(32), index=True, nullable=False, comment="分类: auth / approval / security / config / content")
    result = Column(String(16), index=True, nullable=False, comment="结果: success / failed / denied")
    target_type = Column(String(64), nullable=True, comment="目标对象类型")
    target_id = Column(String(128), nullable=True, comment="目标对象 ID")
    target_name = Column(String(256), nullable=True, comment="目标对象名称快照")
    detail_json = Column(Text, default="{}", nullable=False, comment="脱敏后的结构化详情/diff JSON")
    ip = Column(String(64), default="", nullable=False, comment="客户端可信 IP")
    user_agent = Column(String(512), default="", nullable=False, comment="客户端 User-Agent")
    request_id = Column(String(64), default="", nullable=False, comment="请求追踪 ID")
    error_reason = Column(Text, nullable=True, comment="失败或拒绝简要原因")
