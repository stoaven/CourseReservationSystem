"""管理端：可预约时间范围（三层窗口、例外、时间片）。"""


from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import ok
from app.models import Member
from app.routers.admin.deps import parse_date, parse_int_range
from app.schemas.admin import ClubHoursCreate, ExceptionCreate
from app.security.auth import current_staff_api
from app.services import scheduling as scheduling_service

router = APIRouter(tags=["管理端-时间范围"])


@router.get("/club-hours")
def list_club_hours(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff_api)
):
    rows = db.scalars(select(scheduling_service.ClubHours)).all()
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
    staff: Member = Depends(current_staff_api),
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
    staff: Member = Depends(current_staff_api),
):
    scheduling_service.delete_club_hours(db, window_id)
    db.commit()
    return ok({"deleted": True})


@router.get("/club-hours/exceptions")
def list_exceptions(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff_api)
):
    rows = db.scalars(
        select(scheduling_service.ClubHoursException)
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
    staff: Member = Depends(current_staff_api),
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
    staff: Member = Depends(current_staff_api),
):
    scheduling_service.delete_exception(db, exception_id)
    db.commit()
    return ok({"deleted": True})


@router.post("/slots/generate")
def generate_slots(
    days: str | None = None,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """立即生成未来 N 天的时间片。"""
    count_days = parse_int_range(
        days, 1, 60, name="天数"
    ) or scheduling_service.DEFAULT_HORIZON_DAYS
    count = scheduling_service.generate_upcoming_slots(db, count_days)
    db.commit()
    return ok({"created": count})


@router.get("/slots")
def list_slots(
    date: str,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    day = parse_date(date)
    slots = scheduling_service.list_slots(db, day)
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
