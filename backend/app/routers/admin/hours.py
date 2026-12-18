"""管理端：可预约时间范围（三层窗口、例外、时间片）。"""

import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, NotFound, ok
from app.models import (
    Booking,
    ClubHours,
    ClubHoursException,
    CoachSlotState,
    Member,
    SlotBoatUsage,
    TimeSlot,
)
from app.routers.admin.deps import current_staff_api, parse_int_range
from app.schemas.admin import (
    ApiOk,
    ClubHoursCreate,
    CreatedResponse,
    ExceptionCreate,
    HoursResponse,
    IdResponse,
)
from app.services import scheduling as scheduling_service

router = APIRouter(tags=["管理端-时间范围"])

WEEKDAY_TEXTS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
MODE_TEXT = {"closed": "关闭当日", "extra": "加开时段"}
UPCOMING_DAYS = 7


def _window_view(w: ClubHours) -> dict:
    return {
        "id": w.id,
        "start_time": w.start_time.strftime("%H:%M"),
        "end_time": w.end_time.strftime("%H:%M"),
        "enabled": w.enabled,
    }


def _slot_view(s: TimeSlot, booked: dict[int, int]) -> dict:
    active = booked.get(s.id, 0)
    return {
        "id": s.id,
        "start_text": s.start_time.strftime("%H:%M"),
        "end_text": s.end_time.strftime("%H:%M"),
        "deletable": active == 0,
        "active_bookings": active,
    }


@router.get("/hours", response_model=ApiOk[HoursResponse])
def read_hours(db: Session = Depends(get_db), staff: Member = Depends(current_staff_api)):
    """三层窗口 + 未来七天的时间片（按天分组、标出可否删除）。"""
    windows = db.scalars(select(ClubHours)).all()
    weekly = [
        {
            "weekday": weekday,
            "weekday_text": WEEKDAY_TEXTS[weekday],
            "windows": [
                _window_view(w)
                for w in sorted(windows, key=lambda w: w.start_time)
                if w.weekday == weekday and w.valid_from is None and w.valid_to is None
            ],
        }
        for weekday in range(7)
    ]
    for group in weekly:
        group["enabled"] = any(w["enabled"] for w in group["windows"])
    dated = [
        {
            **_window_view(w),
            "weekday": w.weekday,
            "weekday_text": WEEKDAY_TEXTS[w.weekday],
            "valid_from": w.valid_from.isoformat() if w.valid_from else None,
            "valid_to": w.valid_to.isoformat() if w.valid_to else None,
        }
        for w in sorted(
            windows,
            key=lambda w: (
                w.valid_from or dt.date.min,
                w.weekday,
                w.start_time,
            ),
        )
        if w.valid_from is not None or w.valid_to is not None
    ]
    exceptions = [
        {
            "id": r.id,
            "date": r.date.isoformat(),
            "mode": r.mode,
            "mode_text": MODE_TEXT.get(r.mode, r.mode),
            "start_time": r.start_time.strftime("%H:%M") if r.start_time else None,
            "end_time": r.end_time.strftime("%H:%M") if r.end_time else None,
        }
        for r in db.scalars(
            select(ClubHoursException).order_by(ClubHoursException.date, ClubHoursException.id)
        ).all()
    ]

    today = dt.date.today()
    upcoming = scheduling_service.list_slots_between(
        db, today, today + dt.timedelta(days=UPCOMING_DAYS - 1)
    )
    booked = {
        slot_id: count
        for slot_id, count in db.execute(
            select(Booking.time_slot_id, func.count(Booking.id))
            .where(
                Booking.time_slot_id.in_([s.id for s in upcoming] or [0]),
                Booking.status == "booked",
            )
            .group_by(Booking.time_slot_id)
        ).all()
    }
    slot_days = []
    for s in upcoming:
        view = _slot_view(s, booked)
        if slot_days and slot_days[-1]["date"] == s.date.isoformat():
            slot_days[-1]["slots"].append(view)
        else:
            slot_days.append({"date": s.date.isoformat(), "slots": [view]})
    return ok(
        {
            "weekly": weekly,
            "dated": dated,
            "exceptions": exceptions,
            "slot_days": slot_days,
        }
    )


@router.post("/club-hours", response_model=ApiOk[IdResponse])
def create_club_hours(
    payload: ClubHoursCreate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """新增时间窗口。时长必须为 2 小时整数倍；临时窗口的生效起止要一起给。"""
    if bool(payload.valid_from) != bool(payload.valid_to):
        raise AppError("临时窗口须同时填写生效起止日期")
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


@router.delete("/club-hours/{window_id}", response_model=ApiOk[None])
def delete_club_hours(
    window_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """删除窗口。已生成的时间片不在这里清理（在「未来七天」里逐个删）。"""
    scheduling_service.delete_club_hours(db, window_id)
    db.commit()
    return ok(None)


@router.post("/club-hours/exceptions", response_model=ApiOk[IdResponse])
def create_exception(
    payload: ExceptionCreate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    row = scheduling_service.set_exception(
        db, payload.date, payload.mode, payload.start_time, payload.end_time
    )
    db.commit()
    return ok({"id": row.id})


@router.delete("/club-hours/exceptions/{exception_id}", response_model=ApiOk[None])
def delete_exception(
    exception_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    scheduling_service.delete_exception(db, exception_id)
    db.commit()
    return ok(None)


@router.post("/slots/generate", response_model=ApiOk[CreatedResponse])
def generate_slots(
    days: str | None = None,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """按当前配置生成未来 N 天的时间片（只增不删）。"""
    count_days = (
        parse_int_range(days, 1, 60, name="天数")
        if days
        else scheduling_service.DEFAULT_HORIZON_DAYS
    )
    count = scheduling_service.generate_upcoming_slots(db, count_days)
    db.commit()
    return ok({"created": count})


@router.delete("/slots/{slot_id}", response_model=ApiOk[None])
def delete_slot(
    slot_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """删除单个时间片（连同艇额度与教练档期）。还有「已预约」的不能删。"""
    slot = db.get(TimeSlot, slot_id)
    if slot is None:
        raise NotFound("时间片不存在")
    active = db.scalar(
        select(func.count(Booking.id)).where(
            Booking.time_slot_id == slot_id, Booking.status == "booked"
        )
    )
    if active:
        raise AppError(f"该时段有 {active} 条预约，请先在考勤或约课列表中取消", 40900, 409)
    db.execute(delete(SlotBoatUsage).where(SlotBoatUsage.time_slot_id == slot_id))
    db.execute(delete(CoachSlotState).where(CoachSlotState.time_slot_id == slot_id))
    db.delete(slot)
    db.commit()
    return ok(None)
