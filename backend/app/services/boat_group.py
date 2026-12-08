"""时段×艇的组预约状态与艇长权限。

训练属性（自由/私教）、教练、教练位号归属到（时段×艇），由本模块统一管理：

- 确立：该艇该时段第一条预约成立时按其形式确立组状态
- 固化：任一成员（含艇长）仅取消自己时不改变属性/教练，只减余位
- 清空：该艇该时段活跃预约归零时惰性清除组状态并释放教练
- 艇长：不落库，由该艇该时段最早的有效预约派生；取消后自动移交下一早
- 整组操作（转化/改期/改艇）仅艇长可发起

并发约定：与 booking 服务一致，依赖 slot_boat_usage 行锁与唯一索引兜底；
组状态表的唯一约束 (time_slot_id, boat_id) 用 SAVEPOINT 包住处理并发确立。
"""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.errors import Conflict, NotFound
from app.models import Boat, BoatType, BoatUnavailability, Booking, Member, SlotBoatState
from app.models.scheduling import SlotBoatUsage, TimeSlot

# 与 booking.py 的状态常量保持一致（复制以避免循环导入）
_ACTIVE = ("booked", "attended", "absent", "adjusted")

POSITION_FOLLOW = "follow"
NATURE_FREE = "free"
NATURE_PRIVATE = "private"


# ---------------------------------------------------------------------------
# 基础查询
# ---------------------------------------------------------------------------
def active_members(
    db: Session, slot_id: int, boat_id: int, exclude_booking_id: int | None = None
) -> list[Booking]:
    """该艇该时段的全部有效预约（按预约创建先后排序，最早即艇长）。"""
    stmt = (
        select(Booking)
        .where(
            Booking.time_slot_id == slot_id,
            Booking.boat_id == boat_id,
            Booking.status.in_(_ACTIVE),
            Booking.seat_no.is_not(None),
        )
        .order_by(Booking.id)
    )
    if exclude_booking_id:
        stmt = stmt.where(Booking.id != exclude_booking_id)
    return list(db.scalars(stmt).all())


def get_state(db: Session, slot_id: int, boat_id: int) -> SlotBoatState | None:
    return db.scalars(
        select(SlotBoatState).where(
            SlotBoatState.time_slot_id == slot_id, SlotBoatState.boat_id == boat_id
        )
    ).first()


def cleanup_if_empty(db: Session, slot_id: int, boat_id: int) -> None:
    """惰性清空：活跃预约归零时删除组状态（属性与教练随之释放）。"""
    state = get_state(db, slot_id, boat_id)
    if state is not None and not active_members(db, slot_id, boat_id):
        db.delete(state)
        db.flush()


def cleanup_for_booking(db: Session, booking: Booking) -> None:
    """取消/改约后调用：若原艇归零则清空组状态。"""
    if booking.boat_id is not None:
        cleanup_if_empty(db, booking.time_slot_id, booking.boat_id)


def captain_booking(
    db: Session, slot_id: int, boat_id: int, exclude_booking_id: int | None = None
) -> Booking | None:
    """艇长 = 最早的有效预约；排除指定预约（用于取消后移交）。"""
    members = active_members(db, slot_id, boat_id, exclude_booking_id)
    return members[0] if members else None


def is_captain(db: Session, booking: Booking) -> bool:
    if booking.boat_id is None or booking.seat_no is None:
        return False
    cap = captain_booking(db, booking.time_slot_id, booking.boat_id)
    return cap is not None and cap.id == booking.id


def group_nature(db: Session, slot_id: int, boat_id: int) -> str | None:
    """组属性：有状态取状态；无状态按艇长预约形式派生；无人则 None（未认领）。"""
    state = get_state(db, slot_id, boat_id)
    if state is not None:
        return state.nature
    cap = captain_booking(db, slot_id, boat_id)
    if cap is None:
        return None
    return NATURE_PRIVATE if cap.coach_id is not None else NATURE_FREE


def group_info(db: Session, slot_id: int, boat_id: int) -> dict:
    """组状态快照：属性/教练/位号/艇长/成员/占用座位数。"""
    cleanup_if_empty(db, slot_id, boat_id)
    state = get_state(db, slot_id, boat_id)
    members = active_members(db, slot_id, boat_id)
    nature = state.nature if state else (
        (NATURE_PRIVATE if members[0].coach_id else NATURE_FREE) if members else None
    )
    coach_id = state.coach_id if state else (
        members[0].coach_id if members and members[0].coach_id else None
    )
    position = state.coach_position if state else None
    seats = len(members)
    if (
        nature == NATURE_PRIVATE
        and position not in (None, POSITION_FOLLOW)
        # 教练兼本艇成员时同一座位，不重复计数
        and coach_id not in {m.actual_user_id for m in members}
    ):
        seats += 1
    return {
        "nature": nature,
        "coach_id": coach_id,
        "coach_position": position,
        "captain": members[0] if members else None,
        "members": members,
        "seats_used": seats,
    }


