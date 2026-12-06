"""约课服务。

库存扣减全部走数据库层的条件更新（`UPDATE ... WHERE used < capacity`），
配合唯一索引，保证并发下不超卖、同时间片一人一艇。
"""

import datetime as dt

from sqlalchemy import case, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.errors import Conflict, Forbidden, NotFound
from app.models import (
    ROLE_COACH,
    Boat,
    BoatType,
    Booking,
    BookingPolicy,
    Member,
    SlotBoatUsage,
    TimeSlot,
)
from app.services import members as member_service
from app.services import messages as message_service

STATUS_BOOKED = "booked"
STATUS_ATTENDED = "attended"
STATUS_ABSENT = "absent"
STATUS_CANCELLED = "cancelled"
STATUS_ADJUSTED = "adjusted"

# 占用着艇位的状态（已取消的不再占位）
ACTIVE_STATUSES = (STATUS_BOOKED, STATUS_ATTENDED, STATUS_ABSENT, STATUS_ADJUSTED)


# --------------------------------------------------------------------------
# 策略
# --------------------------------------------------------------------------
def get_policy(db: Session, scope: str) -> BookingPolicy:
    """取约课策略；没有就建一条默认的。

    并发下多个请求可能同时发现「没有策略行」并同时插入，
    scope 上有唯一约束，所以插入要用 SAVEPOINT 包住：
    失败时回滚到保存点再重新读取别人刚建的那条。
    """
    policy = db.scalars(
        select(BookingPolicy).where(BookingPolicy.scope == scope)
    ).first()
    if policy is not None:
        return policy

    savepoint = db.begin_nested()
    try:
        policy = BookingPolicy(scope=scope)
        db.add(policy)
        db.flush()
        savepoint.commit()
        return policy
    except IntegrityError:
        savepoint.rollback()
        existing = db.scalars(
            select(BookingPolicy).where(BookingPolicy.scope == scope)
        ).first()
        if existing is None:
            raise
        return existing


def set_policy(db: Session, scope: str, **fields) -> BookingPolicy:
    policy = get_policy(db, scope)
    for key, value in fields.items():
        if value is not None and hasattr(policy, key):
            setattr(policy, key, value)
    db.flush()
    return policy


def hours_until(slot: TimeSlot) -> float:
    now = dt.datetime.now()
    return (slot.ends_at - now).total_seconds() / 3600.0


# --------------------------------------------------------------------------
# 查询
# --------------------------------------------------------------------------
def slot_availability(db: Session, slot: TimeSlot) -> dict:
    """某时间片各艇型的剩余可约条数（库存层面的共享剩余）。"""
    usages = db.scalars(
        select(SlotBoatUsage).where(SlotBoatUsage.time_slot_id == slot.id)
    ).all()
    by_type = {u.boat_type_id: u for u in usages}
    types = db.scalars(select(BoatType).order_by(BoatType.display_order)).all()
    items = []
    for bt in types:
        usage = by_type.get(bt.id)
        remaining = 0 if usage is None else max(0, usage.capacity - usage.used)
        items.append(
            {
                "id": bt.id,
                "code": bt.code,
                "name": bt.name,
                "seat_count": bt.seat_count,
                "remaining": remaining,
                "capacity": 0 if usage is None else usage.capacity,
            }
        )
    return {"slot_id": slot.id, "items": items}


def coaches_for_slot(db: Session, slot: TimeSlot) -> list[dict]:
    from app.services.scheduling import STATE_AVAILABLE, coach_state

    rows = db.scalars(
        select(Member).where(Member.role_bits.bitwise_and(ROLE_COACH) != 0)
    ).all()
    items = []
    for c in rows:
        if coach_state(db, c.id, slot.id) != STATE_AVAILABLE:
            continue
        lessons = db.scalar(
            select(func.count(Booking.id)).where(
                Booking.coach_id == c.id,
                Booking.time_slot_id == slot.id,
                Booking.status != "cancelled",   # 已取消的课不计入已接单数
            )
        )
        items.append(
            {
                "id": c.id,
                "name": c.name,
                "subtitle": f"本时段已接 {lessons} 单",
                "already_booked": bool(lessons),
            }
        )
    return items


