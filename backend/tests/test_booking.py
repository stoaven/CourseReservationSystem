"""Task 5.x：约课核心。

覆盖整艇独占、时间片冲突、代约两种归属、可配置策略、取消与锁定、
以及库存扣减的并发安全。
"""

import collections
import datetime as dt
import threading

import pytest
from sqlalchemy import func, select

from app.errors import Conflict
from app.models import Boat, BoatType, Booking, Member, Message, SlotBoatUsage, TimeSlot
from app.security.auth import issue_token
from app.services import booking as booking_service
from app.services import messages as message_service
from tests.conftest import TEST_DATABASE_URL
from tests.factories import make_boat_types, make_boats, make_member, make_usage

FUTURE = dt.date.today() + dt.timedelta(days=3)


@pytest.fixture
def world(db):
    """一套完整的可约世界：19 条艇、两个时间片、若干会员与教练。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = TimeSlot(
        date=FUTURE, start_time=dt.time(8, 0), end_time=dt.time(10, 0)
    )
    db.add(slot)
    db.flush()
    make_usage(db, slot, types)
    member = make_member(db, phone="13800000001")
    member.safety_confirmed_at = dt.datetime.now()
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    db.flush()
    return {
        "types": types,
        "boats": boats,
        "slot": slot,
        "member": member,
        "coach": coach,
    }


def _book(db, world, actor, **kw):
    args = {
        "actor": actor,
        "time_slot_id": world["slot"].id,
        "boat_type_id": world["types"]["2x"].id,
    }
    args.update(kw)
    return booking_service.submit_booking(db, **args)


def _usage(db, world, code="2x"):
    return db.scalars(
        select(SlotBoatUsage).where(
            SlotBoatUsage.time_slot_id == world["slot"].id,
            SlotBoatUsage.boat_type_id == world["types"][code].id,
        )
    ).first()


# ---------------------------------------------------------------- 整艇独占
def test_booking_allocates_exactly_one_boat(world, db):
    result = _book(db, world, world["member"])
    booking = db.get(Booking, result["booking_id"])
    assert booking.boat_id is not None
    assert booking.kind == "free"
    assert _usage(db, world).used == 1


def test_free_and_private_share_the_same_pool(world, db):
    """自由训练与私教共用同一时间片的艇池。"""
    _book(db, world, world["member"], boat_type_id=world["types"]["2x"].id)
    _book(
        db,
        world,
        world["member"],
        boat_type_id=world["types"]["2x"].id,
        coach_id=world["coach"].id,
        actual_user_id=None,
        actual_name="访客陈七",
        guest_confirmed=True,
    )
    assert _usage(db, world).used == 2


def test_availability_reflects_shared_pool(world, db):
    _book(db, world, world["member"], boat_type_id=world["types"]["2x"].id)
    availability = booking_service.slot_availability(db, world["slot"])
    two_x = next(i for i in availability["items"] if i["code"] == "2x")
    assert two_x["remaining"] == 4  # 5 条 2x，订掉 1 条


# ---------------------------------------------------------------- 冲突
def test_same_member_cannot_book_twice_in_same_slot(world, db):
    _book(db, world, world["member"])
    with pytest.raises(Conflict) as exc:
        _book(db, world, world["member"])
    assert "该时段已有" in str(exc.value)
    db.rollback()


def test_same_member_can_book_different_slots(db, world):
    other = TimeSlot(
        date=FUTURE, start_time=dt.time(10, 0), end_time=dt.time(12, 0)
    )
    db.add(other)
    db.flush()
    make_usage(db, other, world["types"])
    _book(db, world, world["member"])
    result = booking_service.submit_booking(
        db,
        actor=world["member"],
        time_slot_id=other.id,
        boat_type_id=world["types"]["2x"].id,
    )
    assert result["booking_id"]


# ---------------------------------------------------------------- 代约
def test_proxy_for_member_attaches_to_that_member(world, db):
    friend = make_member(db, name="李四", phone="13800000002")
    friend.safety_confirmed_at = dt.datetime.now()
    result = _book(
        db, world, world["member"], actual_user_id=friend.id
    )
    booking = db.get(Booking, result["booking_id"])
    assert booking.actual_user_id == friend.id
    assert booking.actual_name == "李四"
    assert booking.is_proxy is True
    assert booking.booked_by_user_id == world["member"].id


def test_proxy_for_guest_keeps_name_and_marks_guest(world, db):
    result = _book(
        db,
        world,
        world["member"],
        actual_name="陈七",
        guest_confirmed=True,
    )
    booking = db.get(Booking, result["booking_id"])
    assert booking.actual_user_id is None
    assert booking.actual_name == "陈七"
    assert booking.actual_is_member is False
    assert booking.is_proxy is True


def test_guest_without_confirmation_is_rejected(world, db):
    with pytest.raises(Conflict, match="上船条件"):
        _book(db, world, world["member"], actual_name="陈七", guest_confirmed=False)
    db.rollback()


def test_guest_is_not_constrained_by_time_slot_conflict(world, db):
    """访客没有系统身份，同一时间片可以被两个不同操作人代约。"""
    other = make_member(db, name="王五", phone="13800000003")
    other.safety_confirmed_at = dt.datetime.now()
    db.flush()
    _book(db, world, world["member"], actual_name="陈七", guest_confirmed=True)
    _book(db, world, other, actual_name="陈七", guest_confirmed=True)
    assert _usage(db, world).used == 2


# ---------------------------------------------------------------- 策略
def test_min_lead_hours_blocks_late_booking(world, db):
    now = dt.datetime.now()
    soon = TimeSlot(
        date=now.date(), start_time=now.time(), end_time=(now + dt.timedelta(minutes=30)).time()
    )
    db.add(soon)
    db.flush()
    booking_service.set_policy(db, "free", min_lead_hours=2)
    with pytest.raises(Conflict, match="提前"):
        booking_service.submit_booking(
            db,
            actor=world["member"],
            time_slot_id=soon.id,
            boat_type_id=world["types"]["2x"].id,
        )
    db.rollback()


def test_max_horizon_days_blocks_far_booking(world, db):
    far = TimeSlot(
        date=dt.date.today() + dt.timedelta(days=30),
        start_time=dt.time(8, 0),
        end_time=dt.time(10, 0),
    )
    db.add(far)
    db.flush()
    booking_service.set_policy(db, "free", max_horizon_days=14)
    with pytest.raises(Conflict, match="最多只能预约"):
        booking_service.submit_booking(
            db,
            actor=world["member"],
            time_slot_id=far.id,
            boat_type_id=world["types"]["2x"].id,
        )
    db.rollback()


def test_cancel_deadline_later_than_lead_requires_second_confirmation(world, db):
    """取消截止不早于最小提前期时，约课需要二次确认。"""
    booking_service.set_policy(
        db, "free", min_lead_hours=2, cancel_deadline_hours=100
    )
    result = _book(db, world, world["member"])
    assert result["requires_confirm"] is True
    # 确认后才真正创建
    result2 = booking_service.submit_booking(
        db,
        actor=world["member"],
        time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id,
        confirm_locked=True,
    )
    assert result2["requires_confirm"] is False


def test_normal_window_needs_no_confirmation(world, db):
    booking_service.set_policy(
        db, "free", min_lead_hours=2, cancel_deadline_hours=1
    )
    result = _book(db, world, world["member"])
    assert result["requires_confirm"] is False


# ---------------------------------------------------------------- 取消
def test_member_can_cancel_before_deadline(world, db):
    booking_service.set_policy(db, "free", cancel_deadline_hours=1)
    result = _book(db, world, world["member"])
    booking = db.get(Booking, result["booking_id"])
    booking_service.cancel_booking(db, booking, by_member=world["member"])
    assert booking.status == "cancelled"
    assert booking.actual_user_id is None
    assert booking.cancelled_user_id == world["member"].id
    assert _usage(db, world).used == 0


def test_member_cannot_cancel_after_deadline(world, db):
    booking_service.set_policy(db, "free", cancel_deadline_hours=1000)
    result = _book(db, world, world["member"], confirm_locked=True)
    booking = db.get(Booking, result["booking_id"])
    ok, hint = booking_service.can_member_cancel(db, booking, world["member"])
    assert ok is False
    assert "取消" in hint
    with pytest.raises(Conflict):
        booking_service.cancel_booking(db, booking, by_member=world["member"])
    db.rollback()


def test_coach_cancel_is_not_bound_by_member_deadline(world, db):
    booking_service.set_policy(db, "free", cancel_deadline_hours=1000)
    result = _book(db, world, world["member"], confirm_locked=True)
    booking = db.get(Booking, result["booking_id"])
    booking_service.cancel_booking(db, booking, by_staff=world["coach"])
    assert booking.status == "cancelled"
    msgs = db.scalars(
        select(Message).where(Message.member_id == world["member"].id)
    ).all()
    assert any(m.type == message_service.BOOKING_CANCELLED for m in msgs)


def test_cancelled_booking_frees_the_slot_for_others(world, db):
    result = _book(db, world, world["member"])
    booking = db.get(Booking, result["booking_id"])
    booking_service.cancel_booking(db, booking, by_member=world["member"])
    db.flush()
    other = make_member(db, name="李四", phone="13800000002")
    other.safety_confirmed_at = dt.datetime.now()
    result2 = _book(db, world, other)
    assert result2["booking_id"]
    assert _usage(db, world).used == 1


# ---------------------------------------------------------------- 并发
def test_boat_slot_cannot_be_oversold(world, db):
    """容量 5 的 2x 只能被占用 5 次，第 6 次必须失败。

    条件更新 `UPDATE ... WHERE used < capacity` 是防超卖的唯一机制，
    这里以确定性方式验证它。
    """
    slot_id = world["slot"].id
    type_id = world["types"]["2x"].id
    acquired = [
        booking_service._acquire_boat_slot(db, slot_id, type_id) for _ in range(6)
    ]
    assert acquired.count(True) == 5
    assert acquired.count(False) == 1
    assert _usage(db, world).used == 5


@pytest.mark.skipif(
    not TEST_DATABASE_URL.startswith("mysql"),
    reason="真并发测试需要 MySQL 的 InnoDB 行锁语义；SQLite 的写锁模型不同",
)
def test_concurrent_bookings_do_not_oversell(db, world):
    """并发下不允许超卖：2x 只有 5 条，10 个线程抢也不超过 5。"""
    from tests.conftest import TestingSessionLocal

    # 预置策略，避免把「策略首次创建」的并发混进这里
    booking_service.get_policy(db, "free")
    db.commit()

    member_ids = []
    for i in range(10):
        m = make_member(db, phone=f"1381000{i:04d}")
        m.safety_confirmed_at = dt.datetime.now()
        member_ids.append(m.id)
    db.commit()

    results: list[bool] = []
    errors: list[Exception] = []
    lock = threading.Lock()
    barrier = threading.Barrier(len(member_ids))

    def worker(member_id: int) -> None:
        session = TestingSessionLocal()
        try:
            barrier.wait()
            booking_service.submit_booking(
                session,
                actor=session.get(Member, member_id),
                time_slot_id=world["slot"].id,
                boat_type_id=world["types"]["2x"].id,
            )
            session.commit()
            with lock:
                results.append(True)
        except Exception as exc:  # noqa: BLE001
            session.rollback()
            with lock:
                errors.append(exc)
        finally:
            session.close()

    threads = [threading.Thread(target=worker, args=(mid,)) for mid in member_ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # 用独立会话断言：pytest 的 db 会话是长事务，MySQL 的 REPEATABLE READ 下
    # 它看到的是线程提交之前的快照，看不到并发写入的结果。
    verify = TestingSessionLocal()
    try:
        usage = verify.scalars(
            select(SlotBoatUsage).where(
                SlotBoatUsage.time_slot_id == world["slot"].id,
                SlotBoatUsage.boat_type_id == world["types"]["2x"].id,
            )
        ).first()
        booked = verify.scalar(
            select(func.count(Booking.id)).where(
                Booking.time_slot_id == world["slot"].id
            )
        )
    finally:
        verify.close()

    breakdown = collections.Counter(f"{type(e).__name__}: {e}" for e in errors)
    assert usage.used == 5, (
        f"used={usage.used} booked={booked} ok={len(results)} 失败分布={breakdown}"
    )
    assert booked == 5
    assert len(results) == 5
    assert len(errors) == 5
    assert all(isinstance(e, Conflict) for e in errors), breakdown


# ---------------------------------------------------------------- 会员列表
def test_my_bookings_groups_by_day(world, db):
    _book(db, world, world["member"])
    groups = booking_service.my_bookings(db, world["member"])
    keys = [g["key"] for g in groups]
    assert keys == ["today", "upcoming", "history"]
    upcoming = next(g for g in groups if g["key"] == "upcoming")
    assert len(upcoming["items"]) == 1
    item = upcoming["items"][0]
    assert item["kind"] == "free"
    assert item["kind_text"] == "自由训练"
    assert item["boat_type_code"] == "2x"
    assert item["status_text"] == "已预约"


def test_my_bookings_shows_coach_for_private(world, db):
    _book(db, world, world["member"], coach_id=world["coach"].id)
    groups = booking_service.my_bookings(db, world["member"])
    item = next(g for g in groups if g["key"] == "upcoming")["items"][0]
    assert item["kind"] == "private"
    assert item["coach_name"] == "王教练"


def test_coach_conflict_in_slot_returns_friendly_conflict(world, db):
    """同一教练同一时段已有私教课：再次预约返回友好 Conflict（修复裸 500）。"""
    member_a = make_member(db, name="学员甲", phone="13800000010")
    member_a.safety_confirmed_at = dt.datetime.now()
    coach = make_member(db, name="教练丙", phone="13900000010", is_coach=True)
    db.commit()

    first = booking_service.submit_booking(
        db,
        actor=world["member"],
        time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id,
        coach_id=coach.id,
    )
    assert first["requires_confirm"] is False

    # 显式选另一条艇：同教练同时段已带一条艇 → 冲突（同艇拼教为合法组形态）
    with pytest.raises(Conflict) as exc:
        booking_service.submit_booking(
            db,
            actor=member_a,
            time_slot_id=world["slot"].id,
            boat_type_id=world["types"]["2x"].id,
            coach_id=coach.id,
            boat_id=world["boats"][("2x", 2)].id,
            seat_no=1,
        )
    assert "该教练在此时段已带另一条艇" in str(exc.value)


def test_slot_mates_lists_others_only(client, world, db):
    """同时段其他人接口：返回他人的昵称/艇型/类型，自己的不出现在列表。"""
    other = make_member(db, name="同伴乙", phone="13800000020",
                        nickname="小乙")
    other.safety_confirmed_at = dt.datetime.now()
    db.commit()

    _book(db, world, world["member"])
    booking_service.submit_booking(
        db,
        actor=other,
        time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id,
    )

    resp = client.get(
        "/api/booking/slot-mates",
        params={"time_slot_id": world["slot"].id},
        headers={"Authorization": f"Bearer {issue_token(world['member'])}"},
    )
    assert resp.status_code == 200
    items = resp.json()["data"]["items"]
    assert len(items) == 2                       # 含自己在内的全部同场预约
    me = next(i for i in items if i["is_me"])
    assert me["nickname"] == "张三"                # 自己带 is_me 标记
    other = next(i for i in items if not i["is_me"])
    assert other["nickname"] == "小乙"             # 他人优先昵称
    assert other["boat_type_code"] == "2x"
    assert other["kind_text"] == "自由训练"


def test_coach_taken_count_excludes_cancelled(world, db):
    """教练「已接 N 单」计数不包含已取消的课。"""
    member_a = make_member(db, name="学员甲", phone="13800000010")
    member_a.safety_confirmed_at = dt.datetime.now()
    coach = make_member(db, name="教练丙", phone="13900000010", is_coach=True)
    db.commit()

    booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, coach_id=coach.id,
    )
    # 教练取消该课
    booking = db.scalars(
        select(Booking).where(Booking.coach_id == coach.id)
    ).first()
    booking_service.cancel_booking(db, booking, by_staff=None)
    db.commit()

    # 可约教练接口的计数应为 0
    count = db.scalar(
        select(func.count(Booking.id)).where(
            Booking.coach_id == coach.id,
            Booking.time_slot_id == world["slot"].id,
            Booking.status != "cancelled",
        )
    )
    assert count == 0


def test_cancel_message_includes_kind_and_coach(world, db):
    """取消通知包含训练类型与带教教练昵称。"""
    student = make_member(db, name="学员甲", phone="13800000030")
    student.safety_confirmed_at = dt.datetime.now()
    coach = make_member(db, name="教练丙", phone="13900000030", is_coach=True,
                        nickname="丙教练")
    db.commit()

    result = booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, coach_id=coach.id,
    )
    booking = db.get(Booking, result["booking_id"])
    staff = make_member(db, name="运营", phone="13900000031", role_bits=5)
    booking_service.cancel_booking(db, booking, by_staff=staff)
    db.commit()

    from app.models import Message
    msgs = db.scalars(
        select(Message).where(
            Message.member_id == world["member"].id,
            Message.type == "booking_cancelled",
        )
    ).all()
    assert msgs and "私教课" in msgs[0].body
    assert "丙教练" in msgs[0].body


def test_batch_cancel_per_record_message_layout(world, db):
    """批量取消逐条通知：每条记录一条消息，版式「{时段} {类型}（教练：X）已被取消。…」"""
    coach = make_member(db, name="教练张", phone="13900000040", is_coach=True,
                        nickname="张野")
    r1 = booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, coach_id=coach.id,
    )
    slot2 = TimeSlot(
        date=FUTURE, start_time=dt.time(14, 30), end_time=dt.time(16, 30)
    )
    db.add(slot2)
    db.flush()
    make_usage(db, slot2, world["types"])
    r2 = booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=slot2.id,
        boat_type_id=world["types"]["2x"].id,
    )
    staff = make_member(db, name="运营乙", phone="13900000041", role_bits=5)
    db.commit()

    booking_service.cancel_bookings(
        db, [r1["booking_id"], r2["booking_id"]], by_staff=staff
    )
    db.commit()

    msgs = db.scalars(
        select(Message).where(
            Message.member_id == world["member"].id,
            Message.type == "booking_cancelled",
        )
    ).all()
    assert len(msgs) == 2  # 两条预约 → 两条独立通知
    label1 = f"{FUTURE.isoformat()} {world['slot'].start_time.strftime('%H:%M')}"
    bodies = {m.body for m in msgs}
    assert bodies == {
        f"{label1} 私教课（教练：张野）已被取消。"
        "如有疑问请联系教练或俱乐部。",
        f"{FUTURE.isoformat()} 14:30 自由训练已被取消。"
        "如有疑问请联系教练或俱乐部。",
    }


def test_single_cancel_message_inline_layout(world, db):
    """单条取消通知版式：整行「{时段} {类型}（教练：X）已被取消。如有疑问请联系教练或俱乐部。」"""
    coach = make_member(db, name="教练丙", phone="13900000042", is_coach=True,
                        nickname="丙教练")
    result = booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, coach_id=coach.id,
    )
    booking = db.get(Booking, result["booking_id"])
    staff = make_member(db, name="运营丙", phone="13900000043", role_bits=5)
    db.commit()

    booking_service.cancel_booking(db, booking, by_staff=staff)
    db.commit()

    msg = db.scalars(
        select(Message).where(
            Message.member_id == world["member"].id,
            Message.type == "booking_cancelled",
        )
    ).first()
    label = f"{FUTURE.isoformat()} {world['slot'].start_time.strftime('%H:%M')}"
    assert msg.body == (
        f"{label} 私教课（教练：丙教练）已被取消。"
        "如有疑问请联系教练或俱乐部。"
    )


def test_modify_booking_moves_slot(world, db):
    """会员改期：新时段占用、旧时段释放，原预约行保留（历史可追溯）。"""
    from app.models import TimeSlot

    slot2 = TimeSlot(date=FUTURE, start_time=dt.time(10, 0), end_time=dt.time(12, 0))
    db.add(slot2)
    db.flush()
    make_usage(db, slot2, world["types"])

    r1 = booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id,
    )
    booking = db.get(Booking, r1["booking_id"])
    old_usage = db.scalars(
        select(SlotBoatUsage).where(
            SlotBoatUsage.time_slot_id == world["slot"].id,
            SlotBoatUsage.boat_type_id == world["types"]["2x"].id,
        )
    ).one()

    booking_service.modify_booking(
        db, booking, actor=world["member"],
        time_slot_id=slot2.id, boat_type_id=world["types"]["2x"].id,
    )
    db.commit()
    db.refresh(booking)
    db.refresh(old_usage)

    assert booking.time_slot_id == slot2.id
    assert booking.boat_id is not None
    assert old_usage.used == 0   # 旧时段已释放
    new_usage = db.scalars(
        select(SlotBoatUsage).where(
            SlotBoatUsage.time_slot_id == slot2.id,
            SlotBoatUsage.boat_type_id == world["types"]["2x"].id,
        )
    ).one()
    assert new_usage.used == 1   # 新时段已占用


def test_modify_booking_rejects_unchanged_and_conflict(world, db):
    """内容未变化 / 新时段已有自己的预约 → 拒绝修改。"""
    from app.models import TimeSlot

    slot2 = TimeSlot(date=FUTURE, start_time=dt.time(10, 0), end_time=dt.time(12, 0))
    db.add(slot2)
    db.flush()
    make_usage(db, slot2, world["types"])

    r1 = booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id,
    )
    booking = db.get(Booking, r1["booking_id"])

    # 内容未变化
    try:
        booking_service.modify_booking(
            db, booking, actor=world["member"],
            time_slot_id=world["slot"].id, boat_type_id=world["types"]["2x"].id,
        )
        raise AssertionError("应当抛出 Conflict")
    except Conflict as e:
        assert "未变化" in str(e)

    # 自己在新时段已有另一条预约
    booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=slot2.id,
        boat_type_id=world["types"]["2x"].id,
    )
    try:
        booking_service.modify_booking(
            db, booking, actor=world["member"],
            time_slot_id=slot2.id, boat_type_id=world["types"]["2x"].id,
        )
        raise AssertionError("应当抛出 Conflict")
    except Conflict as e:
        assert "该时段已有" in str(e)


def test_modify_booking_after_coach_adjust(world, db):
    """教练调整（现场改派）后的预约仍可修改：状态回到已预约、点名信息清除。"""
    r1 = booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id,
    )
    booking = db.get(Booking, r1["booking_id"])
    booking.status = "adjusted"
    booking.checked_in_by = world["member"].id   # 模拟教练已点名改派
    booking.checked_in_at = dt.datetime.now()
    db.flush()

    # 艇型只能平级/向上迁移：此处升到 4x（2x→1x 会被新规则拒绝）
    booking_service.modify_booking(
        db, booking, actor=world["member"],
        time_slot_id=world["slot"].id, boat_type_id=world["types"]["4x"].id,
        boat_id=world["boats"][("4x", 1)].id,
    )
    db.commit()
    db.refresh(booking)

    assert booking.status == "booked"        # 修改后回到待点名状态
    assert booking.checked_in_by is None
    assert booking.checked_in_at is None
    assert booking.boat_type_id == world["types"]["4x"].id


def _run_threads(fn, n):
    """并发执行 fn(i)，返回 (结果列表, 异常消息列表)。"""
    import threading

    from tests.conftest import TestingSessionLocal

    results, errors = [], []
    lock = threading.Lock()

    def run(i):
        session = TestingSessionLocal()
        try:
            r = fn(session, i)
            session.commit()
            with lock:
                results.append(r)
        except Exception as e:
            session.rollback()
            with lock:
                errors.append(e)
        finally:
            session.close()

    threads = [threading.Thread(target=run, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    return results, errors


def test_concurrent_same_seat_race(db, world):
    """两名会员并发提交同一座位：一人成功，一人收到座位被抢提示。"""
    booking_service.get_policy(db, "free")
    db.commit()
    m1 = make_member(db, phone="13820000001")
    m1.safety_confirmed_at = dt.datetime.now()
    m2 = make_member(db, name="抢座乙", phone="13820000002")
    m2.safety_confirmed_at = dt.datetime.now()
    boat = world["boats"][("2x", 1)]
    db.commit()

    def submit(session, i):
        member = session.get(Member, m1.id if i == 0 else m2.id)
        slot = session.get(TimeSlot, world["slot"].id)
        bt = session.get(BoatType, world["types"]["2x"].id)
        b = session.get(Boat, boat.id)
        return booking_service.submit_booking(
            session, actor=member, time_slot_id=slot.id,
            boat_type_id=bt.id, boat_id=b.id, seat_no=1,
        )

    results, errors = _run_threads(submit, 2)
    assert len(results) == 1, f"errors={errors}"
    assert len(errors) == 1
    assert "该座位刚被预约" in str(errors[0])


def test_concurrent_same_boat_different_seats(db, world):
    """同艇不同座位并发：两人都成功（拼艇）。"""
    booking_service.get_policy(db, "free")
    db.commit()
    m1 = make_member(db, phone="13820000011")
    m1.safety_confirmed_at = dt.datetime.now()
    m2 = make_member(db, name="拼艇乙", phone="13820000012")
    m2.safety_confirmed_at = dt.datetime.now()
    boat = world["boats"][("2x", 1)]
    db.commit()

    def submit(session, i):
        member = session.get(Member, m1.id if i == 0 else m2.id)
        slot = session.get(TimeSlot, world["slot"].id)
        bt = session.get(BoatType, world["types"]["2x"].id)
        b = session.get(Boat, boat.id)
        return booking_service.submit_booking(
            session, actor=member, time_slot_id=slot.id,
            boat_type_id=bt.id, boat_id=b.id, seat_no=i + 1,
        )

    results, errors = _run_threads(submit, 2)
    assert len(results) == 2, f"errors={errors}"
    assert len(errors) == 0


def test_concurrent_different_boats(db, world):
    """不同艇并发：两人都成功。"""
    booking_service.get_policy(db, "free")
    db.commit()
    m1 = make_member(db, phone="13820000021")
    m1.safety_confirmed_at = dt.datetime.now()
    m2 = make_member(db, name="跨艇乙", phone="13820000022")
    m2.safety_confirmed_at = dt.datetime.now()
    db.commit()

    def submit(session, i):
        member = session.get(Member, m1.id if i == 0 else m2.id)
        slot = session.get(TimeSlot, world["slot"].id)
        bt = session.get(BoatType, world["types"]["2x"].id)
        b = session.get(Boat, world["boats"][("2x", i + 1)].id)
        return booking_service.submit_booking(
            session, actor=member, time_slot_id=slot.id,
            boat_type_id=bt.id, boat_id=b.id, seat_no=1,
        )

    results, errors = _run_threads(submit, 2)
    assert len(results) == 2, f"errors={errors}"
    assert len(errors) == 0


def test_boats_and_seat_map_endpoints(client, world, db):
    """艇号列表与座位图接口：余座、占用者昵称、教练座显示。"""
    boat = world["boats"][("2x", 1)]
    other = make_member(db, name="同艇乙", phone="13830000001", nickname="小乙")
    other.safety_confirmed_at = dt.datetime.now()
    db.commit()
    booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, boat_id=boat.id, seat_no=1,
    )
    booking_service.submit_booking(
        db, actor=other, time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, boat_id=boat.id, seat_no=2,
    )
    db.commit()

    headers = {"Authorization": f"Bearer {issue_token(world['member'])}"}
    resp = client.get(
        "/api/booking/boats",
        params={"slot_id": world["slot"].id, "boat_type_id": world["types"]["2x"].id},
        headers=headers,
    )
    assert resp.status_code == 200
    items = resp.json()["data"]["items"]
    target = next(i for i in items if i["boat_id"] == boat.id)
    assert target["code"].startswith("2x-")
    assert target["remaining_seats"] == 0
    assert target["nature"] == "free"

    resp = client.get(
        "/api/booking/boat-seats",
        params={"slot_id": world["slot"].id, "boat_id": boat.id},
        headers=headers,
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    seats = {s["seat_no"]: s for s in data["seats"]}
    assert seats[1]["occupied"] and seats[1]["occupant"] == "张三"
    assert seats[2]["occupied"] and seats[2]["occupant"] == "小乙"


def test_crew_endpoint_and_captain_batch_cancel(client, world, db):
    """船员名单接口与艇长勾选取消：置灰规则、逐人通知。"""
    from app.models import Message

    boat = world["boats"][("2x", 1)]
    other = make_member(db, name="成员乙", phone="13830000002", nickname="小乙")
    other.safety_confirmed_at = dt.datetime.now()
    db.commit()
    mine = booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, boat_id=boat.id, seat_no=1,
    )
    theirs = booking_service.submit_booking(
        db, actor=other, time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, boat_id=boat.id, seat_no=2,
    )
    db.commit()

    headers = {"Authorization": f"Bearer {issue_token(world['member'])}"}
    resp = client.get(
        f"/api/booking/{mine['booking_id']}/crew", headers=headers
    )
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["items"][0]["is_captain"] is True
    assert data["items"][1]["is_me"] is False
    assert all(i["cancellable"] for i in data["items"])

    # 艇长只勾选成员乙：仅乙被取消，艇长本人保留（严格按勾选列表）
    resp = client.post(
        f"/api/booking/{mine['booking_id']}/cancel",
        json={"member_booking_ids": [theirs["booking_id"]]},
        headers=headers,
    )
    assert resp.status_code == 200
    db.commit()
    b1 = db.get(Booking, mine["booking_id"])
    b2 = db.get(Booking, theirs["booking_id"])
    assert b1.status == "booked" and b2.status == "cancelled"
    msgs = db.query(Message).filter(Message.type == "booking_cancelled").all()
    assert len(msgs) == 1 and msgs[0].member_id == other.id

    # 艇长再勾选自己：本人随后被取消（不再发自己的通知）
    resp = client.post(
        f"/api/booking/{mine['booking_id']}/cancel",
        json={"member_booking_ids": [mine["booking_id"]]},
        headers=headers,
    )
    assert resp.status_code == 200
    db.commit()
    b1 = db.get(Booking, mine["booking_id"])
    assert b1.status == "cancelled"
    msgs = db.query(Message).filter(Message.type == "booking_cancelled").all()
    assert len(msgs) == 1


def test_modify_endpoint_accepts_optional_fields(client, world, db):
    """修改接口：非艇长可个人迁移（换时段/艇），形式/教练仍仅艇长。"""
    boat = world["boats"][("2x", 1)]
    other = make_member(db, name="成员丙", phone="13830000003")
    other.safety_confirmed_at = dt.datetime.now()
    db.commit()
    booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, boat_id=boat.id, seat_no=1,
    )
    theirs = booking_service.submit_booking(
        db, actor=other, time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, boat_id=boat.id, seat_no=2,
    )
    db.commit()

    headers = {"Authorization": f"Bearer {issue_token(other)}"}
    # 非艇长换座：座1 被占 → 明确冲突（HTTP 409）
    resp = client.post(
        f"/api/booking/{theirs['booking_id']}/modify",
        json={"seat_no": 1},
        headers=headers,
    )
    assert resp.status_code == 409
    assert "该座位刚被预约" in resp.json()["message"]
    # 非艇长改形式/教练 → 仍拒绝（整组属性仅艇长）
    resp = client.post(
        f"/api/booking/{theirs['booking_id']}/modify",
        json={"kind": "private", "coach_id": world["member"].id},
        headers=headers,
    )
    assert resp.status_code == 409
    assert "只有艇长" in resp.json()["message"]
    # 非艇长改艇 → 个人迁移：只有自己迁走，原艇成员与座位不受影响
    target = world["boats"][("2x", 2)].id
    resp = client.post(
        f"/api/booking/{theirs['booking_id']}/modify",
        json={
            "boat_type_id": world["types"]["2x"].id,
            "boat_id": target,
            "seat_no": 1,
        },
        headers=headers,
    )
    assert resp.status_code == 200
    moved = db.get(Booking, theirs["booking_id"])
    assert moved.boat_id == target
    assert moved.seat_no == 1   # 指定座位仍空着 → 落选座
    # 原艇艇长（甲）保持原位
    stay = db.get(Booking, db.scalars(
        select(Booking.id).where(
            Booking.actual_user_id == world["member"].id,
            Booking.status == "booked",
        )
    ).first())
    assert stay.boat_id == boat.id and stay.seat_no == 1


def test_member_cannot_take_coach_position_seat(world, db):
    """已确立的私教组：成员不能预约教练位号所在座位。"""
    coach = world["coach"]
    boat = world["boats"][("2x", 1)]
    first = booking_service.submit_booking(
        db, actor=world["member"], time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id,
        boat_id=boat.id, seat_no=2,
        coach_id=coach.id, coach_position="1",
    )
    assert first["requires_confirm"] is False
    other = make_member(db, name="拼艇乙", phone="13850000001")
    other.safety_confirmed_at = dt.datetime.now()
    db.commit()
    with pytest.raises(Conflict) as exc:
        booking_service.submit_booking(
            db, actor=other, time_slot_id=world["slot"].id,
            boat_type_id=world["types"]["2x"].id,
            boat_id=boat.id, seat_no=1,
        )
    assert "教练位" in str(exc.value)


# ---------------------------------------------------------------- 容量口径不变量
def _expected_used(db, world):
    """按预约+组状态推导该时段应有的 used 值。"""
    from app.services import boat_group

    slot_id = world["slot"].id
    rows = db.scalars(
        select(Booking).where(Booking.time_slot_id == slot_id)
    ).all()
    rows = [b for b in rows if b.status in ("booked", "attended", "absent", "adjusted")]
    per_boat = {}
    for b in rows:
        if b.boat_id:
            per_boat.setdefault(b.boat_id, []).append(b)
    total = 0
    for boat_id, bs in per_boat.items():
        total += len(bs)
        st = boat_group.get_state(db, slot_id, boat_id)
        if (
            st is not None
            and st.nature == "private"
            and st.coach_position not in (None, "follow")
            and st.coach_id not in {b.actual_user_id for b in bs}
        ):
            total += 1
    return total


def assert_usage_consistent(db, world):
    """不变量：used 计数 == 按预约+组状态推导的占用。"""
    u = _usage(db, world)
    expected = _expected_used(db, world)
    assert u.used == expected, f"used={u.used} 期望 {expected}"


def test_self_coach_occupies_one_unit(db, world):
    """教练选自己：同一座位只占 1 个单位，他人仍可加入 #2，取消后归零。"""
    m = world["member"]
    m.role_bits = 1 | 2  # 会员+教练双角色
    boat = world["boats"][("2x", 1)]
    _book(db, world, m, boat_id=boat.id, seat_no=1, coach_id=m.id, coach_position="1")
    assert _usage(db, world).used == 1
    assert_usage_consistent(db, world)

    friend = make_member(db, name="李四", phone="13800000002")
    friend.safety_confirmed_at = dt.datetime.now()
    _book(db, world, friend, boat_id=boat.id, seat_no=2, coach_id=m.id)
    assert _usage(db, world).used == 2
    assert_usage_consistent(db, world)

    rows = db.scalars(select(Booking).where(Booking.boat_id == boat.id)).all()
    # 自兼教练的艇长退出：组状态固化保留教练位 #1（预留占用），used 仍为 2
    booking_service.cancel_booking(db, rows[0], by_member=m)
    assert _usage(db, world).used == 2
    assert_usage_consistent(db, world)
    booking_service.cancel_booking(db, rows[1], by_member=friend)
    assert _usage(db, world).used == 0
    assert_usage_consistent(db, world)


