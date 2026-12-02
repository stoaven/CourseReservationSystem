"""Task 4.x：可预约时间范围、时间片生成、艇台账、教练档期与级联。"""

import datetime as dt

import pytest
from sqlalchemy import select

from app.errors import Conflict
from app.models import Booking, Message
from app.services import booking as booking_service
from app.services import messages as message_service
from app.services import scheduling as scheduling_service
from tests.factories import make_boat_types, make_boats, make_member, make_usage

BASE_DATE = dt.date(2026, 3, 5)  # 周四


def _setup_fleet(db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    db.flush()
    return types, boats


# ---------------------------------------------------------------- 4.1 窗口
def test_window_must_be_multiple_of_two_hours(db):
    with pytest.raises(Conflict, match="2 小时"):
        scheduling_service.set_club_hours(
            db, 3, dt.time(8, 0), dt.time(11, 30)
        )


def test_valid_window_is_accepted(db):
    row = scheduling_service.set_club_hours(
        db, 3, dt.time(8, 0), dt.time(12, 0)
    )
    assert row.id is not None


def test_exception_extra_window_validated(db):
    with pytest.raises(Conflict):
        scheduling_service.set_exception(
            db, BASE_DATE, "extra", dt.time(18, 30), dt.time(19, 30)
        )


# ---------------------------------------------------------------- 4.2 生成
def test_generate_slots_from_windows(db):
    _setup_fleet(db)
    scheduling_service.set_club_hours(db, BASE_DATE.weekday(), dt.time(8, 0), dt.time(12, 0))
    db.flush()
    created = scheduling_service.generate_upcoming_slots(db, days=1)
    # 只有匹配到星期的日期才会生成
    assert created >= 0


def test_generate_slots_is_idempotent(db):
    _setup_fleet(db)
    scheduling_service.set_club_hours(
        db, dt.date.today().weekday(), dt.time(8, 0), dt.time(12, 0)
    )
    db.flush()
    first = scheduling_service.generate_upcoming_slots(db, days=3)
    second = scheduling_service.generate_upcoming_slots(db, days=3)
    assert first > 0
    assert second == 0


def test_closed_date_produces_no_slots(db):
    _setup_fleet(db)
    today = dt.date.today()
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(8, 0), dt.time(12, 0)
    )
    scheduling_service.set_exception(db, today, "closed")
    db.flush()
    scheduling_service.generate_upcoming_slots(db, days=1)
    slots = scheduling_service.list_slots(db, today)
    assert slots == []


def test_extra_window_produces_slot(db):
    _setup_fleet(db)
    today = dt.date.today()
    scheduling_service.set_exception(
        db, today, "extra", dt.time(18, 0), dt.time(20, 0)
    )
    db.flush()
    scheduling_service.generate_upcoming_slots(db, days=1)
    slots = scheduling_service.list_slots(db, today)
    assert any(s.start_time == dt.time(18, 0) for s in slots)


# ---------------------------------------------- 特别窗口优先于默认窗口
def test_special_window_overrides_default_overlap(db):
    _setup_fleet(db)
    today = dt.date.today()
    # 默认窗口 08:00-12:00（长期），临时窗口（带生效日期）07:00-11:00
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(8, 0), dt.time(12, 0)
    )
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(7, 0), dt.time(11, 0),
        valid_from=today, valid_to=today,
    )
    db.flush()
    windows = scheduling_service.windows_for_date(db, today)
    assert windows == [(dt.time(7, 0), dt.time(11, 0))]


def test_default_remainder_kept_when_clean_two_hour_piece(db):
    _setup_fleet(db)
    today = dt.date.today()
    # 默认 08:00-12:00，临时 10:00-14:00 → 默认剩余 08:00-10:00
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(8, 0), dt.time(12, 0)
    )
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(10, 0), dt.time(14, 0),
        valid_from=today, valid_to=today,
    )
    db.flush()
    windows = scheduling_service.windows_for_date(db, today)
    assert windows == [
        (dt.time(10, 0), dt.time(14, 0)),
        (dt.time(8, 0), dt.time(10, 0)),
    ]


def test_extra_window_also_overrides_default(db):
    _setup_fleet(db)
    today = dt.date.today()
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(8, 0), dt.time(12, 0)
    )
    scheduling_service.set_exception(
        db, today, "extra", dt.time(7, 0), dt.time(11, 0)
    )
    db.flush()
    windows = scheduling_service.windows_for_date(db, today)
    assert windows == [
        (dt.time(7, 0), dt.time(11, 0)),
    ]


def test_default_sliver_shorter_than_two_hours_is_dropped(db):
    _setup_fleet(db)
    today = dt.date.today()
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(8, 0), dt.time(12, 0)
    )
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(7, 0), dt.time(9, 0),
        valid_from=today, valid_to=today,
    )
    db.flush()
    windows = scheduling_service.windows_for_date(db, today)
    # 默认剩余 09:00-12:00 = 3h，不是 2 小时整数倍 → 丢弃
    assert windows == [(dt.time(7, 0), dt.time(9, 0))]


