"""排期与艇池服务：可预约时间范围、时间片生成、教练档期与在场状态。"""

import datetime as dt

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.errors import AppError, Conflict, NotFound
from app.models import (
    ROLE_COACH,
    Boat,
    BoatType,
    BoatUnavailability,
    Booking,
    ClubHours,
    ClubHoursException,
    CoachSlotState,
    Member,
    SlotBoatUsage,
    TimeSlot,
)
from app.services import messages as message_service

SLOT_MINUTES = 120
DEFAULT_HORIZON_DAYS = 7  # 滚动生成未来时间片的默认天数
STATE_AVAILABLE = "available"
STATE_PRESENT_ONLY = "present_only"
STATE_ABSENT = "absent"


# --------------------------------------------------------------------------
# 可预约时间范围
# --------------------------------------------------------------------------
def _duration_minutes(start: dt.time, end: dt.time) -> int:
    start_min = start.hour * 60 + start.minute
    end_min = end.hour * 60 + end.minute
    if end_min <= start_min:
        end_min += 24 * 60
    return end_min - start_min


def validate_window(start: dt.time, end: dt.time) -> None:
    """窗口时长必须是 2 小时的整数倍。"""
    minutes = _duration_minutes(start, end)
    if minutes <= 0 or minutes % SLOT_MINUTES != 0:
        raise AppError("窗口时长必须为 2 小时的整数倍")


_WEEKDAY_CHARS = "一二三四五六日"


def _takeover_message(existing: ClubHours, permanent: bool) -> str:
    """同一星期几、同一开始时间已有窗口时的拒绝理由（permanent：这次要加的是不是长期窗口）。

    一个（星期几, 开始时间）只存一行，长期 / 临时由有没有生效日期决定。以前新加的
    会直接改写旧行的结束时间和生效日期——临时窗口把长期窗口变成临时的，日期范围
    一过那个星期就没有课；反过来长期窗口会清掉临时窗口的生效日期，让它一直生效。
    """
    day = _WEEKDAY_CHARS[existing.weekday % 7]
    span = f"{existing.start_time:%H:%M}–{existing.end_time:%H:%M}"
    if existing.valid_from is None and existing.valid_to is None:
        return (
            f"周{day} 已有长期窗口 {span}，同一开始时间不能再加临时窗口"
            "（会把长期窗口改成临时的，生效日期一过这个星期就没有课了）。"
            "请换一个开始时间，或先删除那条长期窗口。"
        )
    dated = f"周{day} 已有临时窗口 {span}（{existing.valid_from} 至 {existing.valid_to}）"
    if permanent:
        return (
            f"{dated}，同一开始时间不能再加长期窗口（会清掉它的生效日期，变成一直生效）。"
            "请先删除那条临时窗口，或换一个开始时间。"
        )
    return (
        f"{dated}，同一开始时间只能有一条临时窗口。"
        "要改生效日期请先删除再加，或换一个开始时间。"
    )


def set_club_hours(
    db: Session,
    weekday: int,
    start: dt.time,
    end: dt.time,
    enabled: bool = True,
    valid_from: dt.date | None = None,
    valid_to: dt.date | None = None,
) -> ClubHours:
    """新增时间窗口；同一星期几、同一开始时间、同一生效日期的窗口已存在时，改它的结束时间。

    生效日期不同（长期 ↔ 临时，或两段不同的日期）不会被改写，而是报错说明已有哪一条。
    """
    validate_window(start, end)
    if valid_from and valid_to and valid_to < valid_from:
        raise AppError("生效结束日期不能早于开始日期")
    existing = db.scalars(
        select(ClubHours).where(
            ClubHours.weekday == weekday, ClubHours.start_time == start
        )
    ).first()
    if existing:
        same_dates = existing.valid_from == valid_from and existing.valid_to == valid_to
        if not same_dates:
            raise Conflict(
                _takeover_message(
                    existing, permanent=valid_from is None and valid_to is None
                )
            )
        existing.end_time = end
        existing.enabled = enabled
        db.flush()
        return existing
    row = ClubHours(
        weekday=weekday,
        start_time=start,
        end_time=end,
        enabled=enabled,
        valid_from=valid_from,
        valid_to=valid_to,
    )
    db.add(row)
    db.flush()
    return row