def resync_usage(db: Session, slot_id: int, boat_type_id: int) -> None:
    """把 used 重算为该（时段, 艇型）的推导占用：成员数 + 非成员教练占座。

    独立短事务：先提交本次变更，再锁 usage 行（当前读）后按最新数据推导
    写回——与并发提交的条件更新互斥，杜绝快照导致的重算覆盖。
    """
    db.commit()
    row = db.scalars(
        select(SlotBoatUsage)
        .where(
            SlotBoatUsage.time_slot_id == slot_id,
            SlotBoatUsage.boat_type_id == boat_type_id,
        )
        .with_for_update()
    ).first()
    if row is None:
        return
    boats = db.scalars(
        select(Boat).where(
            Boat.boat_type_id == boat_type_id,
            Boat.status == "in_service",
        )
    ).all()
    expected = 0
    for boat in boats:
        expected += seats_used(db, slot_id, boat.id)
    row.used = expected
    db.commit()


def seats_used(db: Session, slot_id: int, boat_id: int) -> int:
    return group_info(db, slot_id, boat_id)["seats_used"]


def group_scope(db: Session, slot_id: int, boat_id: int) -> str:
    """取消/修改截止所用的策略 scope：按艇属性（私教 24h / 自由 4h）。"""
    return NATURE_PRIVATE if group_nature(db, slot_id, boat_id) == NATURE_PRIVATE else "free"


def coach_boat_conflict(
    db: Session, slot_id: int, coach_id: int, exclude_boat_id: int | None = None
) -> bool:
    """一教练一时段只能带一条艇：组状态表 + 活跃预约双重检查。"""
    stmt = select(SlotBoatState.id).where(
        SlotBoatState.time_slot_id == slot_id, SlotBoatState.coach_id == coach_id
    )
    qb = select(Booking.id).where(
        Booking.time_slot_id == slot_id,
        Booking.coach_id == coach_id,
        Booking.status.in_(_ACTIVE),
    )
    if exclude_boat_id is not None:
        stmt = stmt.where(SlotBoatState.boat_id != exclude_boat_id)
        qb = qb.where(Booking.boat_id != exclude_boat_id)
    return db.scalar(stmt) is not None or db.scalar(qb) is not None


def seat_occupied(db: Session, slot_id: int, boat_id: int, seat_no: int) -> bool:
    return (
        db.scalar(
            select(Booking.id).where(
                Booking.time_slot_id == slot_id,
                Booking.boat_id == boat_id,
                Booking.seat_no == seat_no,
                Booking.status.in_(_ACTIVE),
            )
        )
        is not None
    )


def free_seats(db: Session, slot_id: int, boat_id: int, seat_count: int) -> list[int]:
    """该艇当前空座列表（座位图数据源）。"""
    taken = {
        b.seat_no
        for b in active_members(db, slot_id, boat_id)
        if b.seat_no is not None
    }
    state = get_state(db, slot_id, boat_id)
    if state is not None and state.nature == NATURE_PRIVATE and state.coach_position not in (
        None,
        POSITION_FOLLOW,
    ):
        try:
            taken.add(int(state.coach_position))
        except (TypeError, ValueError):
            pass
    return [s for s in range(1, seat_count + 1) if s not in taken]


# ---------------------------------------------------------------------------
# 状态确立与校验（供 booking 服务在预约落库时调用）
# ---------------------------------------------------------------------------
def establish_state(
    db: Session,
    *,
    slot_id: int,
    boat_id: int,
    nature: str,
    coach_id: int | None,
    coach_position: str | None,
) -> SlotBoatState:
    """第一条预约落艇时确立组状态；已有状态时校验兼容性。

    - 自由艇：新预约只能是自由（非艇长不可改变艇的形式）
    - 私教艇：新预约必须是私教且沿用绑定教练
    """
    existing = get_state(db, slot_id, boat_id)
    if existing is None:
        members = active_members(db, slot_id, boat_id)
        if members:
            # 已被认领但尚无状态行（存量数据）：按艇长预约的派生属性
            # 校验并物化状态行，后续预约都基于该状态
            cap = members[0]
            derived = NATURE_PRIVATE if cap.coach_id is not None else NATURE_FREE
            _check_compat(derived, cap.coach_id, nature, coach_id)
            existing = SlotBoatState(
                time_slot_id=slot_id,
                boat_id=boat_id,
                nature=derived,
                coach_id=cap.coach_id if derived == NATURE_PRIVATE else None,
                # 带入的教练位号（如迁移拖拽分配）优先，缺省跟船
                coach_position=(
                    (coach_position or POSITION_FOLLOW)
                    if derived == NATURE_PRIVATE
                    else None
                ),
            )
            db.add(existing)
            db.flush()
            return existing
        # 真正的空艇首约。并发首约同一空艇时唯一索引兜底：
        # REPEATABLE READ 下保存点重读看不到对方未提交行，
        # 冲突异常交给调用方按约束名处理（重试或友好提示）
        existing = SlotBoatState(
            time_slot_id=slot_id,
            boat_id=boat_id,
            nature=nature,
            coach_id=coach_id,
            coach_position=coach_position,
        )
        db.add(existing)
        db.flush()
        return existing

    _check_compat(existing.nature, existing.coach_id, nature, coach_id)
    return existing


def _check_compat(
    group_nature_: str, group_coach_id: int | None, nature: str, coach_id: int | None
) -> None:
    """新预约与组属性的兼容校验：非艇长沿属性（转化仅艇长可发起）。"""
    if group_nature_ == NATURE_PRIVATE:
        if nature != NATURE_PRIVATE or coach_id != group_coach_id:
            raise Conflict("该艇是私教课用艇，仅能以私教课加入并沿用绑定教练")
    else:
        if nature != NATURE_FREE:
            raise Conflict("该艇是自由训练用艇，仅艇长可将其转为私教课")


