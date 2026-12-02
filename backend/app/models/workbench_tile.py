from datetime import datetime

from sqlalchemy import Boolean, Column, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint

from backend.app.core.database import Base


class WorkbenchTile(Base):
    __tablename__ = "workbench_tiles"
    __table_args__ = {"sqlite_autoincrement": True}

    id = Column(Integer, primary_key=True)
    owner_emp_no = Column(String(64), index=True, nullable=True)
    owner_name = Column(String(64), nullable=True)
    title = Column(String(100), nullable=False)
    subtitle = Column(String(240), nullable=False, default="")
    tile_type = Column(String(16), nullable=False)
    icon = Column(String(32), nullable=False)
    payload = Column(Text, nullable=False)
    category = Column(String(64), nullable=True)
    sort_order = Column(Integer, default=0, nullable=False)
    is_enabled = Column(Boolean, default=True, nullable=False)
    is_public = Column(Boolean, default=False, nullable=False)
    star_count = Column(Integer, default=0, nullable=False)
    use_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow, nullable=False)


class WorkbenchTileStar(Base):
    __tablename__ = "workbench_tile_stars"
    __table_args__ = (UniqueConstraint("tile_id", "emp_no"),)

    id = Column(Integer, primary_key=True)
    tile_id = Column(ForeignKey("workbench_tiles.id", ondelete="CASCADE"), index=True, nullable=False)
    emp_no = Column(String(64), index=True, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)


class WorkbenchTileUsageLog(Base):
    __tablename__ = "workbench_tile_usage_logs"

    id = Column(Integer, primary_key=True)
    tile_id = Column(ForeignKey("workbench_tiles.id", ondelete="CASCADE"), index=True, nullable=False)
    emp_no = Column(String(64), index=True, nullable=False)
    used_at = Column(DateTime, default=datetime.utcnow, index=True, nullable=False)