# --------------------------------------------------------------------------
# 库存操作
# --------------------------------------------------------------------------
def _acquire_boat_slot(db: Session, slot_id: int, boat_type_id: int) -> bool:
    """占用一条艇位。返回 False 表示已约满。

    条件更新 + 行锁保证并发安全：影响行数为 0 即为满。
    """
    result = db.execute(
        update(SlotBoatUsage)
        .where(
            SlotBoatUsage.time_slot_id == slot_id,
            SlotBoatUsage.boat_type_id == boat_type_id,
            SlotBoatUsage.used < SlotBoatUsage.capacity,
        )
        .values(used=SlotBoatUsage.used + 1)
    )
    db.flush()
    return result.rowcount == 1


def release_boat_slot(db: Session, booking: Booking) -> None:
    """释放一条艇位。"""
    release_boat_slot_by_type(db, booking.time_slot_id, booking.boat_type_id)


def allocate_boat(db: Session, slot: TimeSlot, boat_type_id: int) -> Boat:
    """从该时间片该艇型中挑一条可用艇。

    「已被占用」必须用**当前读**（FOR UPDATE），不能用快照读：
    MySQL 默认 REPEATABLE READ 下，并发请求各自在自己的旧快照里
    会看到同一条艇还空着，于是抢同一条艇（唯一索引 uq_booking_slot_boat
    会拦下，但请求已经失败了）。
    同一 (时间片, 艇型) 的并发已被 slot_boat_usage 的行锁串行化，
    所以这里的锁定读不会互相等待。
    """
    taken = db.scalars(
        select(Booking.boat_id)
        .where(
            Booking.time_slot_id == slot.id,
            Booking.status.in_(ACTIVE_STATUSES),
        )
        .with_for_update()
    ).all()

    from app.models import BoatUnavailability

    unavailable = select(BoatUnavailability.boat_id).where(
        BoatUnavailability.date == slot.date
    )
    boat = db.scalars(
        select(Boat)
        .where(
            Boat.boat_type_id == boat_type_id,
            Boat.status == "in_service",
            Boat.id.not_in(taken),
            Boat.id.not_in(unavailable),
        )
        .order_by(Boat.id)
        .limit(1)
    ).first()
    if boat is None:
        raise Conflict("该艇型暂时没有可分配的艇")
    return boat


