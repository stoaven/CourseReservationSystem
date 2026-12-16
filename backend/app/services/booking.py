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
    BoatUnavailability,
    Booking,
    BookingPolicy,
    Member,
    SlotBoatState,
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
    from app.models import Boat, BoatUnavailability
    from app.services import boat_group

    unavailable = {
        r.boat_id
        for r in db.scalars(
            select(BoatUnavailability).where(BoatUnavailability.date == slot.date)
        ).all()
    }
    items = []
    for bt in types:
        usage = by_type.get(bt.id)
        remaining = 0 if usage is None else max(0, usage.capacity - usage.used)
        # 可约艇数：仍有空位的在役艇（当日不可用标记的艇不计）
        free_boats = 0
        for boat in db.scalars(
            select(Boat).where(
                Boat.boat_type_id == bt.id, Boat.status == "in_service"
            )
        ).all():
            if boat.id in unavailable:
                continue
            if bt.seat_count - boat_group.seats_used(db, slot.id, boat.id) > 0:
                free_boats += 1
        items.append(
            {
                "id": bt.id,
                "code": bt.code,
                "name": bt.name,
                "seat_count": bt.seat_count,
                "remaining": remaining,
                "capacity": 0 if usage is None else usage.capacity,
                "free_boats": free_boats,
            }
        )
    return {"slot_id": slot.id, "items": items}


def coaches_for_slot(
    db: Session, slot: TimeSlot, exclude_boat_id: int | None = None
) -> list[dict]:
    """某时段的全部教练（含不在场的）：available=是否可选。

    exclude_boat_id：当前正在预约的艇——教练已带该艇时仍可选（沿用绑定），
    已带同时段其他艇则不可选（置灰）。
    """
    from app.services import boat_group
    from app.services.scheduling import (
        STATE_ABSENT,
        STATE_AVAILABLE,
        STATE_PRESENT_ONLY,
        coach_state,
    )

    rows = db.scalars(
        select(Member).where(Member.role_bits.bitwise_and(ROLE_COACH) != 0)
    ).all()
    items = []
    for c in rows:
        state = coach_state(db, c.id, slot.id)
        if state == STATE_ABSENT:
            subtitle, available = "该时段不在场，不可选", False
        elif state == STATE_PRESENT_ONLY:
            subtitle, available = "该时段在场但不接私教，不可选", False
        else:
            lessons = db.scalar(
                select(func.count(Booking.id)).where(
                    Booking.coach_id == c.id,
                    Booking.time_slot_id == slot.id,
                    Booking.status != "cancelled",   # 已取消的课不计入已接单数
                )
            )
            subtitle = f"本时段已接 {lessons} 单"
            available = True
            # 一教练一时段只带一条艇：已带其他艇则置灰不可选
            if boat_group.coach_boat_conflict(
                db, slot.id, c.id, exclude_boat_id=exclude_boat_id
            ):
                subtitle, available = "本时段已带另一条艇，不可选", False
            else:
                # 目标艇已是确立私教组且教练已定：其他教练置灰（仅绑定教练可选）
                state0 = (
                    boat_group.get_state(db, slot.id, exclude_boat_id)
                    if exclude_boat_id is not None
                    else None
                )
                if (
                    state0 is not None
                    and state0.nature == "private"
                    and state0.coach_id is not None
                    and c.id != state0.coach_id
                ):
                    subtitle, available = "该艇教练已确定，不可选", False
        items.append(
            {
                "id": c.id,
                "name": c.name,
                "subtitle": subtitle,
                "already_booked": bool(
                    state == STATE_AVAILABLE and lessons and lessons > 0
                )
                if available
                else False,
                "available": available,
            }
        )
    return items


# --------------------------------------------------------------------------
# 库存操作
# --------------------------------------------------------------------------
def _acquire_boat_slot(db: Session, slot_id: int, boat_type_id: int) -> bool:
    """占用一个座位（兼容单座调用）。"""
    return _acquire_boat_seats(db, slot_id, boat_type_id, 1)