# ---------------------------------------------------------------------------
# 组消息
# ---------------------------------------------------------------------------
def _slot_label(slot: TimeSlot) -> str:
    return f"{slot.date.isoformat()} {slot.start_time.strftime('%H:%M')}"


def _boat_code(db: Session, boat_id: int) -> str:
    boat = db.get(Boat, boat_id)
    return boat.code if boat else ""


def _coach_label(db: Session, coach_id: int | None) -> str:
    if coach_id is None:
        return ""
    coach = db.get(Member, coach_id)
    return (coach.nickname or coach.name) if coach else ""


def _notify_members(
    db: Session,
    members: list[Booking],
    *,
    except_member_id: int | None,
    type_: str,
    title: str,
    body_of,  # Callable[[Booking], str]
) -> None:
    """对组内成员逐人发消息（跳过操作者自己）。"""
    from app.services import messages as message_service

    for m in members:
        mid = m.actual_user_id or m.booked_by_user_id
        if mid is None or mid == except_member_id:
            continue
        message_service.create_system_message(
            db, mid, type_, title, body_of(m), ref_id=m.id
        )


# ---------------------------------------------------------------------------
# 形式转化（仅艇长；双向整组生效）
# ---------------------------------------------------------------------------
def coach_is_boat_member(
    db: Session, slot_id: int, coach_id: int, boat_id: int | None
) -> bool:
    """候选教练是否已是该艇该时段的成员（同一人不能兼任本艇成员与教练）。"""
    if boat_id is None:
        return False
    row = db.scalars(
        select(Booking.id).where(
            Booking.time_slot_id == slot_id,
            Booking.boat_id == boat_id,
            Booking.actual_user_id == coach_id,
            Booking.status.in_(_ACTIVE),
        )
    ).first()
    return row is not None


def change_coach(db: Session, booking: Booking, coach_id: int) -> None:
    """艇长更换本艇教练（私教组；整组生效：状态行 + 全组预约）。

    教练位号保持不变：位号是座位编号时新教练占同一座位，跟船仍跟船。
    """
    coach = db.get(Member, coach_id)
    if coach is None or not coach.is_coach:
        raise NotFound("教练不存在")
    if coach_boat_conflict(
        db, booking.time_slot_id, coach_id, exclude_boat_id=booking.boat_id
    ):
        raise Conflict("该教练在此时段已带另一条艇，请选择其他教练或时段")
    if coach_is_boat_member(db, booking.time_slot_id, coach_id, booking.boat_id):
        raise Conflict("教练不能选择本艇的成员")
    state = get_state(db, booking.time_slot_id, booking.boat_id)
    if state is None or state.nature != NATURE_PRIVATE:
        raise Conflict("该艇不是私教课用艇，无需更换教练")
    state.coach_id = coach_id
    for m in active_members(db, booking.time_slot_id, booking.boat_id):
        m.coach_id = coach_id
    db.flush()
    resync_usage(db, booking.time_slot_id, booking.boat_type_id)


def convert_nature(
    db: Session,
    actor: Booking,
    *,
    nature: str,
    coach_id: int | None = None,
    coach_position: str | None = None,
) -> dict:
    """艇长把整艇的训练形式在自由/私教之间切换。

    - 自由→私教：需提供教练与教练位号（座位编号须为空座，或 follow）
    - 私教→自由：整组回到自由训练，教练释放，各成员 coach_id 置空
    """
    from app.services import messages as message_service

    if not is_captain(db, actor):
        raise Conflict("只有艇长可以改变本艇的训练形式")
    slot = db.get(TimeSlot, actor.time_slot_id)
    if slot is None:
        raise NotFound("时间片不存在")
    boat_type = db.get(BoatType, actor.boat_type_id)
    current = group_nature(db, actor.time_slot_id, actor.boat_id)
    if current == nature:
        raise Conflict("本艇已是该训练形式")

    members = active_members(db, actor.time_slot_id, actor.boat_id)
    coach_name = ""

    if nature == NATURE_PRIVATE:
        coach = db.get(Member, coach_id) if coach_id else None
        if coach is None or not coach.is_coach:
            raise NotFound("教练不存在")
        coach_name = coach.nickname or coach.name
        if coach_boat_conflict(db, actor.time_slot_id, coach_id, actor.boat_id):
            raise Conflict("该教练在此时段已带另一条艇")
        if coach_position in (None, ""):
            raise Conflict("请选择教练位号（座位编号或跟船）")
        if coach_position != POSITION_FOLLOW:
            try:
                pos = int(coach_position)
            except ValueError as exc:
                raise Conflict("教练位号不合法") from exc
            if pos < 1 or pos > boat_type.seat_count:
                raise Conflict("教练位号超出该艇座位数")
            if seat_occupied(db, actor.time_slot_id, actor.boat_id, pos):
                raise Conflict("该座位已被成员占用，教练位号请选空座")
        # 外部教练上船会多占 1 个座位单位：先做容量校验（拒绝时状态不变），
        # 实际计数由末尾 resync_usage 统一重算
        if (
            coach_position not in (None, "", POSITION_FOLLOW)
            and coach_id not in {m.actual_user_id for m in members}
        ):
            result = db.execute(
                update(SlotBoatUsage)
                .where(
                    SlotBoatUsage.time_slot_id == actor.time_slot_id,
                    SlotBoatUsage.boat_type_id == actor.boat_type_id,
                    SlotBoatUsage.used + 1 <= SlotBoatUsage.capacity,
                )
                .values(used=SlotBoatUsage.used + 1)
            )
            db.flush()
            if result.rowcount != 1:
                raise Conflict("该艇型余位不足，无法为教练占用座位")
        # 整组转为私教：所有成员预约挂同一教练（座位不变）
        for m in members:
            m.coach_id = coach_id
        state = get_state(db, actor.time_slot_id, actor.boat_id)
        if state is None:
            state = SlotBoatState(
                time_slot_id=actor.time_slot_id,
                boat_id=actor.boat_id,
                nature=NATURE_PRIVATE,
                coach_id=coach_id,
                coach_position=str(coach_position),
            )
            db.add(state)
        else:
            state.nature = NATURE_PRIVATE
            state.coach_id = coach_id
            state.coach_position = str(coach_position)
        label = _slot_label(slot)
        boat_code = _boat_code(db, actor.boat_id)
        _notify_members(
            db,
            members,
            except_member_id=actor.actual_user_id or actor.booked_by_user_id,
            type_=message_service.BOOKING_CONVERTED,
            title="你的预约已变更",
            body_of=lambda m: (
                f"您的预约已变更为私教课（教练：{coach_name}），{label} {boat_code}"
            ),
        )
    else:
        # 私教→自由：整组回自由训练，教练释放
        state = get_state(db, actor.time_slot_id, actor.boat_id)
        if state is not None:
            state.nature = NATURE_FREE
            state.coach_id = None
            state.coach_position = None
        for m in members:
            m.coach_id = None
        label = _slot_label(slot)
        boat_code = _boat_code(db, actor.boat_id)
        _notify_members(
            db,
            members,
            except_member_id=actor.actual_user_id or actor.booked_by_user_id,
            type_=message_service.BOOKING_CONVERTED,
            title="你的预约已变更",
            body_of=lambda m: f"您的预约已恢复为自由训练，{label} {boat_code}",
        )

    db.flush()
    resync_usage(db, actor.time_slot_id, actor.boat_type_id)
    return {"booking_id": actor.id, "nature": nature}


