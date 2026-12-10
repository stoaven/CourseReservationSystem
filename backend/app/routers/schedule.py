"""课表：每日预约视图与月历摘要（对所有登录用户可见）。"""

import datetime as dt

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import ok
from app.models import Boat, BoatType, Booking, Member, SlotBoatState, TimeSlot
from app.security.auth import current_member
from app.services import boat_group
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service

router = APIRouter(prefix="/schedule", tags=["课表"])


@router.get("/daily")
def schedule_daily(
    date: dt.date = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """某日的全部预约（课表，对所有登录用户可见）。

    groups 为按（时段×艇）分组的成品展示视图：名字按查看者上下文渲染
    （自己=我、他人=昵称、艇长排首位、其余按位次降序），
    私教组组头带教练名，教练上船时进名单，跟船不进。
    """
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
            state = db.scalars(
                select(SlotBoatState).where(
                    SlotBoatState.time_slot_id == slot.id,
                    SlotBoatState.boat_id == b.boat_id,
                )
            ).first()
            cap = boat_group.captain_booking(db, slot.id, b.boat_id)
            g = by_boat.setdefault(
                b.boat_id,
                {
                    "slot_id": slot.id,
                    "slot_text": slot.start_time.strftime("%H:%M")
                    + "-"
                    + slot.end_time.strftime("%H:%M"),
                    "boat_id": b.boat_id,
                    "boat_code": boat.code if boat else None,
                    "boat_type_code": bt.code if bt else None,
                    "kind_text": "私教课" if b.coach_id else "自由训练",
                    "coach_id": b.coach_id,
                    "coach_name": (coach.nickname or coach.name) if coach else None,
                    "coach_is_me": bool(
                        state is not None and state.coach_id == member.id
                    ),
                    "coach_position": state.coach_position if state else "follow",
                    "names": [],
                    "members": [],
                    "member_ids": set(),
                },
            )
            # 名字按查看者上下文渲染
            who = b.actual_name
            nickname = who
            if b.actual_user_id is not None:
                mm = db.get(Member, b.actual_user_id)
                if mm is not None:
                    nickname = mm.nickname or mm.name
                    who = nickname
            is_cap = bool(cap is not None and cap.id == b.id)
            # 艇长不加任何标记，靠排在首位来表达（is_captain 仅供排序）
            if b.actual_user_id == member.id:
                text = "我"
            else:
                text = nickname
            g["names"].append(
                {"text": text, "seat_no": b.seat_no, "is_captain": is_cap}
            )
            if b.actual_user_id is not None:
                g["member_ids"].add(b.actual_user_id)
            view = dict(_booking_view(db, b, slot))
            view["seat_no"] = b.seat_no
            g["members"].append(view)
        # 私教组教练上船（位号为座位编号）时进名单；艇长排首位，其余按位次从大到小展示
        for g in by_boat.values():
            if (
                g["kind_text"] == "私教课"
                and g["coach_name"]
                and g["coach_position"] not in (None, "follow")
                and g["coach_id"] not in g["member_ids"]
            ):
                g["names"].append({"text": g["coach_name"], "seat_no": g["coach_position"]})
            g["names"].sort(
                key=lambda n: (
                    not n.get("is_captain"),   # 艇长在前
                    -(int(n["seat_no"]) if n["seat_no"] else 0),   # 其余位次降序
                )
            )
            groups.append(g)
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
        "create_time": (
            b.created_at.strftime("%Y-%m-%d %H:%M:%S") if b.created_at else None
        ),
    }


@router.get("/daily/summary")
def daily_summary(
    start: dt.date = Query(...),
    end: dt.date = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """课表月历：区间内每日预约人数与用艇数，按上午/下午拆分（12:00 前开始为上午）。

    另带 mine：当天我本人「待参加」的预约数——未取消、且课次尚未结束
    （当前时间超过时段结束时间的不算）。我在船上才算，我替别人约的不算。
    供月历在日期框右上角标出还有待参加训练的日子。
    """
    now = dt.datetime.now()
    slots = scheduling_service.list_slots_between(db, start, end)
    items: dict[str, dict] = {}
    for s in slots:
        ended = s.ends_at <= now   # 已结束的课次不算「待参加」
        rows = db.scalars(
            select(Booking)
            .where(
                Booking.time_slot_id == s.id,
                Booking.status != "cancelled",
            )
        ).all()
        key = s.date.isoformat()
        d = items.setdefault(
            key,
            {
                "date": key,
                "people": 0,
                "boats": set(),
                "am_people": 0,
                "am_boats": set(),
                "pm_people": 0,
                "pm_boats": set(),
                "mine": 0,
            },
        )
        half = "am" if s.start_time.hour < 12 else "pm"
        d[f"{half}_people"] += len(rows)
        for b in rows:
            if b.boat_id:
                d[f"{half}_boats"].add(b.boat_id)
        d["people"] += len(rows)
        for b in rows:
            if b.boat_id:
                d["boats"].add(b.boat_id)
            if not ended and b.actual_user_id == member.id:
                d["mine"] += 1
    return ok(
        {
            "items": [
                {
                    "date": k,
                    "people": v["people"],
                    "boats": len(v["boats"]),
                    "am_people": v["am_people"],
                    "am_boats": len(v["am_boats"]),
                    "pm_people": v["pm_people"],
                    "pm_boats": len(v["pm_boats"]),
                    "mine": v["mine"],
                }
                for k, v in sorted(items.items())
            ]
        }
    )

