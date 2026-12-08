"""会员侧约课接口。"""

import datetime as dt
import json
import logging

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import NotFound, ok
from app.models import Boat, BoatType, Booking, Member, SlotBoatState, TimeSlot
from app.security.auth import current_member
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service

logger = logging.getLogger("rowing.modify")

router = APIRouter(prefix="/booking", tags=["约课"])


class MemberSeatIn(BaseModel):
    """拖拽排座：迁移成员的显式座位指定。"""
    booking_id: int
    seat_no: int


class BookingModify(BaseModel):
    # 全部可选：按会员角色（艇长/非艇长）与提供字段决定修改范围
    time_slot_id: int | None = None
    boat_type_id: int | None = None
    boat_id: int | None = None
    seat_no: int | None = None
    kind: str | None = None  # free / private（仅艇长可改，整组转化）
    coach_id: int | None = None
    coach_position: str | None = None  # 座位编号或 "follow"
    member_booking_ids: list[int] | None = None  # 艇长勾选成员一起迁移
    member_seats: list[MemberSeatIn] | None = None  # 拖拽排座：成员座位指定
    coach_travels: bool = True  # 教练是否随组迁移（false=教练留守原艇）


class BookingCreate(BaseModel):
    time_slot_id: int
    boat_type_id: int
    coach_id: int | None = None
    # 座位级预约：指定艇号与座位号（新流程）；不传则兼容旧客户端自动分配
    boat_id: int | None = None
    seat_no: int | None = None
    coach_position: str | None = None  # 私教教练位号：座位编号或 "follow"
    # 代约：指定会员则挂该会员；给名字则为访客
    actual_user_id: int | None = None
    actual_name: str | None = Field(None, max_length=64)
    guest_confirmed: bool = False
    # 约完即不可取消时的二次确认标记
    confirm_locked: bool = False


class CancelRequest(BaseModel):
    reason: str | None = Field(None, max_length=64)
    # 艇长勾选取消：被取消成员的预约 id 列表（可含自己）；空 = 仅取消自己
    member_booking_ids: list[int] | None = None


@router.get("/slots")
def list_slots(
    date: dt.date = Query(...),
    member_booking_ids: str | None = Query(
        None, description="编辑模式：随迁预约 id（逗号分隔）；冲突按这些成员计算"
    ),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """某日期的可约时段。

    conflict=相关人员在该时段已有自己的预约（不可再选）。编辑模式带
    member_booking_ids（整组迁移的成员预约）时，相关人员=登录者+这些成员，
    且被迁移的预约本身不计冲突（它们正要离开原时段）。
    """
    slots = scheduling_service.list_slots(db, date)
    ACTIVE = ("booked", "attended", "absent", "adjusted")
    user_ids = {member.id}
    exclude_ids: set[int] = set()
    if member_booking_ids:
        ids = {int(x) for x in member_booking_ids.split(",") if x.strip().isdigit()}
        rows = (
            db.scalars(select(Booking).where(Booking.id.in_(ids))).all()
            if ids
            else []
        )
        # 越权防护：这些预约必须同（时段×艇）成组，且含登录者本人的一条
        groups = {(b.time_slot_id, b.boat_id) for b in rows}
        if len(groups) > 1 or not any(
            b.actual_user_id == member.id for b in rows
        ):
            rows = []
        exclude_ids = {b.id for b in rows}
        for b in rows:
            if b.actual_user_id:
                user_ids.add(b.actual_user_id)
    conds = [Booking.actual_user_id.in_(user_ids), Booking.status.in_(ACTIVE)]
    if exclude_ids:
        conds.append(Booking.id.not_in(exclude_ids))
    mine = set(db.scalars(select(Booking.time_slot_id).where(*conds)).all())
    # 该用户担任教练的（时段×艇）：一时段一身份，预约只能落在这条艇上
    bindings = {}
    for st in db.scalars(select(SlotBoatState)).all():
        if st.coach_id == member.id:
            boat = db.get(Boat, st.boat_id)
            bt = db.get(BoatType, boat.boat_type_id) if boat else None
            bindings[st.time_slot_id] = {
                "boat_id": st.boat_id,
                "boat_code": boat.code if boat else None,
                "boat_type_id": bt.id if bt else None,
                "boat_type_code": bt.code if bt else None,
            }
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
                "coach_binding": bindings.get(s.id),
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
        .order_by(Booking.boat_id, Booking.seat_no, Booking.id)
    ).all()
    items = []
    groups: dict[int, dict] = {}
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
        # 按艇分组的展示视图：组头「艇型 · 形式」，成员名单（教练附后）
        key = b.boat_id or 0
        g = groups.setdefault(
            key,
            {
                "boat_id": key,
                "boat_type_code": bt.code if bt else None,
                "kind_text": "私教课" if b.coach_id else "自由训练",
                "coach_id": None,
                "coach_name": None,
                "coach_position": None,
                "names": [],
            },
        )
        from app.services import boat_group

        cap = boat_group.captain_booking(db, time_slot_id, b.boat_id) if b.boat_id else None
        real_name = None
        if b.actual_user_id is not None:
            _m = db.get(Member, b.actual_user_id)
            real_name = _m.name if _m else None
        g["names"].append(
            {
                "nickname": who,
                "name": real_name or b.actual_name,
                "is_me": is_me,
                "is_captain": bool(cap is not None and cap.id == b.id),
                "seat_no": b.seat_no,
            }
        )
        if b.coach_id and not g["coach_id"]:
            g["coach_id"] = b.coach_id
        if b.coach_id and not g["coach_name"]:
            c = db.get(Member, b.coach_id)
            g["coach_name"] = (c.nickname or c.name) if c else None
    for g in groups.values():
        # 教练位号：有状态取状态；存量派生私教组默认跟船
        if g["coach_name"]:
            g["coach_is_me"] = g["coach_id"] == member.id
            state = db.scalars(
                select(SlotBoatState).where(
                    SlotBoatState.time_slot_id == time_slot_id,
                    SlotBoatState.boat_id == g["boat_id"],
                )
            ).first()
            g["coach_position"] = state.coach_position if state else "follow"
        # 按位次从大到小展示（无座位号的排最后）；前端附教练行后会再排一次
        g["names"].sort(key=lambda n: -(n["seat_no"] or 0))
    return ok({"items": items, "groups": list(groups.values())})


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
    return f"余 {remaining} 座"