def move_selected_members(
    db: Session,
    actor: Booking,
    member_booking_ids: list[int],
    *,
    to_slot_id: int,
    to_boat_id: int,
    to_boat_type_id: int | None = None,
    seat_no: int | None = None,
    member_seats: list[tuple[int, int]] | None = None,
    travel_coach: bool = True,
    new_coach_id: int | None = None,
) -> dict:
    """迁移选中的成员（可含自己）到目标艇：座位号保持不变。

    - 发起人须为目标源艇在册成员（艇长勾选子组；非艇长个人迁移只带自己）
    - 被迁成员须同（时段×艇）且在截止内
    - 是否可迁只取决于可用座位数与人数：目标艇（含留守成员占位）容得下全组即可，
      允许拼入已有人的艇；当日不可用的艇拒绝
    - 发起人指定 seat_no 且该座仍空着时优先落选座，否则按保持/自动分配
    - 加入已有组沿用其属性与教练（自由艇清教练、私教艇并入组教练）；
      空艇则教练身份随行，组状态按派生规则惰性确立
    - 源艇归零时组状态清理；被迁的其他成员收到变更通知
    """
    to_slot = db.get(TimeSlot, to_slot_id)
    if to_slot is None:
        raise NotFound("目标时间片不存在")
    to_boat = db.get(Boat, to_boat_id)
    if to_boat is None or to_boat.status != "in_service":
        raise NotFound("目标艇不存在或已停用")
    to_type = db.get(BoatType, to_boat_type_id or to_boat.boat_type_id)
    if to_type is None or to_boat.boat_type_id != to_type.id:
        raise Conflict("目标艇与所选艇型不一致")

    members = active_members(db, actor.time_slot_id, actor.boat_id)
    by_id = {m.id: m for m in members}
    if not by_id.get(actor.id):
        raise Conflict("只有艇长可以发起成员迁移")

    # 发起人可不在迁移名单（不随迁：其预约留守原艇，只迁勾选的成员）
    ids = set(member_booking_ids)
    moving = []
    for mid in ids:
        m = by_id.get(mid)
        if m is None:
            raise Conflict("存在不属于本艇的成员预约")
        # 截止校验：与该成员本人取消一致（按艇属性）
        mm = db.get(Member, m.actual_user_id) if m.actual_user_id else None
        if mm is not None:
            from app.services.booking import can_member_cancel

            ok, hint = can_member_cancel(db, m, mm)
            if not ok:
                raise Conflict(f"{m.actual_name}：{hint}")
        moving.append(m)

    # 是否可迁只取决于座位：目标艇（含留守成员占位）容得下全组即可，
    # 允许拼入已有人的艇（与正常预约「拼艇」语义一致）
    target_members = active_members(db, to_slot_id, to_boat_id)
    target_state = get_state(db, to_slot_id, to_boat_id)
    if db.scalars(
        select(BoatUnavailability).where(
            BoatUnavailability.boat_id == to_boat_id,
            BoatUnavailability.date == to_slot.date,
        )
    ).first():
        raise Conflict("目标艇在目标日期不可用")

    # 座位保持：保留座位号；超出目标艇座位数或与留守成员撞号者，
    # 分配一个可选座位号（先计算，随迁移一次性落位，避免中间态撞唯一索引）
    # 目标艇留守成员占位；原地调整时迁移成员自己就在目标艇上，须排除
    moving_ids = {m.id for m in moving}
    taken = {
        m.seat_no
        for m in target_members
        if m.seat_no is not None
        and m.seat_no <= to_type.seat_count
        and m.id not in moving_ids
    }
    # 拖拽排座：显式座位指定（booking_id → seat_no），须唯一/合法/不撞留守者
    explicit: dict[int, int] = {}
    if member_seats:
        for bid, sno in member_seats:  # member_seats: [(booking_id, seat_no)]
            if bid not in moving_ids:
                raise Conflict("存在不属于本次迁移的座位指定")
            if not 1 <= sno <= to_type.seat_count:
                raise Conflict("座位号不合法")
            explicit[bid] = sno
        if len(set(explicit.values())) != len(explicit):
            raise Conflict("座位分配重复，请调整后重试")
        if any(sno in taken for sno in explicit.values()):
            raise Conflict("所选座位已被占用，请调整后重试")
    used = set(explicit.values()) | taken
    rest = [m for m in moving if m.id not in explicit]
    overflow = [
        m
        for m in rest
        if (m.seat_no or 0) > to_type.seat_count
        or m.seat_no in taken
        or m.seat_no in set(explicit.values())
    ]
    used |= {m.seat_no for m in rest if m.seat_no is not None}
    free = [n for n in range(1, to_type.seat_count + 1) if n not in used]
    if len(free) < len(overflow):
        raise Conflict("目标艇座位数不足以容纳全组，无法迁移")
    seat_assign = [(m, explicit[m.id]) for m in moving if m.id in explicit]
    seat_assign += list(zip(overflow, free, strict=False))

    # 发起人自选座位：随迁且未显式指定时选中且仍空着则落选座（否则保持/自动分配）
    moving_ids_all = {m.id for m in moving}
    if (
        seat_no is not None
        and actor.id in moving_ids_all
        and actor.id not in explicit
        and 1 <= seat_no <= to_type.seat_count
        and seat_no not in used
    ):
        seat_assign = [
            (m, seat_no if m.id == actor.id else s) for m, s in seat_assign
        ]
        if all(m.id != actor.id for m, _ in seat_assign):
            seat_assign.append((actor, seat_no))

    # 教练随组调整：
    #   显式指定新教练（编辑时教练步骤所选）→ 全组改随新教练，
    #   并校验其在该时段未带其他艇；否则不随迁=脱离原教练；
    #   都未指定时按目标组沿用（与 submit_booking「拼艇」语义一致）
    if new_coach_id is not None:
        if coach_boat_conflict(
            db, to_slot_id, new_coach_id, exclude_boat_id=to_boat_id
        ):
            raise Conflict("该教练在此时段已带另一条艇，请选择其他教练或时段")
        for m in moving:
            m.coach_id = new_coach_id
    elif not travel_coach:
        for m in moving:
            m.coach_id = None

    # 加入已有组沿用其属性与教练（与 submit_booking「拼艇」语义一致）：
    # 自由艇清掉随行教练冗余；私教艇并入组教练
    if target_state is not None and new_coach_id is None:
        new_coach = target_state.coach_id if target_state.nature == "private" else None
        for m in moving:
            m.coach_id = new_coach

    for m in moving:
        if m.actual_user_id is not None:
            dup = db.scalars(
                select(Booking.id).where(
                    Booking.time_slot_id == to_slot_id,
                    Booking.actual_user_id == m.actual_user_id,
                    Booking.status.in_(_ACTIVE),
                    Booking.id != m.id,
                )
            ).first()
            if dup is not None:
                raise Conflict(f"目标时段已有一条约课（成员 {m.actual_name}）")

    # 库存：跨型/跨时段 转移 moving 数（同型同时段净零，直接 resync 校正亦可）
    same_slot_type = to_slot_id == actor.time_slot_id and to_type.id == actor.boat_type_id
    if not same_slot_type:
        from app.services.booking import release_boat_slot_by_type

        release_boat_slot_by_type(
            db, actor.time_slot_id, actor.boat_type_id, len(moving)
        )
        result = db.execute(
            update(SlotBoatUsage)
            .where(
                SlotBoatUsage.time_slot_id == to_slot_id,
                SlotBoatUsage.boat_type_id == to_type.id,
                SlotBoatUsage.used + len(moving) <= SlotBoatUsage.capacity,
            )
            .values(used=SlotBoatUsage.used + len(moving))
        )
        db.flush()
        if result.rowcount != 1:
            raise Conflict("目标艇型余位不足，无法迁移")

    # 执行迁移：时段/艇随迁，座位分配同步落位（同一批 UPDATE，无中间态）
    # 先捕获源艇标识：循环会改写 actor 的时段/艇属性，之后 cleanup/resync
    # 必须作用于源艇（否则源艇组状态成幽灵、源艇型库存不重算）
    source_slot_id = actor.time_slot_id
    source_boat_id = actor.boat_id
    source_type_id = actor.boat_type_id
    in_place = to_slot_id == source_slot_id and to_boat_id == source_boat_id
    moved_others = []
    for m in moving:
        m.time_slot_id = to_slot_id
        m.boat_id = to_boat_id
        m.boat_type_id = to_type.id
        if m.id != actor.id:
            moved_others.append(m)
    # 座位落位：同艇原地换位（互换/循环换）先挂互不冲突的临时座号，
    # 避免 MySQL 逐行更新时撞唯一索引；跨艇迁移无此问题
    changed_seats = [(m, ns) for m, ns in seat_assign if m.seat_no != ns]
    if in_place and changed_seats:
        for i, (m, _ns) in enumerate(changed_seats):
            m.seat_no = 1000 + i
        db.flush()
    for m, ns in changed_seats:
        m.seat_no = ns
    # 源艇归零清理；目标惰性派生
    cleanup_if_empty(db, source_slot_id, source_boat_id)
    db.flush()
    resync_usage(db, source_slot_id, source_type_id)
    resync_usage(db, to_slot_id, to_type.id)

    # 通知被迁的其他成员
    boat_code = _boat_code(db, to_boat_id)
    _notify_members(
        db,
        moved_others,
        except_member_id=None,
        type_="booking_moved",
        title="你的预约已变更",
        body_of=lambda m: f"您的预约已变更：{_slot_label(to_slot)} {boat_code}",
    )
    return {"moved": len(moving), "slot_id": to_slot_id, "boat_id": to_boat_id}


