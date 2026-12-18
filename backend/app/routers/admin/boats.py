"""管理端：艇型与艇台账、当日不可用。"""

import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, NotFound, ok
from app.models import Boat, BoatType, BoatUnavailability, Booking, Member, TimeSlot
from app.routers.admin.deps import current_staff_api, parse_date
from app.schemas.admin import (
    ApiOk,
    BoatCreate,
    BoatListResponse,
    BoatResponse,
    BoatTypeListResponse,
    BoatTypeUpdate,
    BoatUpdate,
    ClearedResponse,
    IdResponse,
    UnavailableListResponse,
    UnavailableRequest,
    UnavailableSetResponse,
)
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service

router = APIRouter(tags=["管理端-艇"])


# --------------------------------------------------------------------------
# 艇型库存
# --------------------------------------------------------------------------


@router.get("/boat-types", response_model=ApiOk[BoatTypeListResponse])
def list_boat_types(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff_api)
):
    rows = db.scalars(select(BoatType).order_by(BoatType.display_order)).all()
    return ok(
        {
            "items": [
                {
                    "id": bt.id,
                    "code": bt.code,
                    "name": bt.name,
                    "seat_count": bt.seat_count,
                    "oar_count": bt.oar_count,
                    # 库存 = 该型在册可用艇数（台账统计）
                    "capacity": db.scalar(
                        select(func.count(Boat.id)).where(
                            Boat.boat_type_id == bt.id, Boat.status == "in_service"
                        )
                    )
                    or 0,
                    "display_order": bt.display_order,
                }
                for bt in rows
            ]
        }
    )


@router.put("/boat-types/{boat_type_id}", response_model=ApiOk[IdResponse])
def update_boat_type(
    boat_type_id: int,
    payload: BoatTypeUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """调整某艇型的名称与显示顺序。"""
    bt = db.get(BoatType, boat_type_id)
    if bt is None:
        raise NotFound("艇型不存在")
    if payload.name:
        bt.name = payload.name
    if payload.display_order is not None:
        bt.display_order = payload.display_order
    db.commit()
    return ok({"id": bt.id})


# --------------------------------------------------------------------------
# 艇台账
# --------------------------------------------------------------------------


def _boat_view(db: Session, b: Boat) -> dict:
    boat_type = db.get(BoatType, b.boat_type_id)
    return {
        "id": b.id,
        "code": b.code,
        "boat_type_id": b.boat_type_id,
        "boat_type_code": boat_type.code if boat_type else None,
        "status": b.status,
        "note": b.note,
    }


@router.get("/boats", response_model=ApiOk[BoatListResponse])
def list_boats(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff_api)
):
    rows = db.scalars(select(Boat).order_by(Boat.code)).all()
    return ok({"items": [_boat_view(db, b) for b in rows]})


def _require_type(db: Session, boat_type_id: int) -> None:
    if db.get(BoatType, boat_type_id) is None:
        raise AppError("艇型不存在", 40000, 400)


@router.post("/boats", response_model=ApiOk[IdResponse])
def create_boat(
    payload: BoatCreate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    _require_type(db, payload.boat_type_id)
    boat = scheduling_service.create_boat(
        db, payload.code, payload.boat_type_id, payload.note
    )
    db.commit()
    return ok({"id": boat.id})


@router.put("/boats/{boat_id}", response_model=ApiOk[BoatResponse])
def update_boat(
    boat_id: int,
    payload: BoatUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    if payload.status is not None and payload.status not in ("in_service", "retired"):
        raise AppError("艇状态只能是 可用 或 停用", 40000, 400)
    if db.get(Boat, boat_id) is None:
        raise NotFound("艇不存在")
    _require_type(db, payload.boat_type_id)
    boat = scheduling_service.update_boat(
        db, boat_id, payload.code, payload.boat_type_id, payload.note, payload.status
    )
    db.commit()
    return ok(_boat_view(db, boat))


@router.delete("/boats/{boat_id}", response_model=ApiOk[None])
def delete_boat(
    boat_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    scheduling_service.delete_boat(db, boat_id)
    db.commit()
    return ok(None)


# --------------------------------------------------------------------------
# 当日不可用
# --------------------------------------------------------------------------


@router.get("/boats/unavailable", response_model=ApiOk[UnavailableListResponse])
def list_unavailable(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff_api)
):
    """只列今天及以后的记录，并数出当天约在这条艇上的有效预约（它们不会被自动取消）。"""
    today = dt.date.today()
    records = db.execute(
        select(BoatUnavailability, Boat)
        .join(Boat, Boat.id == BoatUnavailability.boat_id)
        .where(BoatUnavailability.date >= today)
        .order_by(BoatUnavailability.date, Boat.code)
    ).all()
    booked = {
        (boat_id, day): count
        for boat_id, day, count in db.execute(
            select(Booking.boat_id, TimeSlot.date, func.count(Booking.id))
            .join(TimeSlot, TimeSlot.id == Booking.time_slot_id)
            .where(
                TimeSlot.date >= today,
                Booking.status != booking_service.STATUS_CANCELLED,
            )
            .group_by(Booking.boat_id, TimeSlot.date)
        ).all()
    }
    items = []
    for record, boat in records:
        boat_type = db.get(BoatType, boat.boat_type_id)
        items.append(
            {
                "boat_id": boat.id,
                "boat_code": boat.code,
                "boat_type_code": boat_type.code if boat_type else None,
                "date": record.date.isoformat(),
                "reason": record.reason,
                "bookings": booked.get((boat.id, record.date), 0),
            }
        )
    return ok({"items": items})


@router.post("/boats/{boat_id}/unavailable", response_model=ApiOk[UnavailableSetResponse])
def set_unavailable(
    boat_id: int,
    payload: UnavailableRequest,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """登记某艇某日不可用（维修、损坏），并重算当天各时间片的艇型容量。"""
    boat = db.get(Boat, boat_id)
    if boat is None:
        raise NotFound("艇不存在")
    day = parse_date(payload.date)
    if day < dt.date.today():
        # 列表只列今天及以后的记录：过去的日期登记了也看不见、没法从页面上恢复
        raise AppError("只能登记今天及以后的日期", 40000, 400)
    if boat.status != "in_service":
        raise AppError("只能登记在役的艇", 40000, 400)
    reason = (payload.reason or "").strip()
    if len(reason) > 64:  # reason 列的长度
        raise AppError("原因最多 64 个字", 40000, 400)
    scheduling_service.set_boat_unavailable(db, boat_id, day, reason or None)
    scheduling_service.refresh_day_capacity(db, day)
    db.commit()
    return ok({"boat_id": boat_id, "date": day.isoformat()})


@router.delete("/boats/{boat_id}/unavailable", response_model=ApiOk[ClearedResponse])
def clear_unavailable(
    boat_id: int,
    date: str,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """恢复某艇某日可用，并重算当天容量。"""
    day = parse_date(date)
    if db.get(Boat, boat_id) is None:
        raise NotFound("艇不存在")
    row = db.scalars(
        select(BoatUnavailability).where(
            BoatUnavailability.boat_id == boat_id, BoatUnavailability.date == day
        )
    ).first()
    if row is None:
        raise NotFound("不可用记录不存在")
    db.delete(row)
    db.flush()
    scheduling_service.refresh_day_capacity(db, day)
    db.commit()
    return ok({"cleared": True})