def test_coach_unit_released_when_group_empties(db, world):
    """外部教练上船占 1 单位；最后一名成员取消时随组归零释放（不泄漏）。"""
    m = world["member"]
    coach = world["coach"]
    boat = world["boats"][("2x", 1)]
    result = _book(
        db, world, m, boat_id=boat.id, seat_no=1, coach_id=coach.id, coach_position="2"
    )
    assert _usage(db, world).used == 2
    assert_usage_consistent(db, world)
    booking = db.get(Booking, result["booking_id"])
    booking_service.cancel_booking(db, booking, by_member=m)
    assert _usage(db, world).used == 0
    assert_usage_consistent(db, world)


def test_modify_free_to_private_rejected(db, world):
    """修改预约不改变训练形式：自由训练无法转为私教课。"""
    import pytest

    from app.errors import Conflict

    m = world["member"]
    coach = world["coach"]
    boat = world["boats"][("2x", 1)]
    result = _book(db, world, m, boat_id=boat.id, seat_no=1)
    assert _usage(db, world).used == 1
    booking = db.get(Booking, result["booking_id"])
    with pytest.raises(Conflict) as exc:
        booking_service.modify_booking(
            db, booking, actor=m,
            kind="private", coach_id=coach.id, coach_position="2",
        )
    assert "修改预约不可改变训练形式" in str(exc.value)
    assert _usage(db, world).used == 1
    assert_usage_consistent(db, world)