# --------------------------------------------------------------------------
# 约课
# --------------------------------------------------------------------------
def submit_booking(
    db: Session,
    *,
    actor: Member,
    time_slot_id: int,
    boat_type_id: int,
    coach_id: int | None = None,
    actual_user_id: int | None = None,
    actual_name: str | None = None,
    guest_confirmed: bool = False,
    confirm_locked: bool = False,
) -> dict:
    """提交一次预约。返回 requires_confirm 表示需要二次确认。"""
    slot = db.get(TimeSlot, time_slot_id)
    if slot is None:
        raise NotFound("时间片不存在")
    boat_type = db.get(BoatType, boat_type_id)
    if boat_type is None:
        raise NotFound("艇型不存在")

    scope = "private" if coach_id else "free"
    policy = get_policy(db, scope)

    # 策略校验
    hours = hours_until(slot)
    if hours < policy.min_lead_hours:
        raise Conflict(f"该时段需提前 {policy.min_lead_hours} 小时预约")
    if hours > policy.max_horizon_days * 24:
        raise Conflict(f"最多只能预约 {policy.max_horizon_days} 天内的课程")

    # 约完即不可取消：需要二次确认
    if not confirm_locked and policy.cancel_deadline_hours >= policy.min_lead_hours:
        if hours <= policy.cancel_deadline_hours:
            return {"requires_confirm": True}

    # 实际学员：指定会员 → 该会员；只给名字 → 访客；都不给 → 预约人自己
    if actual_user_id is not None:
        actual = db.get(Member, actual_user_id)
        if actual is None:
            raise NotFound("被帮会员不存在")
        actual_is_member = True
        name = actual.name
        member_service.assert_booking_allowed(actual, slot.date)
    elif actual_name:
        actual = None
        actual_is_member = False
        name = actual_name
        if not guest_confirmed:
            raise Conflict("代约访客需要确认该学员符合上船条件")
    else:
        actual = actor
        actual_is_member = True
        name = actor.name

    if coach_id is not None:
        coach = db.get(Member, coach_id)
        if coach is None or not coach.is_coach:
            raise NotFound("教练不存在")
        # 同一教练同一时段只能带一节私教课（唯一索引 uq_booking_coach_slot 兜底并发）
        dup_coach = db.scalars(
            select(Booking).where(
                Booking.time_slot_id == time_slot_id,
                Booking.coach_id == coach_id,
                Booking.status.in_(ACTIVE_STATUSES),
            )
        ).first()
        if dup_coach is not None:
            raise Conflict("该教练在此时段已有私教安排，请选择其他教练或时段")
    member_service.assert_booking_allowed(actor, slot.date)

    # 同一时段一人只能有一条预约：先给友好提示（唯一索引 uq_booking_slot_user 兜底并发）
    if actual is not None:
        dup = db.scalars(
            select(Booking).where(
                Booking.time_slot_id == time_slot_id,
                Booking.actual_user_id == actual.id,
                Booking.status.in_(ACTIVE_STATUSES),
            )
        ).first()
        if dup is not None:
            raise Conflict("该时段已有一条约课，可在「我的约课」中查看，或先取消后再改约")

    # 占用库存（条件更新，防超卖）
    if not _acquire_boat_slot(db, time_slot_id, boat_type_id):
        raise Conflict("该艇型已约满")

    try:
        # 用 SAVEPOINT 包住插入：失败时只回滚这一段，
        # 外层事务仍然可用，才能把已占用的艇位还回去。
        with db.begin_nested():
            boat = allocate_boat(db, slot, boat_type_id)
            booking = Booking(
                time_slot_id=time_slot_id,
                boat_type_id=boat_type_id,
                boat_id=boat.id,
                coach_id=coach_id,
                actual_user_id=actual.id if actual is not None else None,
                actual_name=name,
                actual_is_member=actual_is_member,
                guest_confirmed=guest_confirmed,
                booked_by_user_id=actor.id,
                # 访客（actual 为 None）与代他人预约都算代约
                is_proxy=bool(actual is None or actual.id != actor.id),
                status=STATUS_BOOKED,
            )
            db.add(booking)
            db.flush()
    except Exception as exc:
        release_boat_slot_by_type(db, time_slot_id, boat_type_id)
        if isinstance(exc, IntegrityError):
            # 并发兜底：把三把唯一锁的冲突翻译成业务提示
            msg = str(getattr(exc, "orig", exc))
            if "uq_booking_coach_slot" in msg:
                raise Conflict("该教练在此时段已有私教安排，请选择其他教练或时段") from exc
            if "uq_booking_slot_user" in msg:
                raise Conflict("该时段已有一条约课，请先取消或改约") from exc
            if "uq_booking_slot_boat" in msg:
                raise Conflict("该艇刚被其他人占用，请重试") from exc
        raise

    # 预约成功不再发系统消息（消息中心只保留取消/改约等必要通知）
    return {"booking_id": booking.id, "requires_confirm": False}


