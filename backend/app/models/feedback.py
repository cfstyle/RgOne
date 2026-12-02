from __future__ import annotations

from datetime import datetime
from sqlalchemy import Column, DateTime, Integer, String, Text

from backend.app.core.database import Base


class UserFeedback(Base):
    __tablename__ = "user_feedbacks"

    id = Column(Integer, primary_key=True, index=True, autoincrement=True)
    emp_no = Column(String(64), index=True, nullable=False)
    emp_name = Column(String(64), nullable=False, default="")
    department = Column(String(128), nullable=False, default="")
    category = Column(String(32), nullable=False, default="suggestion")
    content = Column(Text, nullable=False)
    page_context = Column(String(256), nullable=False, default="")
    status = Column(String(32), index=True, nullable=False, default="open")
    admin_note = Column(Text, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)