# ---------------------------------------------------------------------------
# 整组迁移（改期/改艇型/改艇号；仅艇长）
# ---------------------------------------------------------------------------
def move_group(
    db: Session,
    actor: Booking,
    *,
    to_slot_id: int,
    to_boat_id: int,
    to_boat_type_id: int | None = None,
) -> dict:
    """把整条艇的成员（含教练位）迁移到目标时段与目标艇。

    座位保持规则：成员沿用原座位号（不重排）；教练位号与成员保留座位
    冲突或超出目标艇座位数时，教练退化为跟船。
    """
    if not is_captain(db, actor):
        raise Conflict("只有艇长可以移动本艇预约")
    db.get(TimeSlot, actor.time_slot_id)  # 原时段存在性由数据保证
    to_slot = db.get(TimeSlot, to_slot_id)
    if to_slot is None:
        raise NotFound("目标时间片不存在")
    to_boat = db.get(Boat, to_boat_id)
    if to_boat is None or to_boat.status != "in_service":
        raise NotFound("目标艇不存在或已停用")
    to_type = db.get(BoatType, to_boat_type_id or to_boat.boat_type_id)
    if to_type is None or to_boat.boat_type_id != to_type.id:
        raise Conflict("目标艇与所选艇型不一致")
    # 迁移可行性只取决于座位号与人数：成员座位号须落在目标艇座位数内
    # （无艇的存量旧式预约 boat_id 为空，不占艇位，不受此限）。
    # 超出者分配可选座位号——先计算，随迁移一次性落位（避免中间态撞唯一索引）
    members = active_members(db, actor.time_slot_id, actor.boat_id)
    used = {m.seat_no for m in members if (m.seat_no or 0) <= to_type.seat_count}
    overflow = [m for m in members if (m.seat_no or 0) > to_type.seat_count]
    free = [n for n in range(1, to_type.seat_count + 1) if n not in used]
    if len(free) < len(overflow):
        raise Conflict("目标艇座位数不足以容纳全组，无法迁移")
    seat_assign = list(zip(overflow, free, strict=False))
    for m, new_seat in zip(overflow, free, strict=False):
        m.seat_no = new_seat
    if not members:
        raise Conflict("本艇没有可迁移的成员")
    from_slot_id = actor.time_slot_id   # 成员迁移会改写 actor，先记原值
    from_type_id = actor.boat_type_id
    state = get_state(db, actor.time_slot_id, actor.boat_id)
    nature = state.nature if state else (
        NATURE_PRIVATE if actor.coach_id else NATURE_FREE
    )
    coach_id = state.coach_id if state else actor.coach_id
    old_position = state.coach_position if state else None

    # 成员不能在目标时段已有预约（先于人/艇占用检查，给出更准确的提示）
    for m in members:
        mid = m.actual_user_id
        if mid is None:
            continue
        dup = db.scalars(
            select(Booking.id).where(
                Booking.time_slot_id == to_slot_id,
                Booking.actual_user_id == mid,
                Booking.status.in_(_ACTIVE),
                Booking.id != m.id,
            )
        ).first()
        if dup is not None:
            raise Conflict(f"该时段已有一条约课（成员 {m.actual_name}），可先取消后再改约")

    # 目标艇必须未被认领（无成员、无状态）
    if active_members(db, to_slot_id, to_boat_id):
        raise Conflict("目标艇已被占用")
    if get_state(db, to_slot_id, to_boat_id) is not None:
        raise Conflict("目标艇已被占用")

    # 目标日期不可用标记
    unavailable = db.scalars(
        select(BoatUnavailability).where(
            BoatUnavailability.boat_id == to_boat_id,
            BoatUnavailability.date == to_slot.date,
        )
    ).first()
    if unavailable is not None:
        raise Conflict("目标艇在目标日期不可用")

    # 成员座位保持不变：沿用原座位号
    member_seats = {m.seat_no for m in members if m.seat_no is not None}
    if any((m.seat_no or 0) > to_type.seat_count for m in members):
        raise Conflict("成员座位号超出目标艇座位数，无法整组迁移")

    # 教练位号映射：与成员保留座位冲突或超出目标艇座位数时改跟船
    new_position = old_position
    if old_position not in (None, POSITION_FOLLOW):
        try:
            p = int(old_position)
        except (TypeError, ValueError):
            p = None
        if p is not None and (p in member_seats or p > to_type.seat_count):
            new_position = POSITION_FOLLOW
    if nature == NATURE_PRIVATE and coach_id is not None:
        if coach_boat_conflict(db, to_slot_id, coach_id, to_boat_id):
            raise Conflict("该教练在目标时段已带另一条艇")

    # 目标容量：全组座位 + 教练占座
    coach_seat = (
        1
        if nature == NATURE_PRIVATE and new_position not in (None, POSITION_FOLLOW)
        else 0
    )
    needed = len(members) + coach_seat
    result = db.execute(
        update(SlotBoatUsage)
        .where(
            SlotBoatUsage.time_slot_id == to_slot_id,
            SlotBoatUsage.boat_type_id == to_type.id,
            SlotBoatUsage.used + needed <= SlotBoatUsage.capacity,
        )
        .values(used=SlotBoatUsage.used + needed)
    )
    db.flush()
    if result.rowcount != 1:
        raise Conflict("目标艇余位不足，请取消后重新预约")

    # 迁移成员：时段/艇迁移，座位分配同步落位（同一批 UPDATE，无中间态）
    for m in members:
        m.time_slot_id = to_slot_id
        m.boat_id = to_boat_id
        m.boat_type_id = to_type.id
    for m, new_seat in seat_assign:
        m.seat_no = new_seat
    # 释放原时段占用（座位数 = 成员数 + 原教练占座）
    from app.services.booking import release_boat_slot_by_type

    old_coach_seat = 1 if (
        old_position not in (None, POSITION_FOLLOW)
    ) else 0
    release_boat_slot_by_type(
        db, from_slot_id, from_type_id, count=len(members) + old_coach_seat
    )

    # 组状态迁移
    if state is not None:
        db.delete(state)
    new_state = SlotBoatState(
        time_slot_id=to_slot_id,
        boat_id=to_boat_id,
        nature=nature,
        coach_id=coach_id if nature == NATURE_PRIVATE else None,
        coach_position=new_position if nature == NATURE_PRIVATE else None,
    )
    db.add(new_state)
    db.flush()

    # 通知其他成员
    boat_code = _boat_code(db, to_boat_id)
    coach_label = _coach_label(db, coach_id) if nature == NATURE_PRIVATE else ""
    suffix = f"（教练：{coach_label}）" if coach_label else ""
    _notify_members(
        db,
        members,
        except_member_id=actor.actual_user_id or actor.booked_by_user_id,
        type_="booking_moved",
        title="你的预约已变更",
        body_of=lambda m: (
            f"您的预约已变更：{_slot_label(to_slot)} {boat_code} {suffix}"
        ),
    )
    resync_usage(db, from_slot_id, from_type_id)
    resync_usage(db, to_slot_id, to_type.id)
    return {"moved": len(members), "slot_id": to_slot_id, "boat_id": to_boat_id}


