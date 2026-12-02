"""管理端：艇型与艇台账、可预约时间范围、教练档期与在场、约课策略。"""

import datetime as dt

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import NotFound, ok
from app.models import Boat, BoatType, Member
from app.security.auth import current_staff
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service

router = APIRouter(prefix="/admin", tags=["管理端"])


# --------------------------------------------------------------------------
# 艇型与艇台账
# --------------------------------------------------------------------------
class BoatTypeUpdate(BaseModel):
    """库存条数由逐条艇台账统计派生，不接受直接修改。"""

    name: str | None = None
    display_order: int | None = None


class BoatCreate(BaseModel):
    code: str = Field(..., min_length=1, max_length=32)
    boat_type_id: int
    note: str | None = None


class UnavailableRequest(BaseModel):
    date: dt.date
    reason: str | None = None


@router.get("/boat-types")
def list_boat_types(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff)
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


@router.put("/boat-types/{boat_type_id}")
def update_boat_type(
    boat_type_id: int,
    payload: BoatTypeUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """调整某艇型的艇池条数。"""
    bt = db.get(BoatType, boat_type_id)
    if bt is None:
        raise NotFound("艇型不存在")
    if payload.name:
        bt.name = payload.name
    if payload.display_order is not None:
        bt.display_order = payload.display_order
    db.commit()
    return ok({"id": bt.id, "capacity": bt.capacity})


@router.get("/boats")
def list_boats(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff)
):
    rows = db.scalars(select(Boat).order_by(Boat.boat_type_id, Boat.code)).all()
    types = {t.id: t for t in db.scalars(select(BoatType)).all()}
    return ok(
        {
            "items": [
                {
                    "id": b.id,
                    "code": b.code,
                    "boat_type_id": b.boat_type_id,
                    "boat_type_code": types[b.boat_type_id].code
                    if b.boat_type_id in types
                    else None,
                    "status": b.status,
                    "note": b.note,
                }
                for b in rows
            ]
        }
    )