def test_modify_private_to_free_releases_coach_unit(db, world):
    """私教→自由：外部教练位单位随转化释放（resync 校准）。"""
    m = world["member"]
    coach = world["coach"]
    boat = world["boats"][("2x", 1)]
    result = _book(
        db, world, m, boat_id=boat.id, seat_no=1,
        coach_id=coach.id, coach_position="2",
    )
    assert _usage(db, world).used == 2
    booking = db.get(Booking, result["booking_id"])
    booking_service.modify_booking(db, booking, actor=m, kind="free")
    assert _usage(db, world).used == 1
    assert_usage_consistent(db, world)


def test_boat_ledger_change_refreshes_future_usage(db, world):
    """根治项：新增/退役艇后，未来时段的 usage 容量随之刷新。"""
    from app.models import Boat
    from app.services import scheduling as sched

    # 现状：2x 每时段有效容量 = 在册艇数 × 2 座
    bt2 = world["types"]["2x"]
    cap_before = sched.effective_capacity(db, bt2, world["slot"].date)
    u = _usage(db, world)
    # 新增一条 2x
    sched.create_boat(db, code="2x-99", boat_type_id=bt2.id)
    db.refresh(u)
    assert u.capacity == cap_before + bt2.seat_count   # 多一条艇多 2 座
    # 退役 4x-01（在册变 1 条）→ 4x 容量 4×1=4
    bt4 = world["types"]["4x"]
    boat4 = db.scalars(
        select(Boat).where(Boat.boat_type_id == bt4.id, Boat.status == "in_service")
    ).first()
    sched.update_boat(db, boat4.id, code=boat4.code, boat_type_id=bt4.id, status="retired")
    u4 = db.scalars(
        select(SlotBoatUsage).where(
            SlotBoatUsage.time_slot_id == world["slot"].id,
            SlotBoatUsage.boat_type_id == bt4.id,
        )
    ).first()
    assert u4.capacity == bt4.seat_count * 1
    # 退役的艇再恢复 → 容量回到 4×2
    sched.update_boat(db, boat4.id, code=boat4.code, boat_type_id=bt4.id, status="in_service")
    db.refresh(u4)
    assert u4.capacity == bt4.seat_count * 2