def release_boat_slot_by_type(db: Session, slot_id: int, boat_type_id: int) -> None:
    """按时间片与艇型释放一条艇位。用 CASE 保证不会减到负数，且兼容 SQLite。"""
    db.execute(
        update(SlotBoatUsage)
        .where(
            SlotBoatUsage.time_slot_id == slot_id,
            SlotBoatUsage.boat_type_id == boat_type_id,
        )
        .values(
            used=case(
                (SlotBoatUsage.used > 0, SlotBoatUsage.used - 1), else_=0
            )
        )
    )
    db.flush()


# --------------------------------------------------------------------------
# 取消
# --------------------------------------------------------------------------
def can_member_cancel(db: Session, booking: Booking, member: Member) -> tuple[bool, str]:
    """会员能否取消自己的预约。返回 (可否, 提示)。

    截止按艇属性：预约在艇上时按（时段×艇）组属性取策略 scope，
    不再按单条预约的形式（艇转私教后全员按私教截止）。
    """
    if booking.actual_user_id != member.id:
        return False, "这不是你的预约"
    if booking.boat_id is not None:
        from app.services import boat_group

        scope = boat_group.group_scope(db, booking.time_slot_id, booking.boat_id)
    else:
        scope = "private" if booking.coach_id else "free"
    policy = get_policy(db, scope)
    slot = db.get(TimeSlot, booking.time_slot_id)
    hours = hours_until(slot)
    if hours <= policy.cancel_deadline_hours:
        return False, f"该预约需提前 {policy.cancel_deadline_hours} 小时取消"
    return True, ""


def modify_booking(
    db: Session,
    booking: Booking,
    *,
    actor: Member,
    time_slot_id: int,
    boat_type_id: int,
    coach_id: int | None = None,
) -> dict:
    """会员修改自己的预约（时段/艇型/教练）。保持原预约行，历史可追溯。

    校验与创建一致：策略窗口、本人该时段唯一、教练档期、库存占用。
    先占新艇位再释放旧艇位（同一事务，任一步失败整体回滚）。
    """
    if booking.actual_user_id != actor.id:
        raise Forbidden("这不是你的预约")
    # 教练调整（现场改派）后的预约仍允许会员修改：新内容视为全新预约
    if booking.status not in (STATUS_BOOKED, STATUS_ADJUSTED):
        raise Conflict("该预约当前不可修改")
    ok, hint = can_member_cancel(db, booking, actor)   # 修改与取消同一截止规则
    if not ok:
        raise Conflict(hint)

    from app.services import scheduling as scheduling_service

    slot = scheduling_service.get_slot(db, time_slot_id)
    boat_type = db.get(BoatType, boat_type_id)
    if boat_type is None:
        raise NotFound("艇型不存在")

    if (
        slot.id == booking.time_slot_id
        and boat_type_id == booking.boat_type_id
        and (coach_id or None) == (booking.coach_id or None)
    ):
        raise Conflict("预约内容未变化")

    scope = "private" if coach_id else "free"
    policy = get_policy(db, scope)
    hours = hours_until(slot)
    if hours < policy.min_lead_hours:
        raise Conflict(f"该时段需提前 {policy.min_lead_hours} 小时预约")
    if hours > policy.max_horizon_days * 24:
        raise Conflict(f"最多只能改到 {policy.max_horizon_days} 天内的课程")

    member_service.assert_booking_allowed(actor, slot.date)

    if coach_id is not None:
        coach = db.get(Member, coach_id)
        if coach is None or not coach.is_coach:
            raise NotFound("教练不存在")
        dup_coach = db.scalars(
            select(Booking).where(
                Booking.time_slot_id == time_slot_id,
                Booking.coach_id == coach_id,
                Booking.status.in_(ACTIVE_STATUSES),
                Booking.id != booking.id,
            )
        ).first()
        if dup_coach is not None:
            raise Conflict("该教练在此时段已有私教安排，请选择其他教练或时段")

    # 同一时段一人一条：排除本预约自身
    dup = db.scalars(
        select(Booking).where(
            Booking.time_slot_id == time_slot_id,
            Booking.actual_user_id == booking.actual_user_id,
            Booking.status.in_(ACTIVE_STATUSES),
            Booking.id != booking.id,
        )
    ).first()
    if dup is not None:
        raise Conflict("该时段已有一条约课，可先取消后再改约")

    # 先占新艇位（失败即抛错，未动旧占用），再释放旧艇位
    if not _acquire_boat_slot(db, time_slot_id, boat_type_id):
        raise Conflict("该艇型已约满")
    boat = allocate_boat(db, slot, boat_type_id)
    release_boat_slot(db, booking)

    booking.time_slot_id = slot.id
    booking.boat_type_id = boat_type_id
    booking.boat_id = boat.id
    booking.coach_id = coach_id   # kind 为派生属性，由教练_id 推导
    # 教练调整/点名属于旧安排：修改后回到「已预约」，待新时段再次点名
    booking.status = STATUS_BOOKED
    booking.checked_in_by = None
    booking.checked_in_at = None
    db.flush()
    return {"booking_id": booking.id}


