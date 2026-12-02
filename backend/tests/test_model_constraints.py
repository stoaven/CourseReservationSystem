"""Task 2.7：数据层的一致性约束。

这些约束是并发防超卖的最后一道防线，必须由数据库强制。
"""

import datetime as dt

import pytest
from sqlalchemy.exc import IntegrityError

from tests.factories import (
    make_boat_types,
    make_boats,
    make_booking,
    make_member,
    make_slot,
)


def test_booking_rejects_two_bookings_of_same_member_in_same_slot(db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db)
    member = make_member(db)

    make_booking(
        db,
        time_slot_id=slot.id,
        boat_type_id=types["4x"].id,
        boat_id=boats[("4x", 1)].id,
        actual_user_id=member.id,
        actual_name=member.name,
        actual_is_member=True,
        booked_by_user_id=member.id,
    )
    db.commit()

    with pytest.raises(IntegrityError):
        make_booking(
            db,
            time_slot_id=slot.id,
            boat_type_id=types["2x"].id,
            boat_id=boats[("2x", 1)].id,
            actual_user_id=member.id,
            actual_name=member.name,
            actual_is_member=True,
            booked_by_user_id=member.id,
        )
        db.commit()
    db.rollback()


def test_booking_rejects_same_boat_twice_in_same_slot(db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")

    make_booking(
        db,
        time_slot_id=slot.id,
        boat_type_id=types["4x"].id,
        boat_id=boats[("4x", 1)].id,
        actual_user_id=a.id,
        actual_name=a.name,
        actual_is_member=True,
        booked_by_user_id=a.id,
    )
    db.commit()

    with pytest.raises(IntegrityError):
        make_booking(
            db,
            time_slot_id=slot.id,
            boat_type_id=types["4x"].id,
            boat_id=boats[("4x", 1)].id,
            actual_user_id=b.id,
            actual_name=b.name,
            actual_is_member=True,
            booked_by_user_id=b.id,
        )
        db.commit()
    db.rollback()


def test_same_coach_cannot_take_two_private_lessons_in_same_slot(db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db)
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")

    make_booking(
        db,
        time_slot_id=slot.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 1)].id,
        coach_id=coach.id,
        actual_user_id=a.id,
        actual_name=a.name,
        actual_is_member=True,
        booked_by_user_id=a.id,
    )
    db.commit()

    with pytest.raises(IntegrityError):
        make_booking(
            db,
            time_slot_id=slot.id,
            boat_type_id=types["2x"].id,
            boat_id=boats[("2x", 2)].id,
            coach_id=coach.id,
            actual_user_id=b.id,
            actual_name=b.name,
            actual_is_member=True,
            booked_by_user_id=b.id,
        )
        db.commit()
    db.rollback()


def test_free_training_has_no_coach_constraint(db):
    """自由训练没有教练，同一时间片可以有多条自由训练预约。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")

    for i, member in enumerate([a, b], start=1):
        make_booking(
            db,
            time_slot_id=slot.id,
            boat_type_id=types["1x"].id,
            boat_id=boats[("1x", i)].id,
            actual_user_id=member.id,
            actual_name=member.name,
            actual_is_member=True,
            booked_by_user_id=member.id,
        )
    db.commit()

    from sqlalchemy import select

    from app.models import Booking

    rows = db.scalars(select(Booking).where(Booking.time_slot_id == slot.id)).all()
    assert len(rows) == 2
    assert all(r.coach_id is None for r in rows)
    assert {r.kind for r in rows} == {"free"}


def test_booking_kind_is_private_when_coach_set(db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db)
    coach = make_member(db, name="王教练", phone="13900000001", is_coach=True)
    a = make_member(db, phone="13800000001")

    b = make_booking(
        db,
        time_slot_id=slot.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 1)].id,
        coach_id=coach.id,
        actual_user_id=a.id,
        actual_name=a.name,
        actual_is_member=True,
        booked_by_user_id=a.id,
    )
    assert b.kind == "private"


def test_member_id_number_hash_is_unique(db):
    from sqlalchemy.exc import IntegrityError as IE

    from app.models import Member

    m1 = Member(
        name="张三", id_type="id_card", id_number_enc="e1", id_number_hash="same-hash",
        phone="13800000001", membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2026, 12, 31), status="active",
    )
    db.add(m1)
    db.commit()

    m2 = Member(
        name="李四", id_type="id_card", id_number_enc="e2", id_number_hash="same-hash",
        phone="13800000002", membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2026, 12, 31), status="active",
    )
    db.add(m2)
    with pytest.raises(IE):
        db.commit()
    db.rollback()