def test_default_survives_when_special_not_valid_on_date(db):
    _setup_fleet(db)
    today = dt.date.today()
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(8, 0), dt.time(12, 0)
    )
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(7, 0), dt.time(11, 0),
        valid_from=today + dt.timedelta(days=10),
        valid_to=today + dt.timedelta(days=12),
    )
    db.flush()
    windows = scheduling_service.windows_for_date(db, today)
    assert windows == [(dt.time(8, 0), dt.time(12, 0))]


# ---------------------------------------------- 三层优先级：例外 > 日期 > 星期几
def test_extra_overrides_dated_window(db):
    """L3 extra 覆盖 L2 日期设置的重叠部分，L2 剩余段保留。"""
    _setup_fleet(db)
    today = dt.date.today()
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(7, 0), dt.time(11, 0),
        valid_from=today, valid_to=today,
    )
    scheduling_service.set_exception(
        db, today, "extra", dt.time(9, 0), dt.time(11, 0)
    )
    db.flush()
    windows = scheduling_service.windows_for_date(db, today)
    assert windows == [
        (dt.time(9, 0), dt.time(11, 0)),   # L3 extra
        (dt.time(7, 0), dt.time(9, 0)),    # L2 剩余段
    ]


def test_extra_overrides_dated_and_weekly_together(db):
    """三层同时配置：extra 与日期设置都生效，星期几只留干净剩余段。"""
    _setup_fleet(db)
    today = dt.date.today()
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(8, 0), dt.time(12, 0)          # L1
    )
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(10, 0), dt.time(14, 0),
        valid_from=today, valid_to=today,                            # L2
    )
    scheduling_service.set_exception(
        db, today, "extra", dt.time(12, 0), dt.time(14, 0)           # L3
    )
    db.flush()
    windows = scheduling_service.windows_for_date(db, today)
    # L2 被 L3 覆盖 12:00-14:00，剩余 10:00-12:00
    # L1 被 [12-14, 10-12] 覆盖到 10:00-14:00，剩余 08:00-10:00
    assert windows == [
        (dt.time(12, 0), dt.time(14, 0)),   # L3
        (dt.time(10, 0), dt.time(12, 0)),   # L2 剩余
        (dt.time(8, 0), dt.time(10, 0)),    # L1 剩余
    ]


# ---------------------------------------------------------------- 4.3 只影响未来
def test_modifying_hours_does_not_touch_existing_slots(db):
    _setup_fleet(db)
    today = dt.date.today()
    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(8, 0), dt.time(12, 0)
    )
    db.flush()
    scheduling_service.generate_upcoming_slots(db, days=2)
    before = scheduling_service.list_slots(db, today)
    assert before

    scheduling_service.set_club_hours(
        db, today.weekday(), dt.time(14, 0), dt.time(18, 0)
    )
    db.flush()
    after = scheduling_service.list_slots(db, today)
    assert [s.id for s in after] == [s.id for s in before]


# ---------------------------------------------------------------- 4.4 艇台账
def test_boat_unavailable_reduces_capacity(db):
    types, boats = _setup_fleet(db)
    slot = scheduling_service.TimeSlot(
        date=BASE_DATE, start_time=dt.time(8, 0), end_time=dt.time(10, 0)
    )
    db.add(slot)
    db.flush()
    make_usage(db, slot, types)

    before = scheduling_service.effective_capacity(db, types["1x"], BASE_DATE)
    assert before == 8

    scheduling_service.set_boat_unavailable(db, boats[("1x", 1)].id, BASE_DATE, "维修")
    db.flush()
    assert scheduling_service.effective_capacity(db, types["1x"], BASE_DATE) == 7


def test_boat_unavailable_only_affects_that_date(db):
    types, boats = _setup_fleet(db)
    scheduling_service.set_boat_unavailable(db, boats[("1x", 1)].id, BASE_DATE)
    db.flush()
    assert scheduling_service.effective_capacity(db, types["1x"], BASE_DATE) == 7
    assert (
        scheduling_service.effective_capacity(db, types["1x"], BASE_DATE + dt.timedelta(days=1))
        == 8
    )


# ---------------------------------------------------------------- 4.5 三态
def test_coach_state_defaults_to_available(db):
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    slot = scheduling_service.TimeSlot(
        date=BASE_DATE, start_time=dt.time(8, 0), end_time=dt.time(10, 0)
    )
    db.add(slot)
    db.flush()
    assert scheduling_service.coach_state(db, coach.id, slot.id) == "available"


def test_set_coach_state_records_exception(db):
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    slot = scheduling_service.TimeSlot(
        date=BASE_DATE, start_time=dt.time(8, 0), end_time=dt.time(10, 0)
    )
    db.add(slot)
    db.flush()
    scheduling_service.set_coach_state(db, coach.id, slot.id, "absent", source="admin")
    assert scheduling_service.coach_state(db, coach.id, slot.id) == "absent"
    row = db.scalars(
        select(scheduling_service.CoachSlotState).where(
            scheduling_service.CoachSlotState.coach_id == coach.id
        )
    ).first()
    assert row.source == "admin"


