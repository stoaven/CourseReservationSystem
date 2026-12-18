"""管理端：考勤报表（范围统计 + 按天 / 时间片分组的明细，签到 / 缺勤 / 取消）。"""

import datetime as dt
from collections import defaultdict

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, NotFound, ok
from app.models import Boat, BoatType, Booking, Member
from app.routers.admin.deps import current_staff_api, parse_date
from app.schemas.admin import ApiOk, AttendanceResponse, StatusResponse
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service

router = APIRouter(tags=["管理端-考勤"])

WEEKDAY_TEXTS = "一二三四五六日"
COUNT_KEYS = ("attended", "absent", "adjusted", "booked", "cancelled")


def _allowed_actions(status: str) -> list[str]:
    """已预约：签到 / 缺勤 / 取消；已到与缺勤可互相改判；其余不可操作。"""
    actions = []
    if status in (booking_service.STATUS_BOOKED, booking_service.STATUS_ABSENT):
        actions.append("checkin")
    if status in (booking_service.STATUS_BOOKED, booking_service.STATUS_ATTENDED):
        actions.append("absent")
    if status == booking_service.STATUS_BOOKED:
        actions.append("cancel")
    return actions


def _row_view(b: Booking, names: dict, boat_types: dict, boats: dict) -> dict:
    boat_code = boats.get(b.boat_id) if b.boat_id else None
    if boat_code and b.seat_no:
        boat_label = f"{boat_code} · #{b.seat_no}"
    else:
        boat_label = boat_code or ""
    return {
        "id": b.id,
        "member_name": b.actual_name,
        "course_type": "私教课" if b.coach_id else "自由训练",
        "coach_name": names.get(b.coach_id, ""),
        "boat_type": boat_types.get(b.boat_type_id, ""),
        "boat_label": boat_label,
        "status": b.status,
        "status_text": booking_service.status_text(b.status),
        "checker_name": names.get(b.checked_in_by, ""),
        "created_at": b.created_at.strftime("%Y-%m-%d %H:%M:%S") if b.created_at else None,
        "allowed_actions": _allowed_actions(b.status),
    }


@router.get("/attendance", response_model=ApiOk[AttendanceResponse])
def read_attendance(
    start: str | None = None,
    end: str | None = None,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """范围内全部预约，按天 → 时间片分组；已取消的不进列表、只计入顶部统计。"""
    today = dt.date.today()
    day_start = parse_date(start) or today
    day_end = parse_date(end) or day_start
    if day_end < day_start:
        day_start, day_end = day_end, day_start

    slots = scheduling_service.list_slots_between(db, day_start, day_end)
    bookings_by_slot: dict[int, list[Booking]] = defaultdict(list)
    active: list[Booking] = []
    counts = dict.fromkeys(COUNT_KEYS, 0)
    for slot in slots:
        for b in db.scalars(
            select(Booking).where(Booking.time_slot_id == slot.id).order_by(Booking.id)
        ).all():
            if b.status == booking_service.STATUS_CANCELLED:
                counts["cancelled"] += 1
            else:
                bookings_by_slot[slot.id].append(b)
                active.append(b)
    for b in active:
        counts[b.status] = counts.get(b.status, 0) + 1

    member_ids = {x for b in active for x in (b.coach_id, b.checked_in_by) if x}
    names = {
        m.id: m.name
        for m in db.scalars(select(Member).where(Member.id.in_(member_ids or [0]))).all()
    }
    boat_types = {
        bt.id: bt.name
        for bt in db.scalars(
            select(BoatType).where(BoatType.id.in_({b.boat_type_id for b in active} or [0]))
        ).all()
    }
    boat_ids = {b.boat_id for b in active if b.boat_id}
    boats = {
        boat.id: boat.code
        for boat in db.scalars(select(Boat).where(Boat.id.in_(boat_ids or [0]))).all()
    }

    days: list[dict] = []
    for slot in slots:
        rows = bookings_by_slot.get(slot.id)
        if not rows:
            continue
        group = {
            "slot_id": slot.id,
            "start_text": slot.start_time.strftime("%H:%M"),
            "end_text": slot.end_time.strftime("%H:%M"),
            "count": len(rows),
            "rows": [_row_view(b, names, boat_types, boats) for b in rows],
        }
        if days and days[-1]["date"] == slot.date.isoformat():
            days[-1]["count"] += len(rows)
            days[-1]["slots"].append(group)
        else:
            days.append(
                {
                    "date": slot.date.isoformat(),
                    "weekday_text": "周" + WEEKDAY_TEXTS[slot.date.weekday()],
                    "count": len(rows),
                    "slots": [group],
                }
            )
    return ok(
        {
            "start": day_start.isoformat(),
            "end": day_end.isoformat(),
            "counts": counts,
            "days": days,
        }
    )


# ---------- 操作 ----------


def _booking_for_action(db: Session, booking_id: int, action: str, *allowed: str) -> Booking:
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise NotFound("预约不存在")
    if booking.status not in allowed:
        raise AppError(f"该预约当前状态不可{action}")
    return booking


@router.post("/attendance/{booking_id}/checkin", response_model=ApiOk[StatusResponse])
def checkin(
    booking_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """后台代签到：不受 60 分钟闸门限制；已标缺勤的可以改判为已到。"""
    booking = _booking_for_action(
        db, booking_id, "签到", booking_service.STATUS_BOOKED, booking_service.STATUS_ABSENT
    )
    booking_service.record_attendance(
        db, booking, booking_service.STATUS_ATTENDED, by=staff
    )
    db.commit()
    return ok({"status": booking.status})


@router.post("/attendance/{booking_id}/absent", response_model=ApiOk[StatusResponse])
def mark_absent(
    booking_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """后台标记缺勤：已签到的可以改判为缺勤。"""
    booking = _booking_for_action(
        db, booking_id, "标记缺勤", booking_service.STATUS_BOOKED, booking_service.STATUS_ATTENDED
    )
    booking_service.record_attendance(db, booking, booking_service.STATUS_ABSENT, by=staff)
    db.commit()
    return ok({"status": booking.status})


@router.post("/attendance/{booking_id}/cancel", response_model=ApiOk[StatusResponse])
def cancel(
    booking_id: int,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """后台取消预约：不受会员截止时长限制，释放艇位并通知会员。"""
    booking = _booking_for_action(
        db, booking_id, "取消", booking_service.STATUS_BOOKED
    )
    booking_service.cancel_booking(db, booking, by_staff=staff, reason="后台取消")
    db.commit()
    return ok({"status": booking.status})