@router.get("/boats")
def list_boats(
    slot_id: int = Query(...),
    boat_type_id: int = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """某时段某艇型的可用艇列表（选艇号步骤）：编号、余座、组属性。"""
    slot = scheduling_service.get_slot(db, slot_id)
    bt = db.get(BoatType, boat_type_id)
    if bt is None:
        raise NotFound("艇型不存在")
    from app.services import boat_group

    return ok({"items": boat_group.boats_for_slot(db, slot, boat_type_id, member_id=member.id)})


@router.get("/boat-seats")
def boat_seats(
    slot_id: int = Query(...),
    boat_id: int = Query(...),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """某艇某时段的座位图（选座位步骤）：逐座位占用与昵称。"""
    slot = scheduling_service.get_slot(db, slot_id)
    from app.services import boat_group

    return ok(boat_group.seat_map(db, slot, boat_id, member_id=member.id))


@router.get("/{booking_id}/crew")
def booking_crew(
    booking_id: int,
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """船员名单（艇长取消弹窗）：成员、艇长标识、可否取消与原因。"""
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise NotFound("预约不存在")
    if booking.boat_id is None:
        from app.errors import Conflict

        raise Conflict("该预约缺少艇信息")
    from app.services import boat_group

    return ok(boat_group.crew_list(db, booking, member))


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
    boat_id: int | None = Query(None),
    db: Session = Depends(get_db),
    member: Member = Depends(current_member),
):
    """某时间片可约的教练；boat_id=当前所选艇，已带该艇的教练仍可选。"""
    slot = scheduling_service.get_slot(db, slot_id)
    return ok({"items": booking_service.coaches_for_slot(db, slot, boat_id)})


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
        boat_id=payload.boat_id,
        seat_no=payload.seat_no,
        coach_position=payload.coach_position,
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
    logger.info(
        "[modify] booking=%s payload=%s",
        booking_id,
        json.dumps(
            {
                "time_slot_id": payload.time_slot_id,
                "boat_type_id": payload.boat_type_id,
                "boat_id": payload.boat_id,
                "seat_no": payload.seat_no,
                "kind": payload.kind,
                "coach_id": payload.coach_id,
                "coach_position": payload.coach_position,
                "member_booking_ids": payload.member_booking_ids,
                "member_seats": [
                    {"booking_id": x.booking_id, "seat_no": x.seat_no}
                    for x in (payload.member_seats or [])
                ],
                "coach_travels": payload.coach_travels,
            },
            ensure_ascii=False,
        ),
    )
    booking = db.get(Booking, booking_id)
    if booking is None:
        raise NotFound("预约不存在")
    result = booking_service.modify_booking(
        db,
        booking,
        actor=member,
        time_slot_id=payload.time_slot_id,
        boat_type_id=payload.boat_type_id,
        boat_id=payload.boat_id,
        seat_no=payload.seat_no,
        kind=payload.kind,
        coach_id=payload.coach_id,
        coach_position=payload.coach_position,
        member_booking_ids=payload.member_booking_ids,
        member_seats=[
            (x.booking_id, x.seat_no) for x in (payload.member_seats or [])
        ] or None,
        coach_travels=payload.coach_travels,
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
    if payload.member_booking_ids:
        # 艇长勾选取消：逐个校验同艇与截止后取消，全员各自收到通知
        from app.errors import Conflict, Forbidden
        from app.services import boat_group

        if not (
            boat_group.is_captain(db, booking)
            or booking.actual_user_id == member.id
        ):
            raise Forbidden("只有艇长可以取消其他成员的预约")
        # 严格按勾选列表取消（艇长想连自己一起取消时会在弹窗里勾选自己）
        ids = set(payload.member_booking_ids)
        # 取消自己会置空 boat_id，同艇校验要用循环前记录的原值
        my_boat_id = booking.boat_id
        my_slot_id = booking.time_slot_id
        targets = db.scalars(
            select(Booking).where(Booking.id.in_(ids))
        ).all()
        # 自己（若勾选）最后取消：取消后 boat_id 置空，艇长身份判定靠其余预约
        targets.sort(key=lambda t: t.id == booking.id)
        for t in targets:
            if t.id == booking.id:
                booking_service.cancel_booking(
                    db, t, by_member=member, reason=payload.reason
                )
                continue
            if t.boat_id != my_boat_id or t.time_slot_id != my_slot_id:
                raise Conflict("只能取消同艇成员的预约")
            booking_service.cancel_as_captain(
                db, t, captain=member, reason=payload.reason
            )
        db.commit()
        return ok({"cancelled": True, "count": len(ids)})
    booking_service.cancel_booking(db, booking, by_member=member, reason=payload.reason)
    db.commit()
    return ok({"cancelled": True})