def _acquire_boat_seats(
    db: Session, slot_id: int, boat_type_id: int, count: int
) -> bool:
    """占用 count 个座位。返回 False 表示余位不足。

    条件更新 + 行锁保证并发安全：影响行数为 0 即为满。
    """
    result = db.execute(
        update(SlotBoatUsage)
        .where(
            SlotBoatUsage.time_slot_id == slot_id,
            SlotBoatUsage.boat_type_id == boat_type_id,
            SlotBoatUsage.used + count <= SlotBoatUsage.capacity,
        )
        .values(used=SlotBoatUsage.used + count)
    )
    db.flush()
    return result.rowcount == 1


def allocate_free_seat(
    db: Session, slot: TimeSlot, boat_type_id: int
) -> tuple[Boat, int]:
    """兼容旧客户端：自动挑一条有空座的艇与最小空座。

    当前读（FOR UPDATE）配合 slot_boat_usage 行锁串行化，防并发重复挑座。
    """
    unavailable = select(BoatUnavailability.boat_id).where(
        BoatUnavailability.date == slot.date
    )
    # 全部候选艇行加锁（当前读），并把已占座位也用当前读取出：
    # REPEATABLE READ 下快照读会看不到其他事务刚提交的座位，导致反复抢同一座
    boats = db.scalars(
        select(Boat)
        .where(
            Boat.boat_type_id == boat_type_id,
            Boat.status == "in_service",
            Boat.id.not_in(unavailable),
        )
        .order_by(Boat.id)
        .with_for_update()
    ).all()
    taken_rows = db.execute(
        select(Booking.boat_id, Booking.seat_no)
        .where(
            Booking.time_slot_id == slot.id,
            Booking.boat_type_id == boat_type_id,
            Booking.status.in_(ACTIVE_STATUSES),
            Booking.seat_no.is_not(None),
        )
        .with_for_update()
    ).all()
    taken = {(b, s) for b, s in taken_rows}
    for boat in boats:
        bt = db.get(BoatType, boat.boat_type_id)
        seat_count = bt.seat_count if bt else 1
        for seat in range(1, seat_count + 1):
            if (boat.id, seat) not in taken:
                return boat, seat
    raise Conflict("该艇型已约满")