@router.post("/boats")
def create_boat(
    payload: BoatCreate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    boat = Boat(code=payload.code, boat_type_id=payload.boat_type_id, note=payload.note)
    db.add(boat)
    db.flush()
    scheduling_service.recalc_boat_type_capacity(db, payload.boat_type_id)
    db.commit()
    return ok({"id": boat.id})


@router.post("/boats/{boat_id}/unavailable")
def set_unavailable(
    boat_id: int,
    payload: UnavailableRequest,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """把某条艇标记为指定日期不可用，并刷新该日各时间片的容量。"""
    scheduling_service.set_boat_unavailable(db, boat_id, payload.date, payload.reason)
    for slot in scheduling_service.list_slots(db, payload.date):
        scheduling_service.refresh_usage_capacity(db, slot)
    db.commit()
    return ok({"boat_id": boat_id, "date": payload.date.isoformat()})


@router.delete("/boats/{boat_id}/unavailable")
def clear_unavailable(
    boat_id: int,
    date: dt.date = Query(...),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    scheduling_service.clear_boat_unavailable(db, boat_id, date)
    for slot in scheduling_service.list_slots(db, date):
        scheduling_service.refresh_usage_capacity(db, slot)
    db.commit()
    return ok({"cleared": True})


# --------------------------------------------------------------------------
# 可预约时间范围
# --------------------------------------------------------------------------
class ClubHoursCreate(BaseModel):
    weekday: int = Field(..., ge=0, le=6)
    start_time: dt.time
    end_time: dt.time
    enabled: bool = True
    valid_from: dt.date | None = None
    valid_to: dt.date | None = None


class ExceptionCreate(BaseModel):
    date: dt.date
    mode: str = Field(..., description="closed / extra")
    start_time: dt.time | None = None
    end_time: dt.time | None = None


@router.get("/club-hours")
def list_club_hours(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff)
):
    rows = db.scalars(scheduling_service.select(scheduling_service.ClubHours)).all()
    return ok(
        {
            "items": [
                {
                    "id": r.id,
                    "weekday": r.weekday,
                    "start_time": r.start_time.strftime("%H:%M"),
                    "end_time": r.end_time.strftime("%H:%M"),
                    "enabled": r.enabled,
                    "valid_from": r.valid_from.isoformat() if r.valid_from else None,
                    "valid_to": r.valid_to.isoformat() if r.valid_to else None,
                }
                for r in sorted(rows, key=lambda x: (x.weekday, x.start_time))
            ]
        }
    )


@router.post("/club-hours")
def create_club_hours(
    payload: ClubHoursCreate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """新增时间窗口。时长必须为 2 小时整数倍。"""
    row = scheduling_service.set_club_hours(
        db,
        payload.weekday,
        payload.start_time,
        payload.end_time,
        payload.enabled,
        valid_from=payload.valid_from,
        valid_to=payload.valid_to,
    )
    db.commit()
    return ok({"id": row.id})


@router.delete("/club-hours/{window_id}")
def delete_club_hours(
    window_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    scheduling_service.delete_club_hours(db, window_id)
    db.commit()
    return ok({"deleted": True})


@router.get("/club-hours/exceptions")
def list_exceptions(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff)
):
    rows = db.scalars(
        scheduling_service.select(scheduling_service.ClubHoursException)
    ).all()
    return ok(
        {
            "items": [
                {
                    "id": r.id,
                    "date": r.date.isoformat(),
                    "mode": r.mode,
                    "start_time": r.start_time.strftime("%H:%M") if r.start_time else None,
                    "end_time": r.end_time.strftime("%H:%M") if r.end_time else None,
                }
                for r in rows
            ]
        }
    )


@router.post("/club-hours/exceptions")
def create_exception(
    payload: ExceptionCreate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    row = scheduling_service.set_exception(
        db, payload.date, payload.mode, payload.start_time, payload.end_time
    )
    db.commit()
    return ok({"id": row.id})


@router.delete("/club-hours/exceptions/{exception_id}")
def delete_exception(
    exception_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    scheduling_service.delete_exception(db, exception_id)
    db.commit()
    return ok({"deleted": True})


@router.post("/slots/generate")
def generate_slots(
    days: int = Query(scheduling_service.DEFAULT_HORIZON_DAYS, ge=1, le=60),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """立即生成未来 N 天的时间片。"""
    count = scheduling_service.generate_upcoming_slots(db, days)
    db.commit()
    return ok({"created": count})


@router.get("/slots")
def list_slots(
    date: dt.date = Query(...),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    slots = scheduling_service.list_slots(db, date)
    return ok(
        {
            "items": [
                {
                    "id": s.id,
                    "date": s.date.isoformat(),
                    "start_text": s.start_time.strftime("%H:%M"),
                    "end_text": s.end_time.strftime("%H:%M"),
                }
                for s in slots
            ]
        }
    )


# --------------------------------------------------------------------------
# 教练档期与在场
# --------------------------------------------------------------------------
class BulkPresence(BaseModel):
    date: dt.date
    coach_ids: list[int] = Field(default_factory=list)
    present: bool = True


class CoachSlotStateUpdate(BaseModel):
    time_slot_id: int
    state: str


@router.post("/coaches/{coach_id}/presence")
def set_presence(
    coach_id: int,
    payload: BulkPresence,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """按日期批量设置某教练是否在场。"""
    count = scheduling_service.bulk_set_presence(
        db, payload.date, [coach_id], payload.present
    )
    db.commit()
    return ok({"updated": count})


@router.post("/coaches/bulk-presence")
def set_bulk_presence(
    payload: BulkPresence,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """按日期批量设置多名教练的到场状态。"""
    count = scheduling_service.bulk_set_presence(
        db, payload.date, payload.coach_ids, payload.present
    )
    db.commit()
    return ok({"updated": count})


@router.put("/coaches/{coach_id}/slots")
def set_coach_slot_state(
    coach_id: int,
    payload: CoachSlotStateUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    """管理员代改某教练在某时间片的状态。"""
    row = scheduling_service.set_coach_state(
        db, coach_id, payload.time_slot_id, payload.state, source="admin"
    )
    db.commit()
    return ok({"state": row.state})


# --------------------------------------------------------------------------
# 约课策略
# --------------------------------------------------------------------------
class PolicyUpdate(BaseModel):
    min_lead_hours: int | None = Field(None, ge=0)
    cancel_deadline_hours: int | None = Field(None, ge=0)
    max_horizon_days: int | None = Field(None, ge=1)
    allow_proxy: bool | None = None
    allow_guest: bool | None = None
    remind_hours_before: int | None = Field(None, ge=0)


@router.get("/policy")
def get_policies(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff)
):
    out = []
    for scope in ("free", "private"):
        p = booking_service.get_policy(db, scope)
        out.append(
            {
                "scope": p.scope,
                "min_lead_hours": p.min_lead_hours,
                "cancel_deadline_hours": p.cancel_deadline_hours,
                "max_horizon_days": p.max_horizon_days,
                "allow_proxy": p.allow_proxy,
                "allow_guest": p.allow_guest,
                "remind_hours_before": p.remind_hours_before,
            }
        )
    return ok({"items": out})


@router.put("/policy/{scope}")
def update_policy(
    scope: str,
    payload: PolicyUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff),
):
    if scope not in ("free", "private"):
        raise NotFound("策略范围只能是 free 或 private")
    p = booking_service.set_policy(db, scope, **payload.model_dump(exclude_none=True))
    db.commit()
    return ok({"scope": p.scope})