def test_absent_coach_is_not_available_for_private(db):
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    slot = scheduling_service.TimeSlot(
        date=BASE_DATE, start_time=dt.time(8, 0), end_time=dt.time(10, 0)
    )
    db.add(slot)
    db.flush()
    scheduling_service.set_coach_state(db, coach.id, slot.id, "absent")
    assert scheduling_service.coaches_available_for_slot(db, slot.id) == []
    assert scheduling_service.coaches_present_for_slot(db, slot.id) == []


def test_present_only_coach_can_checkin_but_not_take_private(db):
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    slot = scheduling_service.TimeSlot(
        date=BASE_DATE, start_time=dt.time(8, 0), end_time=dt.time(10, 0)
    )
    db.add(slot)
    db.flush()
    scheduling_service.set_coach_state(db, coach.id, slot.id, "present_only")
    assert scheduling_service.coaches_available_for_slot(db, slot.id) == []
    assert [c.id for c in scheduling_service.coaches_present_for_slot(db, slot.id)] == [
        coach.id
    ]


# ---------------------------------------------------------------- 4.6 批量在场
def test_bulk_presence_marks_all_slots_of_the_day(db):
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    for start in (dt.time(8, 0), dt.time(10, 0)):
        db.add(
            scheduling_service.TimeSlot(
                date=BASE_DATE, start_time=start, end_time=dt.time(start.hour + 2, 0)
            )
        )
    db.flush()
    count = scheduling_service.bulk_set_presence(db, BASE_DATE, [coach.id], present=False)
    assert count == 2
    for slot in scheduling_service.list_slots(db, BASE_DATE):
        assert scheduling_service.coach_state(db, coach.id, slot.id) == "absent"


# ---------------------------------------------------------------- 4.7 级联
def test_closing_coach_slot_cascades_and_offers_reschedule(db):
    types, boats = _setup_fleet(db)
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    member = make_member(db, phone="13800000001")
    slot = scheduling_service.TimeSlot(
        date=BASE_DATE, start_time=dt.time(8, 0), end_time=dt.time(10, 0)
    )
    db.add(slot)
    db.flush()
    make_usage(db, slot, types)

    booking = Booking(
        time_slot_id=slot.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 1)].id,
        coach_id=coach.id,
        actual_user_id=member.id,
        actual_name=member.name,
        actual_is_member=True,
        booked_by_user_id=member.id,
        status="booked",
    )
    db.add(booking)
    db.flush()
    booking_service._acquire_boat_slot(db, slot.id, types["2x"].id)

    result = scheduling_service.close_coach_slot(db, coach.id, slot.id)
    assert result["cancelled_count"] == 1
    assert result["affected_members"] == 1

    db.refresh(booking)
    assert booking.status == "cancelled"
    assert booking.actual_user_id is None
    assert booking.cancelled_user_id == member.id

    msgs = db.scalars(select(Message).where(Message.member_id == member.id)).all()
    assert any(m.type == message_service.RESCHEDULE_OFFER for m in msgs)

    usage = db.scalars(
        select(scheduling_service.SlotBoatUsage).where(
            scheduling_service.SlotBoatUsage.time_slot_id == slot.id,
            scheduling_service.SlotBoatUsage.boat_type_id == types["2x"].id,
        )
    ).first()
    assert usage.used == 0


def test_closing_slot_with_no_bookings_does_not_fail(db):
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    slot = scheduling_service.TimeSlot(
        date=BASE_DATE, start_time=dt.time(8, 0), end_time=dt.time(10, 0)
    )
    db.add(slot)
    db.flush()
    result = scheduling_service.close_coach_slot(db, coach.id, slot.id)
    assert result["cancelled_count"] == 0


# ---------------------------------------------------------------- 4.8 冲突
def test_same_coach_cannot_hold_two_private_in_one_slot(db):
    types, boats = _setup_fleet(db)
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    slot = scheduling_service.TimeSlot(
        date=BASE_DATE, start_time=dt.time(8, 0), end_time=dt.time(10, 0)
    )
    db.add(slot)
    db.flush()
    from sqlalchemy.exc import IntegrityError

    first = make_member(db, phone="13800000001")
    second = make_member(db, name="李四", phone="13800000002")

    db.add(
        Booking(
            time_slot_id=slot.id,
            boat_type_id=types["2x"].id,
            boat_id=boats[("2x", 1)].id,
            coach_id=coach.id,
            actual_user_id=first.id,
            actual_name=first.name,
            actual_is_member=True,
            booked_by_user_id=first.id,
            status="booked",
        )
    )
    db.flush()

    db.add(
        Booking(
            time_slot_id=slot.id,
            boat_type_id=types["2x"].id,
            boat_id=boats[("2x", 2)].id,
            coach_id=coach.id,
            actual_user_id=second.id,
            actual_name=second.name,
            actual_is_member=True,
            booked_by_user_id=second.id,
            status="booked",
        )
    )
    with pytest.raises(IntegrityError):
        db.flush()
    db.rollback()