def delete_club_hours(db: Session, window_id: int) -> None:
    row = db.get(ClubHours, window_id)
    if row is None:
        raise NotFound("时间窗口不存在")
    db.delete(row)
    db.flush()


def set_exception(
    db: Session,
    date: dt.date,
    mode: str,
    start: dt.time | None = None,
    end: dt.time | None = None,
) -> ClubHoursException:
    """按日期的例外：closed 关闭当日；extra 加开一个时段。"""
    if mode not in ("closed", "extra"):
        raise AppError("例外类型只能是 closed 或 extra")
    if mode == "extra":
        if start is None or end is None:
            raise AppError("加开时段必须指定起止时间")
        validate_window(start, end)
    row = db.scalars(
        select(ClubHoursException).where(
            ClubHoursException.date == date,
            ClubHoursException.mode == mode,
            ClubHoursException.start_time == start,
        )
    ).first()
    if row:
        row.end_time = end
        db.flush()
        return row
    row = ClubHoursException(date=date, mode=mode, start_time=start, end_time=end)
    db.add(row)
    db.flush()
    return row


def delete_exception(db: Session, exception_id: int) -> None:
    row = db.get(ClubHoursException, exception_id)
    if row is None:
        raise NotFound("例外不存在")
    db.delete(row)
    db.flush()


def windows_for_date(db: Session, date: dt.date) -> list[tuple[dt.time, dt.time]]:
    """某日期实际生效的时间窗口。

    三层配置，重叠时按优先级取：日期例外 > 日期设置 > 星期几设置。
    L1 星期几设置：长期默认窗口（未填生效日期范围）。
    L2 日期设置：带生效日期范围的临时窗口，仅范围内的该星期几生效。
    L3 日期例外：closed 整日关闭（最高优先级）；extra 当日加开窗口。

    低优先级窗口只保留未被高优先级覆盖的剩余段；剩余段不足 2 小时
    或不是 2 小时整数倍时丢弃（切不出合法时间片）。
    """
    exception = db.scalars(
        select(ClubHoursException).where(
            ClubHoursException.date == date, ClubHoursException.mode == "closed"
        )
    ).first()
    if exception is not None:
        return []

    weekday = date.weekday()
    rows = db.scalars(
        select(ClubHours).where(ClubHours.weekday == weekday, ClubHours.enabled.is_(True))
    ).all()
    weekly: list[tuple[dt.time, dt.time]] = []   # L1 长期
    dated: list[tuple[dt.time, dt.time]] = []    # L2 带生效日期范围
    for r in rows:
        in_range = (r.valid_from is None or r.valid_from <= date) and (
            r.valid_to is None or date <= r.valid_to
        )
        if not in_range:
            continue
        target = dated if (
            r.valid_from is not None or r.valid_to is not None
        ) else weekly
        target.append((r.start_time, r.end_time))

    extras_rows = db.scalars(
        select(ClubHoursException).where(
            ClubHoursException.date == date, ClubHoursException.mode == "extra"
        )
    ).all()
    extras = [
        (e.start_time, e.end_time) for e in extras_rows if e.start_time and e.end_time
    ]

    # L3 extra 最高：覆盖 L2 与 L1 的重叠部分
    result = list(extras)
    extra_iv = sorted(_as_minutes(s, e) for s, e in extras)
    mid_effective: list[tuple[dt.time, dt.time]] = []
    for s, e in dated:
        mid_effective.extend(_subtract_window(s, e, extra_iv))
    result.extend(mid_effective)

    # L2 生效后的窗口覆盖 L1 的重叠部分
    mid_iv = sorted(
        extra_iv + [_as_minutes(s, e) for s, e in mid_effective]
    )
    for s, e in weekly:
        result.extend(_subtract_window(s, e, mid_iv))
    return result


