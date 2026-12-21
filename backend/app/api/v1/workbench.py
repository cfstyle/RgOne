from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import ValidationError
from sqlalchemy import or_
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

from backend.app.api.deps import get_current_admin, get_current_employee, require_operator_or_super
from backend.app.models.admin_user import AdminUser
from backend.app.services.audit_service import AuditService
from backend.app.core.database import get_db
from backend.app.models.employee import Employee
from backend.app.models.workbench_tile import WorkbenchTile, WorkbenchTileStar, WorkbenchTileUsageLog
from backend.app.schemas.workbench_tile import (
    TileList,
    TileRead,
    TileReorder,
    TileStarResponse,
    TileUpdate,
    TileUseResponse,
    TileWrite,
)

router = APIRouter(prefix="/workbench", tags=["工作台磁贴"])
admin_router = APIRouter(
    prefix="/admin/workbench", tags=["工作台磁贴管理"], dependencies=[Depends(get_current_admin)]
)


def _visible_filter(emp_no: str):
    return or_(
        WorkbenchTile.owner_emp_no == emp_no,
        WorkbenchTile.owner_emp_no.is_(None) & WorkbenchTile.is_enabled.is_(True),
        WorkbenchTile.is_public.is_(True) & WorkbenchTile.is_enabled.is_(True),
    )


def _serialize_tile(
    tile: WorkbenchTile,
    emp_no: str | None = None,
    starred_ids: set[int] | None = None,
) -> TileRead:
    data = TileRead.model_validate(tile)
    data.is_public = True if tile.owner_emp_no is None else bool(tile.is_public)
    data.is_mine = emp_no is not None and tile.owner_emp_no == emp_no
    data.starred = starred_ids is not None and tile.id in starred_ids
    return data


def find_tile(db: Session, tile_id: int, owner: str | None) -> WorkbenchTile:
    tile = db.query(WorkbenchTile).filter_by(id=tile_id, owner_emp_no=owner).first()
    if tile is None:
        raise HTTPException(404, "磁贴不存在")
    return tile


def _find_visible_tile(db: Session, tile_id: int, emp_no: str) -> WorkbenchTile:
    tile = (
        db.query(WorkbenchTile)
        .filter(WorkbenchTile.id == tile_id, _visible_filter(emp_no))
        .first()
    )
    if tile is None:
        raise HTTPException(404, "磁贴不存在")
    return tile


def create_tile(
    db: Session,
    owner: str | None,
    payload: TileWrite,
    *,
    owner_name: str | None = None,
) -> WorkbenchTile:
    data = payload.model_dump()
    if owner is None:
        data["is_public"] = True
    tile = WorkbenchTile(owner_emp_no=owner, owner_name=owner_name, **data)
    db.add(tile)
    db.commit()
    db.refresh(tile)
    return tile


def update_tile(db: Session, tile: WorkbenchTile, payload: TileUpdate) -> WorkbenchTile:
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        return tile
    if tile.owner_emp_no is None:
        changes["is_public"] = True
    values = {field: getattr(tile, field) for field in TileWrite.model_fields}
    values.update(changes)
    try:
        validated = TileWrite.model_validate(values)
    except ValidationError as exc:
        raise HTTPException(422, "磁贴内容无效，请检查必填项与链接格式") from exc
    values = validated.model_dump(include=set(changes))
    query = db.query(WorkbenchTile).filter_by(id=tile.id, owner_emp_no=tile.owner_emp_no)
    if changes.keys() & {"tile_type", "payload"}:
        # A concurrent update could otherwise invalidate the pair we just validated.
        query = query.filter_by(tile_type=tile.tile_type, payload=tile.payload)
    if not query.update(values, synchronize_session=False):
        raise HTTPException(409, "磁贴已变更，请刷新后重试")
    db.commit()
    db.refresh(tile)
    return tile


@router.get("/tiles", response_model=TileList)
def list_tiles(
    employee: Employee = Depends(get_current_employee), db: Session = Depends(get_db)
):
    tiles = (
        db.query(WorkbenchTile)
        .filter(_visible_filter(employee.emp_no))
        .order_by(
            WorkbenchTile.star_count.desc(),
            WorkbenchTile.use_count.desc(),
            WorkbenchTile.sort_order.asc(),
            WorkbenchTile.id.asc(),
        )
        .all()
    )
    tile_ids = [tile.id for tile in tiles]
    starred_ids: set[int] = set()
    if tile_ids:
        starred_rows = (
            db.query(WorkbenchTileStar.tile_id)
            .filter(
                WorkbenchTileStar.emp_no == employee.emp_no,
                WorkbenchTileStar.tile_id.in_(tile_ids),
            )
            .all()
        )
        starred_ids = {row[0] for row in starred_rows}
    return {"tiles": [_serialize_tile(tile, employee.emp_no, starred_ids) for tile in tiles]}