# ---------------------------------------------------------------------------
# 选艇/选座/船员名单的数据源
# ---------------------------------------------------------------------------
def boats_for_slot(
    db: Session, slot: TimeSlot, boat_type_id: int, member_id: int | None = None
) -> list[dict]:
    """该时段某艇型的可用艇列表：编号、余座、组属性（选艇号步骤数据源）。

    只返回 in_service 且当日无不可用标记的艇；按编号排序。
    """
    unavailable = {
        r.boat_id
        for r in db.scalars(
            select(BoatUnavailability).where(
                BoatUnavailability.date == slot.date
            )
        ).all()
    }
    boats = db.scalars(
        select(Boat)
        .where(
            Boat.boat_type_id == boat_type_id,
            Boat.status == "in_service",
        )
        .order_by(Boat.code)
    ).all()
    items = []
    for boat in boats:
        if boat.id in unavailable:
            continue
        bt = db.get(BoatType, boat.boat_type_id)
        seat_count = bt.seat_count if bt else 1
        cleanup_if_empty(db, slot.id, boat.id)
        used = seats_used(db, slot.id, boat.id)
        state = get_state(db, slot.id, boat.id)
        nature = state.nature if state else (
            "private"
            if any(m.coach_id for m in active_members(db, slot.id, boat.id))
            else ("free" if used else None)
        )
        cap = captain_booking(db, slot.id, boat.id)
        items.append(
            {
                "boat_id": boat.id,
                "code": boat.code,
                "seat_count": seat_count,
                "remaining_seats": max(0, seat_count - used),
                "nature": nature,
                "coach_id": state.coach_id if state else None,
                "coach_position": state.coach_position if state else None,
                "is_me_captain": bool(
                    member_id is not None and cap is not None
                    and cap.actual_user_id == member_id
                ),
            }
        )
    return items


