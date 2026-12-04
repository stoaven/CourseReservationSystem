"""会员侧约课接口。"""

import datetime as dt

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import NotFound, ok
from app.models import BoatType, Booking, Member, TimeSlot
from app.security.auth import current_member
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service

router = APIRouter(prefix="/booking", tags=["约课"])


class BookingModify(BaseModel):
    time_slot_id: int
    boat_type_id: int
    coach_id: int | None = None


class BookingCreate(BaseModel):
    time_slot_id: int
    boat_type_id: int
    coach_id: int | None = None
    # 代约：指定会员则挂该会员；给名字则为访客
    actual_user_id: int | None = None
    actual_name: str | None = Field(None, max_length=64)
    guest_confirmed: bool = False
    # 约完即不可取消时的二次确认标记
    confirm_locked: bool = False


class CancelRequest(BaseModel):
    reason: str | None = Field(None, max_length=64)


@router.get("/slots")
def list_slots(
    date: dt.date = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """某日期的可约时段。conflict=当前用户在该时段已有自己的预约（不可再选）。"""
    slots = scheduling_service.list_slots(db, date)
    ACTIVE = ("booked", "attended", "absent", "adjusted")
    mine = set(
        db.scalars(
            select(Booking.time_slot_id).where(
                Booking.actual_user_id == member.id,
                Booking.status.in_(ACTIVE),
            )
        ).all()
    )
    items = []
    for s in slots:
        items.append(
            {
                "id": s.id,
                "date": s.date.isoformat(),
                "start_text": s.start_time.strftime("%H:%M"),
                "end_text": s.end_time.strftime("%H:%M"),
                "remaining_text": _remaining_text(db, s),
                "cancel_before_free": _cancel_before_text(db, s, "free"),
                "cancel_before_private": _cancel_before_text(db, s, "private"),
                "conflict": s.id in mine,
            }
        )
    return ok({"items": items})


@router.get("/slots/dates")
def slot_dates(
    start: dt.date = Query(...),
    end: dt.date = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """逐日可用性：日期范围内每天是否有可约时间片（用于日期选择置灰）。"""
    days = []
    now = dt.datetime.now()
    d = start
    while d <= end:
        slots = scheduling_service.list_slots(db, d)
        # 当天尚有未结束的时间片才算可约（已过去的时间片不算）
        open_ = any(
            dt.datetime.combine(d, s.end_time) > now for s in slots
        )
        days.append({"date": d.isoformat(), "open": open_})
        d += dt.timedelta(days=1)
    return ok({"items": days})


@router.get("/slot-mates")
def slot_mates(
    time_slot_id: int = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """同时段的全部预约（昵称/艇支类别/课程类型），含自己并带 is_me 标记。"""
    rows = db.scalars(
        select(Booking)
        .where(
            Booking.time_slot_id == time_slot_id,
            Booking.status.in_(["booked", "attended", "absent", "adjusted"]),
        )
        .order_by(Booking.id)
    ).all()
    items = []
    for b in rows:
        bt = db.get(BoatType, b.boat_type_id)
        if b.actual_user_id is not None:
            actual = db.get(Member, b.actual_user_id)
            who = (actual.nickname or actual.name) if actual else b.actual_name
        else:
            who = b.actual_name   # 访客显示登记名
        is_me = b.actual_user_id == member.id or (
            b.booked_by_user_id == member.id and b.actual_user_id is None
        )
        items.append(
            {
                "nickname": who,
                "boat_type_code": bt.code if bt else None,
                "kind_text": "私教课" if b.coach_id else "自由训练",
                "is_me": is_me,
            }
        )
    return ok({"items": items})


def _cancel_before_text(db: Session, slot: TimeSlot, scope: str) -> str:
    """该时间片的取消截止提示文本（按训练形式的策略计算）。"""
    policy = booking_service.get_policy(db, scope)
    if policy.cancel_deadline_hours <= 0:
        return "开始前均可取消"
    deadline = slot.starts_at - dt.timedelta(hours=policy.cancel_deadline_hours)
    text = deadline.strftime("%m月%d日 %H:%M")
    if deadline <= dt.datetime.now():
        return f"预约后不可取消（已过 {text}）"
    return f"{text} 前可取消"


def _remaining_text(db: Session, slot: TimeSlot) -> str:
    availability = booking_service.slot_availability(db, slot)
    remaining = sum(i["remaining"] for i in availability["items"])
    return f"剩 {remaining} 条艇"


@router.get("/boat-types")
def boat_types(
    slot_id: int = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """某时间片各艇型的剩余可约条数。"""
    slot = scheduling_service.get_slot(db, slot_id)
    return ok(booking_service.slot_availability(db, slot))


@router.get("/coaches")
def coaches(
    slot_id: int = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """某时间片可约的教练。"""
    slot = scheduling_service.get_slot(db, slot_id)
    return ok({"items": booking_service.coaches_for_slot(db, slot)})


@router.post("")
def create_booking(
    payload: BookingCreate,
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """提交预约。"""
    result = booking_service.submit_booking(
        db,
        actor=member,
        time_slot_id=payload.time_slot_id,
        boat_type_id=payload.boat_type_id,
        coach_id=payload.coach_id,
        actual_user_id=payload.actual_user_id,
        actual_name=payload.actual_name,
        guest_confirmed=payload.guest_confirmed,
        confirm_locked=payload.confirm_locked,
    )
    db.commit()
    return ok(result)


@router.get("/mine")
def my_bookings(
    limit: int = Query(200, ge=1, le=500),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """我的约课，按今天 / 即将到来 / 历史分组。"""
    return ok({"groups": booking_service.my_bookings(db, member)})


@router.post("/{booking_id}/modify")
def modify_my_booking(
    booking_id: int,
    payload: BookingModify,
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """会员修改自己的预约（时段/艇型/教练）。"""
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise NotFound("预约不存在")
    result = booking_service.modify_booking(
        db,
        booking,
        actor=member,
        time_slot_id=payload.time_slot_id,
        boat_type_id=payload.boat_type_id,
        coach_id=payload.coach_id,
    )
    db.commit()
    return ok(result)


@router.post("/{booking_id}/cancel")
def cancel_booking(
    booking_id: int,
    payload: CancelRequest,
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """会员取消自己的预约。"""
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise NotFound("预约不存在")
    booking_service.cancel_booking(db, booking, by_member=member, reason=payload.reason)
    db.commit()
    return ok({"cancelled": True})