def cancel_booking(
    db: Session,
    booking: Booking,
    *,
    by_member: Member | None = None,
    by_staff: Member | None = None,
    reason: str | None = None,
) -> Booking:
    """取消一条预约。会员受截止时长约束；教练与运营不受限。"""
    if by_member is not None:
        ok, hint = can_member_cancel(db, booking, by_member)
        if not ok:
            raise Conflict(hint)

    slot = db.get(TimeSlot, booking.time_slot_id)
    original_boat_id = booking.boat_id  # 取消会置空 boat_id，组状态清理要用原值
    member_id = booking.actual_user_id or booking.booked_by_user_id
    kind = "私教课" if booking.coach_id else "自由训练"
    coach_name = ""
    if booking.coach_id:
        coach = db.get(Member, booking.coach_id)
        coach_name = (coach.nickname or coach.name) if coach else ""
    slot_label = f"{slot.date.isoformat()} {slot.start_time.strftime('%H:%M')}"

    booking.status = STATUS_CANCELLED
    booking.cancelled_user_id = booking.actual_user_id
    booking.cancelled_boat_id = booking.boat_id
    booking.actual_user_id = None
    booking.boat_id = None  # 释放艇位，唯一索引才不会继续占着这条艇
    booking.cancel_reason = reason or ("会员主动取消" if by_member else "教练取消")
    booking.cancelled_by = (by_member or by_staff).id if (by_member or by_staff) else None
    release_boat_slot(db, booking)

    if by_staff is not None and member_id:
        line = f"{slot_label} {kind}"
        if coach_name:
            line += f"（教练：{coach_name}）"
        message_service.create_system_message(
            db,
            member_id,
            message_service.BOOKING_CANCELLED,
            "你的预约已被取消",
            f"{line}已被取消。如有疑问请联系教练或俱乐部。",
            ref_id=booking.id,
        )
    # 组状态主动清空：该艇该时段归零时释放属性与教练（读路径另有惰性兜底）
    from app.services import boat_group

    if original_boat_id is not None:
        boat_group.cleanup_if_empty(db, booking.time_slot_id, original_boat_id)
    db.flush()
    return booking