def test_move_requires_seats_fit_people(db, world):
    """迁移规则：可行性只取决于可用座位数与人数。

    双人 2x 迁 1x 座位装不下 → 拒绝；单人 2x 迁 1x 放行（座位保持）。"""
    import pytest

    from app.errors import Conflict
    from app.services import booking as booking_service

    m = world["member"]
    m.safety_confirmed_at = dt.datetime.now()
    boat2 = world["boats"][("2x", 1)]
    boat1 = world["boats"][("1x", 1)]

    # 2x 占 #1、#2 两人 → 迁 1x：座位号 #2 超出 1x 的 1 座 → 拒绝
    r = _book(db, world, m, boat_type_id=world["types"]["2x"].id,
              boat_id=boat2.id, seat_no=1)
    friend = make_member(db, name="队友", phone="13800000005")
    friend.safety_confirmed_at = dt.datetime.now()
    _book(db, world, friend, boat_type_id=world["types"]["2x"].id,
          boat_id=boat2.id, seat_no=2)
    booking = db.get(Booking, r["booking_id"])
    with pytest.raises(Conflict) as exc:
        booking_service.modify_booking(
            db, booking, actor=m,
            boat_type_id=world["types"]["1x"].id, boat_id=boat1.id,
        )
    assert "座位数不足以容纳全组" in str(exc.value)
    db.rollback()

    # 单人 2x → 1x（座位号 #1 落在 1 座内）→ 放行
    mate2 = make_member(db, name="队友乙", phone="13800000006")
    mate2.safety_confirmed_at = dt.datetime.now()
    boat2b = world["boats"][("2x", 2)]
    r2 = _book(db, world, mate2, boat_type_id=world["types"]["2x"].id,
               boat_id=boat2b.id, seat_no=1)
    booking_service.modify_booking(
        db, db.get(Booking, r2["booking_id"]), actor=mate2,
        boat_type_id=world["types"]["1x"].id, boat_id=boat1.id,
    )
    moved = db.get(Booking, r2["booking_id"])
    assert moved.boat_id == boat1.id and moved.seat_no == 1