def seat_map(
    db: Session, slot: TimeSlot, boat_id: int, member_id: int | None = None
) -> dict:
    """某艇某时段的座位图（选座位步骤数据源）。

    occupant：成员昵称（代约显示"(代XX)"）；教练座显示"教练：X"。
    """
    boat = db.get(Boat, boat_id)
    if boat is None:
        raise NotFound("艇不存在")
    bt = db.get(BoatType, boat.boat_type_id)
    seat_count = bt.seat_count if bt else 1
    cleanup_if_empty(db, slot.id, boat_id)
    members = active_members(db, slot.id, boat_id)
    state = get_state(db, slot.id, boat_id)

    def who(b: Booking) -> str:
        if b.actual_user_id is not None:
            m = db.get(Member, b.actual_user_id)
            name = (m.nickname or m.name) if m else b.actual_name
        else:
            name = b.actual_name
        if b.is_proxy and b.booked_by_user_id and b.actual_user_id:
            booker = db.get(Member, b.booked_by_user_id)
            if booker is not None:
                name = f"{name}(代{booker.nickname or booker.name})"
        elif b.actual_user_id is None:
            name = f"{name}(代约)"
        return name

    seat_by_no = {b.seat_no: b for b in members if b.seat_no is not None}
    coach_seat = None
    coach_label = ""
    derived_private = state is None and members and members[0].coach_id is not None
    if state is not None and state.nature == NATURE_PRIVATE:
        if state.coach_position not in (None, POSITION_FOLLOW):
            try:
                coach_seat = int(state.coach_position)
            except (TypeError, ValueError):
                coach_seat = None
        if state.coach_id:
            coach = db.get(Member, state.coach_id)
            coach_label = (coach.nickname or coach.name) if coach else ""
    elif derived_private:
        # 存量预约无状态行：按艇长（首条预约）的教练派生，位号默认跟船
        cap = members[0]
        if cap.coach_id:
            coach = db.get(Member, cap.coach_id)
            coach_label = (coach.nickname or coach.name) if coach else ""

    seats = []
    for no in range(1, seat_count + 1):
        if coach_seat == no:
            seats.append(
                {"seat_no": no, "occupied": True, "occupant": f"教练：{coach_label}"}
            )
        elif no in seat_by_no:
            seats.append(
                {"seat_no": no, "occupied": True, "occupant": who(seat_by_no[no])}
            )
        else:
            seats.append({"seat_no": no, "occupied": False, "occupant": None})
    cap = captain_booking(db, slot.id, boat_id)
    derived_coach_id = members[0].coach_id if (
        state is None and members and members[0].coach_id is not None
    ) else None
    return {
        "boat_id": boat_id,
        "boat_code": boat.code,
        "nature": state.nature if state else (
            "private" if any(m.coach_id for m in members) else ("free" if members else None)
        ),
        "coach_id": state.coach_id if state else derived_coach_id,
        "coach_position": state.coach_position if state else (
            "follow" if derived_coach_id else None
        ),
        "is_me_captain": bool(
            member_id is not None and cap is not None
            and cap.actual_user_id == member_id
        ),
        "seats": seats,
    }