def _as_minutes(start: dt.time, end: dt.time) -> tuple[int, int]:
    """转成分钟区间；结束早于开始视为跨午夜。"""
    s = start.hour * 60 + start.minute
    e = end.hour * 60 + end.minute
    if e <= s:
        e += 24 * 60
    return s, e


def _minutes_to_time(m: int) -> dt.time:
    m %= 24 * 60
    return dt.time(m // 60, m % 60)


def _subtract_window(
    start: dt.time, end: dt.time, special_iv: list[tuple[int, int]]
) -> list[tuple[dt.time, dt.time]]:
    """默认窗口减去特别窗口覆盖的部分，返回剩余段（均为 time 元组）。

    剩余段不足 2 小时或不是 2 小时整数倍时丢弃——切不出合法时间片。
    """
    s, e = _as_minutes(start, end)
    raw: list[tuple[int, int]] = []
    cur = s
    for ss, ee in special_iv:
        if ee <= cur or ss >= e:
            continue
        if ss > cur:
            raw.append((cur, ss))
        cur = max(cur, ee)
    if cur < e:
        raw.append((cur, e))
    return [
        (_minutes_to_time(a), _minutes_to_time(b))
        for a, b in raw
        if b > a and (b - a) % SLOT_MINUTES == 0
    ]


# --------------------------------------------------------------------------
# 时间片生成
# --------------------------------------------------------------------------
def _slice_window(start: dt.time, end: dt.time) -> list[tuple[dt.time, dt.time]]:
    slices = []
    cur = start
    while True:
        cur_min = cur.hour * 60 + cur.minute + SLOT_MINUTES
        nxt = dt.time(cur_min // 60 % 24, cur_min % 60)
        slices.append((cur, nxt))
        if (nxt.hour * 60 + nxt.minute) % 1440 == (end.hour * 60 + end.minute) % 1440:
            break
        cur = nxt
    return slices


def generate_upcoming_slots(db: Session, days: int = 14) -> int:
    """滚动生成未来 N 天的时间片，并写入各艇型的库存额度。幂等。"""
    boat_types = db.scalars(select(BoatType)).all()
    created = 0
    today = dt.date.today()
    for offset in range(days):
        date = today + dt.timedelta(days=offset)
        for start, end in windows_for_date(db, date):
            for slot_start, slot_end in _slice_window(start, end):
                existing = db.scalars(
                    select(TimeSlot).where(
                        TimeSlot.date == date, TimeSlot.start_time == slot_start
                    )
                ).first()
                if existing is not None:
                    continue
                slot = TimeSlot(
                    date=date, start_time=slot_start, end_time=slot_end
                )
                db.add(slot)
                db.flush()
                for bt in boat_types:
                    db.add(
                        SlotBoatUsage(
                            time_slot_id=slot.id,
                            boat_type_id=bt.id,
                            used=0,
                            capacity=effective_capacity(db, bt, date),
                        )
                    )
                created += 1
    db.flush()
    return created


def list_slots(db: Session, date: dt.date) -> list[TimeSlot]:
    return db.scalars(
        select(TimeSlot).where(TimeSlot.date == date).order_by(TimeSlot.start_time)
    ).all()


def list_slots_between(
    db: Session, start: dt.date, end: dt.date
) -> list[TimeSlot]:
    """某日期范围（闭区间）内的时间片，按日期 + 开始时间排序。"""
    return db.scalars(
        select(TimeSlot)
        .where(TimeSlot.date >= start, TimeSlot.date <= end)
        .order_by(TimeSlot.date, TimeSlot.start_time)
    ).all()


def get_slot(db: Session, slot_id: int) -> TimeSlot:
    slot = db.get(TimeSlot, slot_id)
    if slot is None:
        raise NotFound("时间片不存在")
    return slot


# --------------------------------------------------------------------------
# 艇台账与库存
# --------------------------------------------------------------------------
def recalc_boat_type_capacity(db: Session, boat_type_id: int) -> int:
    """由逐条艇台账重算某艇型的库存条数（在册可用艇数）。

    capacity 是派生值：唯一合法的写入点。新增/修改艇台账后调用。
    """
    boat_type = db.get(BoatType, boat_type_id)
    if boat_type is None:
        raise NotFound("艇型不存在")
    count = db.scalar(
        select(func.count(Boat.id)).where(
            Boat.boat_type_id == boat_type_id, Boat.status == "in_service"
        )
    )
    boat_type.capacity = count or 0
    db.flush()
    return boat_type.capacity


def create_boat(
    db: Session, code: str, boat_type_id: int, note: str | None = None
) -> Boat:
    """新增一条艇台账，并重算该艇型库存。"""
    code = (code or "").strip()
    if not code:
        raise Conflict("艇编号不能为空")
    boat_type = db.get(BoatType, boat_type_id)
    if boat_type is None:
        raise NotFound("艇型不存在")
    if db.scalar(select(Boat.id).where(Boat.code == code)):
        raise Conflict(f"艇编号 {code} 已存在")
    boat = Boat(code=code, boat_type_id=boat_type_id, status="in_service", note=note)
    db.add(boat)
    db.flush()
    recalc_boat_type_capacity(db, boat_type_id)
    refresh_future_usage_capacity(db, [boat_type_id])
    return boat


def update_boat(
    db: Session,
    boat_id: int,
    code: str,
    boat_type_id: int,
    note: str | None = None,
    status: str | None = None,
) -> Boat:
    """编辑艇台账（编号/艇型/备注/状态），艇型或状态变更时重算艇型库存。"""
    boat = db.get(Boat, boat_id)
    if boat is None:
        raise NotFound("艇不存在")
    code = (code or "").strip()
    if not code:
        raise Conflict("艇编号不能为空")
    dup = db.scalar(select(Boat.id).where(Boat.code == code, Boat.id != boat_id))
    if dup:
        raise Conflict(f"艇编号 {code} 已存在")
    boat_type = db.get(BoatType, boat_type_id)
    if boat_type is None:
        raise NotFound("艇型不存在")
    if status is not None and status not in ("in_service", "retired"):
        raise Conflict("艇状态只能是 可用 或 停用")
    old_type_id = boat.boat_type_id
    boat.code = code
    boat.boat_type_id = boat_type_id
    boat.note = note
    if status is not None:
        boat.status = status
    db.flush()
    recalc_boat_type_capacity(db, boat_type_id)
    type_ids = [boat_type_id]
    if old_type_id != boat_type_id:
        recalc_boat_type_capacity(db, old_type_id)
        type_ids.append(old_type_id)
    refresh_future_usage_capacity(db, type_ids)
    return boat


def delete_boat(db: Session, boat_id: int) -> None:
    """删除艇台账，并重算该艇型库存。

    有进行中预约（boat_id 仍占用）的艇不允许删除；历史已取消预约
    通过 cancelled_boat_id 留档，不依赖本行。
    """
    boat = db.get(Boat, boat_id)
    if boat is None:
        raise NotFound("艇不存在")
    used = db.scalar(
        select(func.count(Booking.id)).where(
            Booking.boat_id == boat_id, Booking.status != "cancelled"
        )
    )
    if used:
        raise Conflict("该艇有进行中的预约，请先取消或改派后再删除")
    for u in db.scalars(
        select(BoatUnavailability).where(BoatUnavailability.boat_id == boat_id)
    ).all():
        db.delete(u)
    db.delete(boat)
    db.flush()
    recalc_boat_type_capacity(db, boat.boat_type_id)
    refresh_future_usage_capacity(db, [boat.boat_type_id])


def refresh_future_usage_capacity(
    db: Session, boat_type_ids: list[int] | tuple[int, ...] | None = None
) -> None:
    """艇台账变化后：重算今日及未来时段的 usage 容量。

    库存行容量在时间片生成时快照，艇池（新增/退役/改型/不可用）变化后
    若不刷新，存量时段会沿用旧容量——出现「新艇座位凭空消失」式的库存失真。
    boat_type_ids 缺省刷新全部艇型；已过时段保留原值（历史不受影响）。
    """
    today = dt.date.today()
    slots = db.scalars(
        select(TimeSlot).where(TimeSlot.date >= today).order_by(TimeSlot.date)
    ).all()
    if boat_type_ids is None:
        types = db.scalars(select(BoatType)).all()
    else:
        types = (
            db.scalars(select(BoatType).where(BoatType.id.in_(boat_type_ids))).all()
            if boat_type_ids
            else []
        )
    for slot in slots:
        for bt in types:
            usage = db.scalars(
                select(SlotBoatUsage).where(
                    SlotBoatUsage.time_slot_id == slot.id,
                    SlotBoatUsage.boat_type_id == bt.id,
                )
            ).first()
            cap = effective_capacity(db, bt, slot.date)
            if usage is None:
                db.add(
                    SlotBoatUsage(
                        time_slot_id=slot.id,
                        boat_type_id=bt.id,
                        used=0,
                        capacity=cap,
                    )
                )
            else:
                usage.capacity = cap
    db.flush()


def effective_capacity(db: Session, boat_type: BoatType, date: dt.date) -> int:
    """某日期某艇型的有效容量（座位数）：可用艇数 × 座位数，减当日不可用艇的座位。"""
    unusable = db.scalars(
        select(BoatUnavailability)
        .join(Boat, Boat.id == BoatUnavailability.boat_id)
        .where(
            Boat.boat_type_id == boat_type.id,
            Boat.status == "in_service",
            BoatUnavailability.date == date,
        )
    ).all()
    return max(0, (boat_type.capacity - len(unusable)) * boat_type.seat_count)


def refresh_usage_capacity(db: Session, slot: TimeSlot) -> None:
    """时间片生成后或艇台账变化后，刷新各艇型在该时间片的容量。"""
    for bt in db.scalars(select(BoatType)).all():
        usage = db.scalars(
            select(SlotBoatUsage).where(
                SlotBoatUsage.time_slot_id == slot.id,
                SlotBoatUsage.boat_type_id == bt.id,
            )
        ).first()
        cap = effective_capacity(db, bt, slot.date)
        if usage is None:
            db.add(
                SlotBoatUsage(
                    time_slot_id=slot.id,
                    boat_type_id=bt.id,
                    used=0,
                    capacity=cap,
                )
            )
        else:
            usage.capacity = cap
    db.flush()


def refresh_day_capacity(db: Session, date: dt.date) -> None:
    """某天有艇被设为不可用 / 恢复可用后：重算当天各时间片的艇型容量。"""
    for slot in list_slots(db, date):
        refresh_usage_capacity(db, slot)


def set_boat_unavailable(
    db: Session, boat_id: int, date: dt.date, reason: str | None = None
) -> BoatUnavailability:
    boat = db.get(Boat, boat_id)
    if boat is None:
        raise NotFound("艇不存在")
    row = db.scalars(
        select(BoatUnavailability).where(
            BoatUnavailability.boat_id == boat_id, BoatUnavailability.date == date
        )
    ).first()
    if row:
        row.reason = reason
        db.flush()
        return row
    row = BoatUnavailability(boat_id=boat_id, date=date, reason=reason)
    db.add(row)
    db.flush()
    return row


def clear_boat_unavailable(db: Session, boat_id: int, date: dt.date) -> None:
    row = db.scalars(
        select(BoatUnavailability).where(
            BoatUnavailability.boat_id == boat_id, BoatUnavailability.date == date
        )
    ).first()
    if row:
        db.delete(row)
        db.flush()


# --------------------------------------------------------------------------
# 教练私教时段与在场状态
# --------------------------------------------------------------------------
def coach_state(db: Session, coach_id: int, slot_id: int) -> str:
    """有效状态：默认 available，只存例外。"""
    row = db.scalars(
        select(CoachSlotState).where(
            CoachSlotState.coach_id == coach_id, CoachSlotState.time_slot_id == slot_id
        )
    ).first()
    return row.state if row else STATE_AVAILABLE


def set_coach_state(
    db: Session,
    coach_id: int,
    slot_id: int,
    state: str,
    source: str = "coach",
) -> CoachSlotState:
    if state not in (STATE_AVAILABLE, STATE_PRESENT_ONLY, STATE_ABSENT):
        raise Conflict(f"未知状态：{state}")
    row = db.scalars(
        select(CoachSlotState).where(
            CoachSlotState.coach_id == coach_id, CoachSlotState.time_slot_id == slot_id
        )
    ).first()
    if row:
        row.state = state
        row.source = source
        db.flush()
        return row
    row = CoachSlotState(
        coach_id=coach_id, time_slot_id=slot_id, state=state, source=source
    )
    db.add(row)
    db.flush()
    return row


def coaches_available_for_slot(db: Session, slot_id: int) -> list[Member]:
    """该时间片可约的教练（状态 available 且不是 absent）。"""
    coaches = db.scalars(
        select(Member).where(Member.role_bits.bitwise_and(ROLE_COACH) != 0)
    ).all()
    return [c for c in coaches if coach_state(db, c.id, slot_id) == STATE_AVAILABLE]


def coaches_present_for_slot(db: Session, slot_id: int) -> list[Member]:
    """该时间片在场的教练（可执行点名）。"""
    coaches = db.scalars(
        select(Member).where(Member.role_bits.bitwise_and(ROLE_COACH) != 0)
    ).all()
    return [c for c in coaches if coach_state(db, c.id, slot_id) != STATE_ABSENT]


def admin_set_coach_state(
    db: Session, coach_id: int, slot_id: int, state: str
) -> dict:
    """管理端设置教练某时间片的状态。

    设为不在场时与教练自己关档同一条路径：已有私教预约会被级联取消、
    释放艇位并邀请会员改约（规格 4.7），不能只改状态位留下悬空的预约。
    """
    if state == STATE_ABSENT:
        return close_coach_slot(db, coach_id, slot_id, source="admin")
    set_coach_state(db, coach_id, slot_id, state, source="admin")
    return {"cancelled_count": 0, "affected_members": 0}


def bulk_set_presence(
    db: Session, date: dt.date, coach_ids: list[int], present: bool
) -> int:
    """按日期批量设置在场：present=False 记为不在场（含级联取消私教）。"""
    slots = list_slots(db, date)
    count = 0
    for coach_id in coach_ids:
        for slot in slots:
            admin_set_coach_state(
                db,
                coach_id,
                slot.id,
                STATE_AVAILABLE if present else STATE_ABSENT,
            )
            count += 1
    return count


def close_coach_slot(
    db: Session, coach_id: int, slot_id: int, source: str = "coach"
) -> dict:
    """教练关闭自己的私教时段。

    级联取消该时段上该教练的全部私教预约、释放艇位，并生成改约邀请。
    会员的改约不受最小提前时长限制。
    """
    from app.services.booking import release_boat_slot

    slot = get_slot(db, slot_id)
    bookings = db.scalars(
        select(Booking).where(
            Booking.time_slot_id == slot_id,
            Booking.coach_id == coach_id,
            Booking.status == "booked",
        )
    ).all()

    affected: dict[int, list[str]] = {}
    for b in bookings:
        member_id = b.actual_user_id or b.booked_by_user_id
        affected.setdefault(member_id, []).append(slot_text(slot))
        b.status = "cancelled"
        b.cancelled_user_id = b.actual_user_id
        b.cancelled_boat_id = b.boat_id
        b.actual_user_id = None
        b.boat_id = None  # 释放艇位
        b.cancel_reason = "教练关闭时段"
        release_boat_slot(db, b)

    for member_id, slots in affected.items():
        message_service.create_system_message(
            db,
            member_id,
            message_service.RESCHEDULE_OFFER,
            "教练关闭了时段，请改约",
            f"教练关闭了 {('、'.join(slots))} 的私教安排，你的预约已取消，请改约到其他时间。"
            "本次改约不受提前预约时长限制。",
            ref_id=slot_id,
        )

    set_coach_state(db, coach_id, slot_id, STATE_ABSENT, source=source)
    db.flush()
    return {"cancelled_count": len(bookings), "affected_members": len(affected)}


def slot_text(slot: TimeSlot) -> str:
    return (
        f"{slot.date.isoformat()} "
        f"{slot.start_time.strftime('%H:%M')}-{slot.end_time.strftime('%H:%M')}"
    )