def release_boat_slot(db: Session, booking: Booking) -> None:
    """释放该预约占用的座位单位（提交时记录的 seat_units，保证加减对称）。"""
    release_boat_slot_by_type(
        db,
        booking.time_slot_id,
        booking.boat_type_id,
        count=booking.seat_units if booking.seat_units else 1,
    )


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
    boat_id: int | None = None,
    seat_no: int | None = None,
    coach_position: str | None = None,
) -> dict:
    """提交一次预约（座位级）。返回 requires_confirm 表示需要二次确认。

    - 指定 boat_id+seat_no：会员自选艇号与座位（新流程）
    - 未指定：兼容旧客户端/教练代约，自动挑有空座的艇与最小空座
    - 训练形式与教练按（时段×艇）组属性：加入已有艇时沿用组属性与绑定教练
    """
    from app.services import boat_group

    slot = db.get(TimeSlot, time_slot_id)
    if slot is None:
        raise NotFound("时间片不存在")
    boat_type = db.get(BoatType, boat_type_id)
    if boat_type is None:
        raise NotFound("艇型不存在")

    boat = None
    if boat_id is not None:
        boat = db.get(Boat, boat_id)
        if boat is None or boat.status != "in_service":
            raise NotFound("艇不存在或已停用")
        if boat.boat_type_id != boat_type_id:
            raise Conflict("艇与所选艇型不一致")
        used_today = db.scalars(
            select(BoatUnavailability.id).where(
                BoatUnavailability.boat_id == boat_id,
                BoatUnavailability.date == slot.date,
            )
        ).first()
        if used_today is not None:
            raise Conflict("该艇当日不可用")
        if seat_no is None or not (1 <= seat_no <= boat_type.seat_count):
            raise Conflict("座位号不合法")

    # 一时段一身份：本人在该时段担任教练时，预约只能落在自己带的艇上
    if actor is not None:
        bound = db.scalars(
            select(SlotBoatState).where(
                SlotBoatState.time_slot_id == time_slot_id,
                SlotBoatState.coach_id == actor.id,
            )
        ).first()
        if bound is not None:
            bound_boat = db.get(Boat, bound.boat_id)
            bound_code = bound_boat.code if bound_boat else str(bound.boat_id)
            if boat_id is None or boat_id != bound.boat_id:
                raise Conflict(
                    f"您是该时段 {bound_code} 的教练，只能预约该艇"
                )

    # 组属性：加入已有艇沿用其形式与绑定教练；空艇按本次选择确立
    state = (
        boat_group.get_state(db, time_slot_id, boat_id) if boat_id is not None else None
    )
    if state is not None:
        if state.nature == "private":
            coach_id = state.coach_id
            coach_position = None
        else:
            coach_id = None
            coach_position = None
    scope = "private" if coach_id else "free"
    nature_scope = scope  # 加入后的有效形式（自由艇强制 free，私教艇强制 private）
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
        # 一教练一时段只能带一条艇（组状态与预约双重检查）
        if boat_group.coach_boat_conflict(
            db, time_slot_id, coach_id, exclude_boat_id=boat_id
        ):
            raise Conflict("该教练在此时段已带另一条艇，请选择其他教练或时段")
        # 教练不能是本艇成员：同一人不能既是本艇成员又是本艇教练。
        # 加入已确立的组时不校验——教练以组状态为准（含自兼教练艇的正常加入）
        if (
            state is None
            or state.coach_id != coach_id
        ) and boat_group.coach_is_boat_member(db, time_slot_id, coach_id, boat_id):
            raise Conflict("教练不能选择本艇的成员")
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

    # 座位检查：目标座位被占给明确提示（并发由唯一索引兜底）
    if boat_id is not None and boat_group.seat_occupied(
        db, time_slot_id, boat_id, seat_no
    ):
        raise Conflict("该座位刚被预约，请重选")
    # 已确立的私教组：成员不能占用教练位号所在座位
    if (
        state is not None
        and state.nature == "private"
        and state.coach_position not in (None, "follow")
        and str(seat_no) == str(state.coach_position)
    ):
        raise Conflict("该座位为教练位，请选择其他座位")

    coach_position_effective = None
    if boat_id is not None:
        coach_position_effective = (
            str(coach_position)
            if (nature_scope == "private" and coach_position not in (None, ""))
            else ("follow" if nature_scope == "private" else None)
        )

    # 本人座位单位：通常 1；自兼教练且教练位与我的座位不同时为 2
    # （外部教练占座属组所有，不记在个人名下，归零时随组释放）
    own_units = 1 + (
        1
        if (
            coach_id is not None
            and actual is not None
            and coach_id == actual.id
            and coach_position_effective not in (None, "follow")
            and str(seat_no) != str(coach_position_effective)
        )
        else 0
    )

    # 占用库存（座位数）：成员 1 座；空艇首约私教且教练占座再加 1 座
    needed = 1
    if (
        state is None
        and boat_id is not None
        and nature_scope == "private"
        and coach_position_effective not in (None, "follow")
        and coach_id != (actual.id if actual is not None else None)
    ):
        # 教练另占一个座位单位；教练是本条预约的学员本人时同一座位，不加
        needed += 1

    # 自动挑座路径（未指定艇）：座位/艇被抢时自动换下一个重试
    attempt = 0
    while True:
        if boat_id is None:
            boat, seat_no = allocate_free_seat(db, slot, boat_type_id)
        try:
            # 确立/校验组状态（空艇首约按本次选择；已有艇校验沿属性）。
            # 并发首约同一空艇时状态唯一索引兜底，冲突按座位被抢处理；
            # 保存点包住，失败不污染外层事务
            if boat_id is not None:
                with db.begin_nested():
                    boat_group.establish_state(
                        db,
                        slot_id=time_slot_id,
                        boat_id=boat_id,
                        nature=nature_scope,
                        coach_id=coach_id if nature_scope == "private" else None,
                        coach_position=coach_position_effective,
                    )
            if not _acquire_boat_seats(db, time_slot_id, boat_type_id, needed):
                raise Conflict("该艇型已约满")
            # 用 SAVEPOINT 包住插入：失败时只回滚这一段，
            # 外层事务仍然可用，才能把已占用的座位还回去。
            with db.begin_nested():
                booking = Booking(
                    time_slot_id=time_slot_id,
                    boat_type_id=boat_type_id,
                    boat_id=boat.id if boat is not None else None,
                    seat_no=seat_no,
                    seat_units=own_units,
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
            break
        except IntegrityError as exc:
            # 回滚整个事务：REPEATABLE READ 下必须重开事务才能读到
            # 其他并发事务刚提交的座位/组状态（重试依赖新快照）。
            # 本事务里的 acquire 一并回滚，无需再 release
            db.rollback()
            msg = str(getattr(exc, "orig", exc))
            raced = (
                "uq_booking_slot_boat_seat" in msg or "uq_slot_boat_state" in msg
            )
            if raced and attempt < 8:
                attempt += 1
                continue
            if raced:
                raise Conflict("该座位刚被预约，请重选") from exc
            if "uq_booking_slot_user" in msg:
                raise Conflict("该时段已有一条约课，请先取消或改约") from exc
            raise

    # 预约成功不再发系统消息（消息中心只保留取消/改约等必要通知）
    boat_group.resync_usage(db, time_slot_id, boat_type_id)
    return {"booking_id": booking.id, "requires_confirm": False}


def release_boat_slot_by_type(
    db: Session, slot_id: int, boat_type_id: int, count: int = 1
) -> None:
    """按时间片与艇型释放 count 个座位。不会减到负数，兼容 SQLite。"""
    db.execute(
        update(SlotBoatUsage)
        .where(
            SlotBoatUsage.time_slot_id == slot_id,
            SlotBoatUsage.boat_type_id == boat_type_id,
        )
        .values(
            used=case(
                (SlotBoatUsage.used >= count, SlotBoatUsage.used - count), else_=0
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
    time_slot_id: int | None = None,
    boat_type_id: int | None = None,
    coach_id: int | None = None,
    boat_id: int | None = None,
    seat_no: int | None = None,
    coach_position: str | None = None,
    kind: str | None = None,
    member_booking_ids: list[int] | None = None,
    member_seats: list[tuple[int, int]] | None = None,
    coach_travels: bool = True,
) -> dict:
    """会员修改预约（座位级 + 艇长权限模型）。

    - 艇长：可改日期/时段/艇型/艇号（整组迁移）、形式（整组转化）、
      教练位号（整组生效），以及自己的座位
    - 非艇长：可把**自己的预约**迁移到其他时段/艇型/艇号（个人迁移，
      不影响同艇成员），或更换自己的座位；形式/教练仍仅艇长
    - 教练调整后的预约仍可修改；成功后状态回 booked、清除点名记录
    - 修改与取消同一截止规则（按艇属性）
    """
    from app.services import boat_group

    if booking.actual_user_id != actor.id:
        raise Forbidden("这不是你的预约")
    if booking.status not in (STATUS_BOOKED, STATUS_ADJUSTED):
        raise Conflict("该预约当前不可修改")
    ok, hint = can_member_cancel(db, booking, actor)   # 修改与取消同一截止规则
    if not ok:
        raise Conflict(hint)
    if booking.boat_id is None or booking.seat_no is None:
        raise Conflict("该预约缺少艇/座位信息，请取消后重新预约")

    captain = boat_group.is_captain(db, booking)
    slot_id = time_slot_id or booking.time_slot_id
    type_id = boat_type_id or booking.boat_type_id

    # ---- 权限拆分：形式/教练/教练位号是整组属性，仅艇长；艇长改期/改艇 = 整组迁移 ----
    # 非艇长改时段/艇型/艇号 = 个人迁移（只迁移自己的预约，成员间互不影响）
    group_changes = (
        (slot_id != booking.time_slot_id)
        or (type_id != booking.boat_type_id)
        or (boat_id is not None and boat_id != booking.boat_id)
        or (kind is not None and kind != boat_group.group_nature(
            db, booking.time_slot_id, booking.boat_id))
        or (coach_id is not None and coach_id != booking.coach_id)
        or (coach_position is not None)
    )
    if group_changes and not captain:
        solo_move = (
            (slot_id != booking.time_slot_id)
            or (type_id != booking.boat_type_id)
            or (boat_id is not None and boat_id != booking.boat_id)
        )
        group_attr_changed = (
            (kind is not None and kind != boat_group.group_nature(
                db, booking.time_slot_id, booking.boat_id))
            or (coach_id is not None and coach_id != booking.coach_id)
            or (coach_position is not None)
        )
        if not solo_move or group_attr_changed:
            raise Conflict(
                "只有艇长可以修改本艇的形式/教练，可联系艇长或仅修改自己的预约"
            )
        member_booking_ids = [booking.id]   # 个人迁移：只带自己

    if (
        not group_changes
        and (seat_no is None or seat_no == booking.seat_no)
        and not member_seats
    ):
        raise Conflict("预约内容未变化")

    # ---- 1) 形式转化（艇长；整组生效）----
    # 修改预约不改变训练形式：自由训练只能保持自由，无法转为私教课
    if (
        kind == "private"
        and boat_group.group_nature(db, booking.time_slot_id, booking.boat_id)
        == "free"
    ):
        raise Conflict("修改预约不可改变训练形式，请重新预约。")
    if kind is not None and kind != boat_group.group_nature(
        db, booking.time_slot_id, booking.boat_id
    ):
        if kind == "private":
            boat_group.convert_nature(
                db, booking, nature="private",
                coach_id=coach_id, coach_position=coach_position or "follow",
            )
        else:
            boat_group.convert_nature(db, booking, nature="free")
        db.flush()

    # ---- 艇变更判定（教练位号/成员迁移都依赖）----
    boat_change_now = (
        slot_id != booking.time_slot_id
        or type_id != booking.boat_type_id
        or (boat_id is not None and boat_id != booking.boat_id)
    )

    # ---- 2) 教练位号（艇长；整组生效；不换艇时才在原艇上改位号）----
    # 换艇/成员迁移时教练位随迁移落到目标艇，由成员分支处理
    if (
        coach_position is not None
        and not boat_change_now
        and coach_position != boat_group.get_state(
            db, booking.time_slot_id, booking.boat_id
        ).coach_position
        and boat_group.group_nature(db, booking.time_slot_id, booking.boat_id) == "private"
    ):
        _change_coach_position(db, booking, coach_position)

    # ---- 3) 艇变更 ----
    if member_booking_ids:
        # 艇长勾选成员（可含自己）整组按原座位迁移；目标须同型或更大（既有规则）
        if (
            not boat_change_now
            and (seat_no is None or seat_no == booking.seat_no)
            and not member_seats
        ):
            raise Conflict("预约内容未变化")
        boat_group.move_selected_members(
            db, booking, member_booking_ids,
            to_slot_id=slot_id, to_boat_id=(boat_id or booking.boat_id),
            to_boat_type_id=type_id, seat_no=seat_no,
            member_seats=member_seats, travel_coach=coach_travels,
            new_coach_id=coach_id if kind == "private" else None,
        )
        db.refresh(booking)
        booking.status = STATUS_BOOKED
        booking.checked_in_by = None
        booking.checked_in_at = None
        db.flush()
        boat_group.resync_usage(db, booking.time_slot_id, booking.boat_type_id)
        # 教练位号落目标艇：该座若已被成员占（迁移后布局）则拒绝
        if (
            kind == "private"
            and coach_travels
            and coach_position not in (None, "", "follow")
            and boat_group.seat_occupied(db, slot_id, boat_id, int(coach_position))
        ):
            raise Conflict("该座位已被成员占用，教练位号请选空座")
        # 私教随迁：确立目标组状态并落教练位号（follow 或座位号）
        if (
            kind == "private"
            and coach_id is not None
            and boat_group.get_state(db, slot_id, boat_id) is None
        ):
            boat_group.establish_state(
                db,
                slot_id=slot_id,
                boat_id=boat_id,
                nature="private",
                coach_id=coach_id,
                coach_position=coach_position or "follow",
            )
        elif (
            kind == "private"
            and coach_id is not None
            and coach_position is not None
        ):
            st = boat_group.get_state(db, slot_id, boat_id)
            if st is not None and st.coach_id == coach_id:
                st.coach_position = coach_position
        db.flush()
        return {"booking_id": booking.id}
    if boat_change_now:
        target_boat = boat_id or booking.boat_id
        boat_group.move_group(
            db, booking, to_slot_id=slot_id, to_boat_id=target_boat,
            to_boat_type_id=type_id,
        )
        db.flush()
        # 迁移后成员座位已重排；若艇长还指定了自己的座位则再换
        db.refresh(booking)
        if seat_no is not None and seat_no != booking.seat_no:
            _change_own_seat(db, booking, seat_no)
        # 迁移随组携带教练；艇长同时指定了新教练则再整组更换
        if coach_id is not None and coach_id != booking.coach_id:
            boat_group.change_coach(db, booking, coach_id)
        booking.status = STATUS_BOOKED
        booking.checked_in_by = None
        booking.checked_in_at = None
        db.flush()
        boat_group.resync_usage(db, booking.time_slot_id, booking.boat_type_id)
        return {"booking_id": booking.id}

    # ---- 4) 同艇内换座（艇长与非艇长都可；只动自己）----
    if seat_no is not None and seat_no != booking.seat_no:
        _change_own_seat(db, booking, seat_no)

    # ---- 5) 教练更换（艇长；同艇同时段，整组生效）----
    if coach_id is not None and coach_id != booking.coach_id:
        boat_group.change_coach(db, booking, coach_id)

    # 教练调整/点名属于旧安排：修改后回到「已预约」，待新时段再次点名
    booking.status = STATUS_BOOKED
    booking.checked_in_by = None
    booking.checked_in_at = None
    db.flush()
    boat_group.resync_usage(db, booking.time_slot_id, booking.boat_type_id)
    return {"booking_id": booking.id}


def _change_own_seat(db: Session, booking: Booking, seat_no: int) -> None:
    """同艇同时段内换座：目标座必须为空座。"""
    from app.services import boat_group

    bt = db.get(BoatType, booking.boat_type_id)
    if bt is None or not (1 <= seat_no <= bt.seat_count):
        raise Conflict("座位号不合法")
    if boat_group.seat_occupied(db, booking.time_slot_id, booking.boat_id, seat_no):
        raise Conflict("该座位刚被预约，请重选")
    with db.begin_nested():
        booking.seat_no = seat_no
        try:
            db.flush()
        except IntegrityError as exc:
            raise Conflict("该座位刚被预约，请重选") from exc


def _change_coach_position(db: Session, booking: Booking, coach_position: str) -> None:
    """艇长修改教练位号（整组生效）：座位编号须为空座；占座口径同步 ±1。"""
    from app.services import boat_group

    state = boat_group.get_state(db, booking.time_slot_id, booking.boat_id)
    if state is None or state.nature != "private":
        raise Conflict("该艇不是私教课用艇")
    bt = db.get(BoatType, booking.boat_type_id)
    old_seat = (
        state.coach_position not in (None, "follow")
    )
    if coach_position == "follow":
        new_seat = False
        state.coach_position = "follow"
    else:
        try:
            pos = int(coach_position)
        except ValueError as exc:
            raise Conflict("教练位号不合法") from exc
        if bt is None or not (1 <= pos <= bt.seat_count):
            raise Conflict("教练位号超出该艇座位数")
        if boat_group.seat_occupied(db, booking.time_slot_id, booking.boat_id, pos):
            raise Conflict("该座位已被成员占用，教练位号请选空座")
        new_seat = True
        state.coach_position = str(pos)
    if old_seat and not new_seat:
        release_boat_slot_by_type(db, booking.time_slot_id, booking.boat_type_id, 1)
    elif new_seat and not old_seat:
        if not _acquire_boat_seats(db, booking.time_slot_id, booking.boat_type_id, 1):
            # 容量不足：回滚位号变更
            db.rollback()
            raise Conflict("该艇型余位不足，无法为教练占用座位")
    db.flush()
    boat_group.resync_usage(db, booking.time_slot_id, booking.boat_type_id)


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
    if original_boat_id is not None:
        boat_group.resync_usage(db, booking.time_slot_id, booking.boat_type_id)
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
    if bookings:
        from app.services import boat_group

        first = bookings[0]
        boat_group.resync_usage(db, first.time_slot_id, first.boat_type_id)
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

        # 座位级信息：座位号、同艇伙伴昵称、艇长标识、教练位号
        seat_no = b.seat_no
        boat_mates: list[str] = []
        is_captain = False
        coach_position = None
        if b.boat_id is not None and b.status != STATUS_CANCELLED:
            from app.services import boat_group

            mates = [
                m for m in boat_group.active_members(db, b.time_slot_id, b.boat_id)
                if m.id != b.id
            ]
            for m in mates:
                if m.actual_user_id is not None:
                    mm = db.get(Member, m.actual_user_id)
                    boat_mates.append((mm.nickname or mm.name) if mm else m.actual_name)
                else:
                    boat_mates.append(m.actual_name)
            cap = boat_group.captain_booking(db, b.time_slot_id, b.boat_id)
            is_captain = cap is not None and cap.id == b.id
            st = boat_group.get_state(db, b.time_slot_id, b.boat_id)
            coach_position = st.coach_position if st is not None else None

        item = {
            "id": b.id,
            "time_slot_id": b.time_slot_id,
            "boat_type_id": b.boat_type_id,
            # 生效艇号：取消后 boat_id 已置空，回退原艇号供同船伙伴定位分组
            "boat_id": b.boat_id if b.boat_id is not None else b.cancelled_boat_id,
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
            "seat_no": seat_no,
            "boat_mates": boat_mates,
            "is_captain": is_captain,
            "coach_position": coach_position,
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


def record_attendance(
    db: Session, booking: Booking, status: str, *, by: Member
) -> Booking:
    """点名核销：把预约标成已到（attended）或缺勤（absent），记下操作人。

    已预约、已到、缺勤之间可以互相改判（点错了能改）；已取消、被教练调整过的不能再点名。
    签到闸门（课次开始前 60 分钟）由调用方决定：教练端受限，后台不受限。
    """
    if status not in (STATUS_ATTENDED, STATUS_ABSENT):
        raise Conflict("核销状态只能是已到或缺勤")
    if booking.status not in (STATUS_BOOKED, STATUS_ATTENDED, STATUS_ABSENT):
        raise Conflict("该预约当前状态不可点名")
    booking.status = status
    booking.checked_in_by = by.id
    booking.checked_in_at = dt.datetime.now()
    db.flush()
    return booking


def _status_text(status: str) -> str:
    return {
        STATUS_BOOKED: "已预约",
        STATUS_ATTENDED: "已签到",
        STATUS_ABSENT: "缺勤",
        STATUS_CANCELLED: "已取消",
        STATUS_ADJUSTED: "教练调整",
    }.get(status, status)


def cancel_as_captain(
    db: Session, booking: Booking, *, captain: Member, reason: str | None = None
) -> Booking:
    """艇长勾选取消其他成员的预约：校验同艇与截止后按单人取消处理。

    - 须与艇长本人的预约同（时段×艇）
    - 被取消者按艇属性截止校验（与本人取消一致）
    - 通知文案沿用取消通知（被取消者收到）
    """
    from app.services import boat_group

    if booking.status != STATUS_BOOKED:
        raise Conflict("该预约当前不可取消")
    if booking.boat_id is None:
        raise Conflict("该预约缺少艇信息")
    cap = boat_group.captain_booking(db, booking.time_slot_id, booking.boat_id)
    if cap is None or cap.actual_user_id != captain.id:
        raise Conflict("只有艇长可以取消其他成员的预约")
    # 截止按被取消者与艇属性判定
    target_member = db.get(Member, booking.actual_user_id) if booking.actual_user_id else None
    if target_member is not None:
        ok, hint = can_member_cancel(db, booking, target_member)
        if not ok:
            raise Conflict(hint)
    return cancel_booking(
        db, booking, by_staff=captain, reason=reason or "艇长代为取消"
    )