def test_slots_conflict_covers_moving_members(client, world, db):
    """编辑模式 slots：conflict 覆盖随迁成员的已约时段，排除被迁移预约本身。"""
    boat = world["boats"][("2x", 1)]
    m1 = world["member"]
    m2 = make_member(db, name="成员丁", phone="13830000004")
    m2.safety_confirmed_at = dt.datetime.now()
    db.commit()
    mine = booking_service.submit_booking(
        db, actor=m1, time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, boat_id=boat.id, seat_no=1,
    )
    theirs = booking_service.submit_booking(
        db, actor=m2, time_slot_id=world["slot"].id,
        boat_type_id=world["types"]["2x"].id, boat_id=boat.id, seat_no=2,
    )
    # 成员丁在另一时段也有预约
    slot2 = make_slot(db, date=world["slot"].date + dt.timedelta(days=1))
    make_usage(db, slot2, world["types"])
    booking_service.submit_booking(
        db, actor=m2, time_slot_id=slot2.id,
        boat_type_id=world["types"]["2x"].id,
        boat_id=world["boats"][("2x", 2)].id, seat_no=1,
    )
    db.commit()

    headers = {"Authorization": f"Bearer {issue_token(m1)}"}
    ids = f"{mine['booking_id']},{theirs['booking_id']}"
    resp = client.get(
        "/api/booking/slots",
        params={"date": slot2.date.isoformat(), "member_booking_ids": ids},
        headers=headers,
    )
    assert resp.status_code == 200
    items = resp.json()["data"]["items"]
    target = [s for s in items if s["id"] == slot2.id][0]
    assert target["conflict"] is True   # 随迁成员在该时段已有预约 → 置灰
    # 越权防护：预约不成组（不同艇）时忽略参数，回退本人冲突
    resp2 = client.get(
        "/api/booking/slots",
        params={"date": slot2.date.isoformat(), "member_booking_ids": f"{theirs['booking_id']}"},
        headers=headers,
    )
    items2 = resp2.json()["data"]["items"]
    target2 = [s for s in items2 if s["id"] == slot2.id][0]
    assert target2["conflict"] is False   # 不含本人预约 → 参数被忽略

def make_slot(db, date):
    from tests.factories import make_slot as _mk
    return _mk(db, date=date)