def cancel_bookings(
    db: Session,
    booking_ids: list[int],
    *,
    by_staff: Member,
    reason: str | None = None,
) -> dict:
    """批量取消：教练与运营可用。每条取消记录单独生成一条系统通知。"""
    bookings = db.scalars(select(Booking).where(Booking.id.in_(booking_ids))).all()
    notified: set[int] = set()
    cancelled = 0
    for b in bookings:
        if b.status != STATUS_BOOKED:
            continue
        member_id = b.actual_user_id or b.booked_by_user_id
        slot = db.get(TimeSlot, b.time_slot_id)
        kind = "私教课" if b.coach_id else "自由训练"
        line = f"{slot.date.isoformat()} {slot.start_time.strftime('%H:%M')} {kind}"
        if b.coach_id:
            c = db.get(Member, b.coach_id)
            if c:
                line += f"（教练：{c.nickname or c.name}）"
        if member_id:
            message_service.create_system_message(
                db,
                member_id,
                message_service.BOOKING_CANCELLED,
                "你的预约已被取消",
                f"{line}已被取消。如有疑问请联系教练或俱乐部。",
                ref_id=b.id,
            )
            notified.add(member_id)
        b.status = STATUS_CANCELLED
        b.cancelled_user_id = b.actual_user_id
        b.cancelled_boat_id = b.boat_id
        b.actual_user_id = None
        b.boat_id = None  # 释放艇位
        b.cancel_reason = reason or "教练取消"
        b.cancelled_by = by_staff.id
        release_boat_slot(db, b)
        cancelled += 1
    db.flush()
    return {
        "cancelled": cancelled,
        "affected_members": len(notified),
    }


# --------------------------------------------------------------------------
# 会员侧列表
# --------------------------------------------------------------------------
def my_bookings(db: Session, member: Member) -> list[dict]:
    rows = db.scalars(
        select(Booking)
        .where(
            (Booking.actual_user_id == member.id)
            | ((Booking.booked_by_user_id == member.id) & (Booking.actual_user_id.is_(None)))
        )
        .order_by(Booking.id.desc())
    ).all()

    today = dt.date.today()

    def _start_key(b):
        slot = db.get(TimeSlot, b.time_slot_id)
        return (slot.date, slot.start_time, b.id)

    rows = sorted(rows, key=_start_key)  # 组内按课次开始时间先后展示
    groups = {"today": [], "upcoming": [], "history": []}
    for b in rows:
        slot = db.get(TimeSlot, b.time_slot_id)
        bt = db.get(BoatType, b.boat_type_id)
        boat_type = db.get(Boat, b.boat_id) if b.boat_id else None
        coach = db.get(Member, b.coach_id) if b.coach_id else None
        booker = db.get(Member, b.booked_by_user_id)
        can_cancel, hint = (False, "")
        if b.status in (STATUS_BOOKED, STATUS_ADJUSTED):
            can_cancel, hint = can_member_cancel(db, b, member)

        item = {
            "id": b.id,
            "time_slot_id": b.time_slot_id,
            "boat_type_id": b.boat_type_id,
            "coach_id": b.coach_id,
            "date": slot.date.isoformat(),
            "date_text": slot.date.isoformat(),
            "start_text": slot.start_time.strftime("%H:%M"),
            "end_text": slot.end_time.strftime("%H:%M"),
            "kind": "private" if b.coach_id else "free",
            "kind_text": "私教课" if b.coach_id else "自由训练",
            "boat_type_name": bt.name,
            "boat_type_code": bt.code,
            "boat_code": boat_type.code if boat_type else None,
            "coach_name": coach.name if coach else None,
            "actual_name": b.actual_name,
            "actual_is_guest": not b.actual_is_member,
            "booked_by_name": booker.name if booker else None,
            "is_proxy": b.is_proxy,
            "status": b.status,
            "status_text": _status_text(b.status),
            "can_cancel": can_cancel,
            "lock_hint": hint,
        }
        if slot.date == today:
            groups["today"].append(item)
        elif slot.date > today:
            groups["upcoming"].append(item)
        else:
            groups["history"].append(item)

    return [
        {"key": "today", "label": "今天", "items": groups["today"]},
        {"key": "upcoming", "label": "即将到来", "items": groups["upcoming"]},
        {"key": "history", "label": "历史", "items": groups["history"]},
    ]


def _status_text(status: str) -> str:
    return {
        STATUS_BOOKED: "已预约",
        STATUS_ATTENDED: "已签到",
        STATUS_ABSENT: "缺勤",
        STATUS_CANCELLED: "已取消",
        STATUS_ADJUSTED: "教练调整",
    }.get(status, status)
