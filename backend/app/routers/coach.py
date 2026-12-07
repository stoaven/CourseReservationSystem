"""教练端接口：每日预约、点名核销、现场调整、取消、我的私教时段。"""

import datetime as dt

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import Conflict, NotFound, ok
from app.models import Boat, BoatType, BoatUnavailability, Booking, Member, TimeSlot
from app.security.auth import current_coach, current_member
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service

router = APIRouter(prefix="/coach", tags=["教练端"])


class CheckinRequest(BaseModel):
    status: str = Field(..., description="attended / absent")


class AdjustRequest(BaseModel):
    boat_id: int


class CancelRequest(BaseModel):
    booking_ids: list[int] = Field(default_factory=list)
    slot_id: int | None = None
    reason: str | None = Field(None, max_length=64)
    publish_announcement: bool = False
    announcement_title: str | None = None
    announcement_body: str | None = None


class AvailabilityRequest(BaseModel):
    date: dt.date
    slots: list[dict] = Field(default_factory=list)


@router.get("/daily")
def daily_list(
    date: dt.date = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """某日的全部预约（课表，对所有登录用户可见）。"""
    slots = scheduling_service.list_slots(db, date)
    items = []
    groups = []
    for slot in slots:
        rows = db.scalars(
            select(Booking)
            .where(
                Booking.time_slot_id == slot.id,
                Booking.status != "cancelled",   # 已取消的预约不在点名列表展示
            )
            .order_by(Booking.boat_id, Booking.seat_no, Booking.id)
        ).all()
        for b in rows:
            items.append(_booking_view(db, b, slot))
        # （时段×艇）分组成课视图：一条艇下的成员聚为一组
        by_boat: dict[int, dict] = {}
        for b in rows:
            if b.boat_id is None:
                continue
            boat = db.get(Boat, b.boat_id)
            bt = db.get(BoatType, b.boat_type_id)
            coach = db.get(Member, b.coach_id) if b.coach_id else None
            g = by_boat.setdefault(
                b.boat_id,
                {
                    "slot_id": slot.id,
                    "start_text": slot.start_time.strftime("%H:%M"),
                    "end_text": slot.end_time.strftime("%H:%M"),
                    "boat_id": b.boat_id,
                    "boat_code": boat.code if boat else None,
                    "boat_type_code": bt.code if bt else None,
                    "kind_text": "私教课" if b.coach_id else "自由训练",
                    "coach_name": (coach.nickname or coach.name) if coach else None,
                    "members": [],
                },
            )
            view = dict(_booking_view(db, b, slot))
            view["seat_no"] = b.seat_no
            g["members"].append(view)
        groups.extend(by_boat.values())
    return ok(
        {
            "items": items,
            "groups": groups,
            # 当日全部课次（含无预约的），供前端按时段分块展示
            "slots": [
                {
                    "id": s.id,
                    "start_text": s.start_time.strftime("%H:%M"),
                    "end_text": s.end_time.strftime("%H:%M"),
                }
                for s in slots
            ],
        }
    )


@router.get("/mine")
def my_private_bookings(
    db: Session = Depends(get_db),
    coach: Member = Depends(current_coach),
):
    """我的私教预约：今天起 14 天内、我带教的私教课，按时间排序。"""
    today = dt.date.today()
    slots = {
        s.id: s
        for s in scheduling_service.list_slots_between(
            db, today, today + dt.timedelta(days=14)
        )
    }
    rows = db.scalars(
        select(Booking).where(
            Booking.coach_id == coach.id,
            Booking.time_slot_id.in_(list(slots) or [0]),
            Booking.status.in_(["booked", "attended", "absent", "adjusted"]),
        )
    ).all()
    rows = sorted(
        rows, key=lambda b: (slots[b.time_slot_id].date, slots[b.time_slot_id].start_time)
    )
    items = []
    for b in rows:
        s = slots[b.time_slot_id]
        bt = db.get(BoatType, b.boat_type_id)
        boat = db.get(Boat, b.boat_id) if b.boat_id else None
        items.append(
            {
                "id": b.id,
                "time_slot_id": b.time_slot_id,
                "date": s.date.isoformat(),
                "start_text": s.start_time.strftime("%H:%M"),
                "end_text": s.end_time.strftime("%H:%M"),
                "boat_type_name": bt.name if bt else "",
                "boat_code": boat.code if boat else None,
                "student_name": b.actual_name,
                "status": b.status,
                "status_text": booking_service._status_text(b.status),
            }
        )
    return ok({"items": items})


def _booking_view(db: Session, b: Booking, slot: TimeSlot) -> dict:
    bt = db.get(BoatType, b.boat_type_id)
    boat = db.get(Boat, b.boat_id) if b.boat_id else None
    booked_by = db.get(Member, b.booked_by_user_id)
    coach_member = db.get(Member, b.coach_id) if b.coach_id else None
    return {
        "id": b.id,
        "time_slot_id": b.time_slot_id,
        "start_text": slot.start_time.strftime("%H:%M"),
        "end_text": slot.end_time.strftime("%H:%M"),
        "kind": "private" if b.coach_id else "free",
        "kind_text": "私教课" if b.coach_id else "自由训练",
        "seat_no": b.seat_no,
        "boat_type_name": bt.name if bt else None,
        "boat_type_code": bt.code if bt else None,
        "boat_code": boat.code if boat else None,
        "actual_name": b.actual_name,
        "actual_is_guest": not b.actual_is_member,
        "booked_by_name": booked_by.name if booked_by else None,
        "coach_name": coach_member.name if coach_member else None,
        "is_proxy": b.is_proxy,
        "status": b.status,
        "status_text": booking_service._status_text(b.status),
    }


@router.get("/daily/summary")
def daily_summary(
    start: dt.date = Query(...),
    end: dt.date = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """课表月历：区间内每日预约人数与用艇数（对所有登录用户可见）。"""
    slots = scheduling_service.list_slots_between(db, start, end)
    items: dict[str, dict] = {}
    for s in slots:
        rows = db.scalars(
            select(Booking)
            .where(
                Booking.time_slot_id == s.id,
                Booking.status != "cancelled",
            )
        ).all()
        key = s.date.isoformat()
        d = items.setdefault(key, {"date": key, "people": 0, "boats": set()})
        d["people"] += len(rows)
        for b in rows:
            if b.boat_id:
                d["boats"].add(b.boat_id)
    return ok(
        {
            "items": [
                {"date": k, "people": v["people"], "boats": len(v["boats"])}
                for k, v in sorted(items.items())
            ]
        }
    )


@router.get("/slots/{slot_id}/rollcall")
def rollcall(
    slot_id: int,
    db: Session = Depends(get_db),
    coach: Member = Depends(current_coach),
):
    """点名页：按艇分组。任意在场教练可操作。"""
    slot = scheduling_service.get_slot(db, slot_id)
    if not scheduling_service.coaches_present_for_slot(db, slot_id):
        raise Conflict("当日没有在场的教练，无法点名")

    rows = db.scalars(
        select(Booking)
        .where(
            Booking.time_slot_id == slot_id,
            Booking.status.in_(["booked", "attended", "absent", "adjusted"]),
        )
        .order_by(Booking.boat_id, Booking.id)
    ).all()

    by_boat: dict[int, dict] = {}
    for b in rows:
        boat = db.get(Boat, b.boat_id)
        bt = db.get(BoatType, b.boat_type_id)
        entry = by_boat.setdefault(
            b.boat_id,
            {
                "boat_id": b.boat_id,
                "boat_code": boat.code if boat else None,
                "boat_type_name": bt.name if bt else None,
                "bookings": [],
            },
        )
        booked_by = db.get(Member, b.booked_by_user_id)
        entry["bookings"].append(
            {
                "id": b.id,
                "actual_name": b.actual_name,
                "actual_is_guest": not b.actual_is_member,
                "booked_by_name": booked_by.name if booked_by else None,
                "is_proxy": b.is_proxy,
                "seat_no": b.seat_no,
                "status": b.status,
                "status_text": booking_service._status_text(b.status),
            }
        )
    for entry in by_boat.values():
        entry["count"] = len(entry["bookings"])

    free_boats = _free_boats(db, slot)
    return ok(
        {
            "slot_id": slot.id,
            "slot_text": scheduling_service.slot_text(slot),
            "boats": list(by_boat.values()),
            "free_boats": free_boats,
        }
    )


def _free_boats(db: Session, slot: TimeSlot) -> list[dict]:
    """改派候选艇：in_service、当日可用、至少一个空座；附余座数与占用者。"""
    from app.models import BoatUnavailability
    from app.services import boat_group

    unavailable = {
        r.boat_id
        for r in db.scalars(
            select(BoatUnavailability).where(BoatUnavailability.date == slot.date)
        ).all()
    }
    rows = db.scalars(
        select(Boat).where(Boat.status == "in_service").order_by(Boat.code)
    ).all()
    out = []
    for boat in rows:
        if boat.id in unavailable:
            continue
        bt = db.get(BoatType, boat.boat_type_id)
        seat_count = bt.seat_count if bt else 1
        free = boat_group.free_seats(db, slot.id, boat.id, seat_count)
        if not free:
            continue
        nature = boat_group.group_nature(db, slot.id, boat.id)
        out.append(
            {
                "id": boat.id,
                "boat_code": boat.code,
                "boat_type_name": bt.name if bt else None,
                "free_seats": len(free),
                "nature": nature,
            }
        )
    return out


@router.post("/bookings/{booking_id}/checkin")
def checkin(
    booking_id: int,
    payload: CheckinRequest,
    db: Session = Depends(get_db),
    coach: Member = Depends(current_coach),
):
    """点名：标记到 / 缺勤。课次开始前 60 分钟才开放签到。"""
    if payload.status not in ("attended", "absent"):
        raise Conflict("核销状态只能是 attended 或 absent")
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise NotFound("预约不存在")
    slot = db.get(TimeSlot, booking.time_slot_id)
    opens_at = slot.starts_at - dt.timedelta(minutes=60)
    now = dt.datetime.now()
    if now < opens_at:
        wait = int((opens_at - now).total_seconds() // 60)
        if wait >= 60:
            hint = f"{wait // 60} 小时 {wait % 60} 分钟"
        else:
            hint = f"{wait} 分钟"
        raise Conflict(
            f"签到在课次开始前 60 分钟开放（{slot.start_time.strftime('%H:%M')} 的课次），"
            f"请在 {hint} 后再操作"
        )
    booking.status = payload.status
    booking.checked_in_by = coach.id
    booking.checked_in_at = now
    db.commit()
    return ok({"status": booking.status})


@router.post("/bookings/{booking_id}/adjust")
def adjust(
    booking_id: int,
    payload: AdjustRequest,
    db: Session = Depends(get_db),
    coach: Member = Depends(current_coach),
):
    """现场调整：把成员挪到目标艇的一个空座（自动取最小空座号）。

    跨艇型时同步迁移座位额度：目标艇型 +1（防超卖），原艇型 -1。
    源艇归零时惰性清空组状态；目标艇按成员属性确立/校验组状态。
    """
    from app.models import SlotBoatUsage
    from app.services import boat_group

    booking = db.get(Booking, booking_id)
    if booking is None:
        raise NotFound("预约不存在")
    old_boat_id = booking.boat_id   # 挪座前记录，供源艇组状态清理
    boat = db.get(Boat, payload.boat_id)
    if boat is None or boat.status != "in_service":
        raise NotFound("艇不存在或已停用")
    if boat.id == booking.boat_id:
        raise Conflict("该成员已在这条艇上")
    slot = db.get(TimeSlot, booking.time_slot_id)
    bt = db.get(BoatType, boat.boat_type_id)
    seat_count = bt.seat_count if bt else 1

    unavailable = db.scalars(
        select(BoatUnavailability).where(
            BoatUnavailability.boat_id == boat.id,
            BoatUnavailability.date == slot.date,
        )
    ).first()
    if unavailable is not None:
        raise Conflict("目标艇当日不可用")

    free = boat_group.free_seats(db, slot.id, boat.id, seat_count)
    if not free:
        raise Conflict("目标艇已无空座")
    target_seat = free[0]

    old_type_id = booking.boat_type_id
    new_type_id = boat.boat_type_id
    if new_type_id != old_type_id:
        new_usage = db.scalar(
            select(SlotBoatUsage).where(
                SlotBoatUsage.time_slot_id == booking.time_slot_id,
                SlotBoatUsage.boat_type_id == new_type_id,
            )
        )
        if new_usage is None or new_usage.used >= new_usage.capacity:
            raise Conflict("该艇型的时段额度已满")

    # 目标艇组状态：确立或校验兼容（私教成员随教练属性）
    nature = "private" if booking.coach_id else "free"
    boat_group.establish_state(
        db,
        slot_id=slot.id,
        boat_id=boat.id,
        nature=nature,
        coach_id=booking.coach_id if nature == "private" else None,
        coach_position="follow" if nature == "private" else None,
    )

    booking.boat_id = boat.id
    booking.boat_type_id = new_type_id
    booking.seat_no = target_seat
    booking.status = "adjusted"
    booking.checked_in_by = coach.id
    booking.checked_in_at = dt.datetime.now()

    if new_type_id != old_type_id:
        new_usage = db.scalar(
            select(SlotBoatUsage).where(
                SlotBoatUsage.time_slot_id == booking.time_slot_id,
                SlotBoatUsage.boat_type_id == new_type_id,
            )
        )
        new_usage.used += 1
        old_usage = db.scalar(
            select(SlotBoatUsage).where(
                SlotBoatUsage.time_slot_id == booking.time_slot_id,
                SlotBoatUsage.boat_type_id == old_type_id,
            )
        )
        if old_usage is not None and old_usage.used > 0:
            old_usage.used -= 1
    # 源艇归零则清空组状态（boat 已改写，用挪座前记录的原艇）
    boat_group.cleanup_if_empty(db, slot.id, old_boat_id)
    db.commit()
    return ok({"adjusted": True, "seat_no": booking.seat_no})


@router.post("/bookings/cancel")
def cancel(
    payload: CancelRequest,
    db: Session = Depends(get_db),
    coach: Member = Depends(current_coach),
):
    """教练或运营取消预约（单个或批量）。不受会员侧取消截止限制。"""
    booking_ids = list(payload.booking_ids)
    if payload.slot_id is not None:
        rows = db.scalars(
            select(Booking).where(
                Booking.time_slot_id == payload.slot_id,
                Booking.status == "booked",
            )
        ).all()
        booking_ids.extend(r.id for r in rows)

    if not booking_ids:
        raise Conflict("没有要取消的预约")

    result = booking_service.cancel_bookings(
        db, booking_ids, by_staff=coach, reason=payload.reason
    )

    if payload.publish_announcement:
        from app.services import messages as message_service

        message_service.publish_announcement(
            db,
            title=payload.announcement_title or "课程取消通知",
            body=payload.announcement_body or "因故取消相关训练，请留意消息中心。",
            publisher_id=coach.id,
        )
    db.commit()
    return ok(result)


@router.get("/availability")
def availability(
    date: dt.date = Query(...),
    db: Session = Depends(get_db),
    coach: Member = Depends(current_coach),
):
    """我在某日的私教时段。"""
    slots = scheduling_service.list_slots(db, date)
    items = []
    for s in slots:
        booked = db.scalar(
            select(func.count(Booking.id)).where(
                Booking.coach_id == coach.id, Booking.time_slot_id == s.id
            )
        )
        items.append(
            {
                "id": s.id,
                "start_text": s.start_time.strftime("%H:%M"),
                "end_text": s.end_time.strftime("%H:%M"),
                "open": scheduling_service.coach_state(db, coach.id, s.id)
                == scheduling_service.STATE_AVAILABLE,
                "booked_count": booked or 0,
            }
        )
    return ok({"items": items})


@router.post("/availability")
def set_availability(
    payload: AvailabilityRequest,
    db: Session = Depends(get_db),
    coach: Member = Depends(current_coach),
):
    """开关我的私教时段。关闭已有人预约的时段会级联取消并邀请改约。"""
    cascaded = 0
    for entry in payload.slots:
        slot_id = entry.get("time_slot_id")
        if slot_id is None:
            continue
        if entry.get("open"):
            scheduling_service.set_coach_state(
                db, coach.id, slot_id, scheduling_service.STATE_AVAILABLE, source="coach"
            )
        else:
            result = scheduling_service.close_coach_slot(db, coach.id, slot_id, source="coach")
            cascaded += result["cancelled_count"]
    db.commit()
    return ok({"cascaded_count": cascaded})