def crew_list(
    db: Session, booking: Booking, actor: Member
) -> dict:
    """船员名单（艇长取消弹窗）：成员、是否自己、可否取消与原因。"""
    if booking.boat_id is None:
        raise Conflict("该预约缺少艇信息")
    slot = db.get(TimeSlot, booking.time_slot_id)
    members = active_members(db, booking.time_slot_id, booking.boat_id)
    cap = captain_booking(db, booking.time_slot_id, booking.boat_id)
    boat = db.get(Boat, booking.boat_id)
    bt = db.get(BoatType, boat.boat_type_id) if boat else None
    bt_code = bt.code if bt else None

    def _seat_label(no):
        if no is None:
            return ''
        if bt_code == '8+' and no == 9:
            return '+'
        return str(no)

    items = []
    for m in members:
        mid = m.actual_user_id or m.booked_by_user_id
        name = m.actual_name
        if m.actual_user_id is not None:
            mm = db.get(Member, m.actual_user_id)
            name = (mm.nickname or mm.name) if mm else m.actual_name
        cancellable, hint = (False, "")
        if m.status == "booked" and m.actual_user_id is not None:
            target = db.get(Member, m.actual_user_id)
            if target is not None:
                cancellable, hint = _can_cancel(db, m, target)
        items.append(
            {
                "booking_id": m.id,
                "nickname": name,
                "seat_no": m.seat_no,
                "seat_label": _seat_label(m.seat_no),
                "is_me": mid == actor.id,
                "is_captain": cap is not None and cap.id == m.id,
                "cancellable": cancellable,
                "reason": hint,
                "is_coach": False,
            }
        )
    # 私教组教练随组迁移：作为名单行返回（不可单独取消，仅供展示与随组确认）
    state = get_state(db, booking.time_slot_id, booking.boat_id)
    if state is not None and state.nature == "private" and state.coach_id:
        cm = db.get(Member, state.coach_id)
        pos = state.coach_position
        items.append(
            {
                "booking_id": None,
                "nickname": ((cm.nickname or cm.name) if cm else "教练"),
                "seat_no": None,
                "seat_label": (
                    "F" if pos is None or str(pos) == "follow" else _seat_label(int(pos))
                ),
                "is_me": state.coach_id == actor.id,
                "is_captain": False,
                "is_coach": True,
                "cancellable": True,
                "reason": "",
            }
        )
    return {
        "slot_label": _slot_label(slot),
        "boat_code": _boat_code(db, booking.boat_id),
        "items": items,
    }


def _can_cancel(db: Session, booking: Booking, member: Member) -> tuple[bool, str]:
    """转发到 booking 服务（延迟导入避免循环）。"""
    from app.services.booking import can_member_cancel

    return can_member_cancel(db, booking, member)
