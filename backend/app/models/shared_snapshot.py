from __future__ import annotations

from datetime import datetime
from sqlalchemy import Boolean, Column, DateTime, Integer, String, Text

from backend.app.core.database import Base


class SharedSnapshot(Base):
    """AI 分析成果结构化快照（短链分享持久化模型）"""

    __tablename__ = "shared_snapshots"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    short_code = Column(String(16), unique=True, index=True, nullable=False)
    emp_no = Column(String(64), index=True, nullable=False)
    emp_name = Column(String(64), nullable=False, default="")
    department = Column(String(128), nullable=False, default="")
    title = Column(String(128), nullable=False)
    description = Column(String(500), nullable=False, default="")
    payload_json = Column(Text, nullable=False)
    access_scope = Column(String(16), nullable=False, default="intranet")
    view_count = Column(Integer, nullable=False, default=0)
    like_count = Column(Integer, nullable=False, default=0)
    is_revoked = Column(Boolean, index=True, nullable=False, default=False)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