@router.post("/tiles", response_model=TileRead, status_code=201)
def add_personal_tile(
    payload: TileWrite,
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    tile = create_tile(db, employee.emp_no, payload, owner_name=employee.name)
    return _serialize_tile(tile, employee.emp_no)


@router.post("/tiles/reorder", status_code=204)
def reorder_tiles(
    payload: TileReorder,
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    orders = {item.id: item.sort_order for item in payload.items}
    tiles = db.query(WorkbenchTile).filter(
        WorkbenchTile.owner_emp_no == employee.emp_no, WorkbenchTile.id.in_(orders)
    ).all()
    if len(tiles) != len(orders):
        raise HTTPException(404, "部分个人磁贴不存在")
    for tile in tiles:
        tile.sort_order = orders[tile.id]
    db.commit()
    return Response(status_code=204)


@router.patch("/tiles/{tile_id}", response_model=TileRead)
def edit_personal_tile(
    tile_id: int,
    payload: TileUpdate,
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    tile = update_tile(db, find_tile(db, tile_id, employee.emp_no), payload)
    starred = (
        db.query(WorkbenchTileStar.id)
        .filter_by(tile_id=tile.id, emp_no=employee.emp_no)
        .first()
        is not None
    )
    return _serialize_tile(tile, employee.emp_no, {tile.id} if starred else set())


@router.delete("/tiles/{tile_id}", status_code=204)
def delete_personal_tile(
    tile_id: int, employee: Employee = Depends(get_current_employee), db: Session = Depends(get_db)
):
    tile = find_tile(db, tile_id, employee.emp_no)
    db.query(WorkbenchTileStar).filter_by(tile_id=tile_id).delete(synchronize_session=False)
    db.query(WorkbenchTileUsageLog).filter_by(tile_id=tile_id).delete(synchronize_session=False)
    db.delete(tile)
    db.commit()
    return Response(status_code=204)


@router.post("/tiles/{tile_id}/star", response_model=TileStarResponse)
def toggle_tile_star(
    tile_id: int,
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    _find_visible_tile(db, tile_id, employee.emp_no)
    deleted = (
        db.query(WorkbenchTileStar)
        .filter_by(tile_id=tile_id, emp_no=employee.emp_no)
        .delete(synchronize_session=False)
    )
    if deleted > 0:
        db.query(WorkbenchTile).filter(
            WorkbenchTile.id == tile_id, WorkbenchTile.star_count > 0
        ).update(
            {WorkbenchTile.star_count: WorkbenchTile.star_count - 1},
            synchronize_session=False,
        )
        starred = False
    else:
        result = db.execute(
            insert(WorkbenchTileStar)
            .values(tile_id=tile_id, emp_no=employee.emp_no)
            .on_conflict_do_nothing(index_elements=["tile_id", "emp_no"])
        )
        if result.rowcount:
            db.query(WorkbenchTile).filter(WorkbenchTile.id == tile_id).update(
                {WorkbenchTile.star_count: WorkbenchTile.star_count + 1},
                synchronize_session=False,
            )
        starred = True
    db.commit()
    star_count = db.query(WorkbenchTile.star_count).filter_by(id=tile_id).scalar() or 0
    return {"tile_id": tile_id, "starred": starred, "star_count": star_count}


@router.post("/tiles/{tile_id}/use", response_model=TileUseResponse)
def record_tile_use(
    tile_id: int,
    employee: Employee = Depends(get_current_employee),
    db: Session = Depends(get_db),
):
    _find_visible_tile(db, tile_id, employee.emp_no)
    db.add(WorkbenchTileUsageLog(tile_id=tile_id, emp_no=employee.emp_no, used_at=datetime.utcnow()))
    db.query(WorkbenchTile).filter(WorkbenchTile.id == tile_id).update(
        {WorkbenchTile.use_count: WorkbenchTile.use_count + 1},
        synchronize_session=False,
    )
    db.commit()
    use_count = db.query(WorkbenchTile.use_count).filter_by(id=tile_id).scalar() or 0
    return {"tile_id": tile_id, "use_count": use_count}


@admin_router.get("/presets", response_model=list[TileRead])
def list_presets(db: Session = Depends(get_db)):
    tiles = db.query(WorkbenchTile).filter_by(owner_emp_no=None).order_by(
        WorkbenchTile.sort_order, WorkbenchTile.id
    ).all()
    return [_serialize_tile(tile) for tile in tiles]


@admin_router.post("/presets", response_model=TileRead, status_code=201)
def add_preset(
    payload: TileWrite,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db),
):
    tile = create_tile(db, None, payload)
    AuditService.record_admin_action(
        db,
        admin,
        action="workbench.preset.create",
        category="content",
        target_type="workbench_tile",
        target_id=str(tile.id),
        target_name=tile.title,
        request=request,
        detached=True,
    )
    return _serialize_tile(tile)


@admin_router.patch("/presets/{tile_id}", response_model=TileRead)
def edit_preset(
    tile_id: int,
    payload: TileUpdate,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db),
):
    tile = update_tile(db, find_tile(db, tile_id, None), payload)
    AuditService.record_admin_action(
        db,
        admin,
        action="workbench.preset.update",
        category="content",
        target_type="workbench_tile",
        target_id=str(tile.id),
        target_name=tile.title,
        request=request,
        detached=True,
    )
    return _serialize_tile(tile)


@admin_router.delete("/presets/{tile_id}", status_code=204)
def delete_preset(
    tile_id: int,
    request: Request,
    admin: AdminUser = Depends(require_operator_or_super),
    db: Session = Depends(get_db),
):
    tile = find_tile(db, tile_id, None)
    title_snap = tile.title
    db.query(WorkbenchTileStar).filter_by(tile_id=tile_id).delete(synchronize_session=False)
    db.query(WorkbenchTileUsageLog).filter_by(tile_id=tile_id).delete(synchronize_session=False)
    db.delete(tile)
    AuditService.record_admin_action(
        db,
        admin,
        action="workbench.preset.delete",
        category="content",
        target_type="workbench_tile",
        target_id=str(tile_id),
        target_name=title_snap,
        request=request,
    )
    db.commit()
    return Response(status_code=204)
