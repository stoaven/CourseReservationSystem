"""后台艇台账：新增与删除。"""

import datetime as dt

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.errors import Conflict, NotFound
from app.models import Boat, BoatUnavailability, Member
from app.services import scheduling as scheduling_service
from tests.factories import make_boat_types, make_boats, make_member

STAFF_PHONE = "13900000777"
STAFF_PASS = "s3cret-pass"


def _staff(db) -> Member:
    return make_member(db, name="运营甲", phone=STAFF_PHONE, role_bits=5)


def _login(client: TestClient, db) -> None:
    from app.security.password import hash_password

    staff = db.scalars(select(Member).where(Member.phone == STAFF_PHONE)).one()
    staff.password_hash = hash_password(STAFF_PASS)
    db.commit()
    resp = client.post(
        "/admin/login",
        data={"phone": STAFF_PHONE, "password": STAFF_PASS},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_create_boat_adds_ledger_and_recalc_capacity(client, db):
    types = make_boat_types(db)
    make_boats(db, types)
    _staff(db)
    db.commit()
    _login(client, db)

    resp = client.post(
        "/admin/boats/create",
        data={"code": "1x-99", "boat_type_id": types["1x"].id, "note": "新购"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    boat = db.scalars(select(Boat).where(Boat.code == "1x-99")).one()
    assert boat.boat_type_id == types["1x"].id
    assert boat.status == "in_service"
    db.refresh(types["1x"])
    assert types["1x"].capacity == 9  # 原 8 条 + 新增 1 条


def test_create_duplicate_code_rejected(client, db):
    types = make_boat_types(db)
    make_boats(db, types)
    _staff(db)
    db.commit()
    _login(client, db)

    resp = client.post(
        "/admin/boats/create",
        data={"code": "1x-01", "boat_type_id": types["1x"].id, "note": ""},
    )
    assert resp.status_code == 400
    assert "已存在" in resp.text
    assert len(db.scalars(select(Boat.id).where(Boat.code == "1x-01")).all()) == 1


def test_delete_boat_removes_ledger_and_unavailability(client, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    boat = boats[("1x", 1)]
    scheduling_service.set_boat_unavailable(db, boat.id, dt.date.today(), "维修")
    _staff(db)
    db.commit()
    _login(client, db)

    resp = client.post(f"/admin/boats/{boat.id}/delete", follow_redirects=False)
    assert resp.status_code == 303
    assert db.get(Boat, boat.id) is None
    assert not db.scalars(
        select(BoatUnavailability).where(BoatUnavailability.boat_id == boat.id)
    ).all()
    db.refresh(types["1x"])
    assert types["1x"].capacity == 7  # 原 8 条 - 删除 1 条


def test_delete_boat_with_active_booking_rejected(client, db):
    from app.models import Booking, TimeSlot

    types = make_boat_types(db)
    boats = make_boats(db, types)
    boat = boats[("1x", 1)]
    member = make_member(db, phone="13800000999")
    slot = TimeSlot(
        date=dt.date.today() + dt.timedelta(days=3),
        start_time=dt.time(8, 0),
        end_time=dt.time(10, 0),
    )
    db.add(slot)
    db.flush()
    db.add(
        Booking(
            time_slot_id=slot.id,
            boat_type_id=types["1x"].id,
            boat_id=boat.id,
            actual_user_id=member.id,
            booked_by_user_id=member.id,
            actual_name="占用者",
            actual_is_member=True,
            status="booked",
        )
    )
    _staff(db)
    db.commit()
    _login(client, db)

    resp = client.post(f"/admin/boats/{boat.id}/delete")
    assert resp.status_code == 400
    assert "进行中的预约" in resp.text
    assert db.get(Boat, boat.id) is not None


def test_service_delete_missing_boat(db):
    make_boat_types(db)
    try:
        scheduling_service.delete_boat(db, 99999)
        raise AssertionError("应当抛出 NotFound")
    except NotFound:
        pass


def test_service_create_empty_code(db):
    types = make_boat_types(db)
    try:
        scheduling_service.create_boat(db, "  ", types["1x"].id)
        raise AssertionError("应当抛出 Conflict")
    except Conflict:
        pass


def test_update_boat_renames_and_recalc(client, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    boat = boats[("1x", 1)]
    scheduling_service.update_boat(
        db, boat.id, "1x-11", types["2x"].id, "调拨"
    )
    db.refresh(boat)
    assert boat.code == "1x-11"
    assert boat.boat_type_id == types["2x"].id
    db.refresh(types["1x"])
    db.refresh(types["2x"])
    assert types["1x"].capacity == 7   # 1x 少一条
    assert types["2x"].capacity == 6   # 2x 多一条


def test_update_boat_duplicate_code_self_excluded(client, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    boat = boats[("1x", 1)]
    # 改成自己的编号（未变）应允许；改成他人编号应拒绝
    scheduling_service.update_boat(db, boat.id, "1x-01", types["1x"].id)
    try:
        scheduling_service.update_boat(db, boat.id, "1x-02", types["1x"].id)
        raise AssertionError("应当抛出 Conflict")
    except Conflict as e:
        assert "已存在" in str(e)


def test_update_boat_retire_recalc_capacity(client, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    boat = boats[("1x", 1)]
    scheduling_service.update_boat(
        db, boat.id, "1x-01", types["1x"].id, None, "retired"
    )
    db.refresh(boat)
    assert boat.status == "retired"
    db.refresh(types["1x"])
    assert types["1x"].capacity == 7  # 停用后不在册可用数减少


def test_update_boat_invalid_status_rejected(db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    boat = boats[("1x", 1)]
    try:
        scheduling_service.update_boat(
            db, boat.id, "1x-01", types["1x"].id, None, "bogus"
        )
        raise AssertionError("应当抛出 Conflict")
    except Conflict as e:
        assert "艇状态" in str(e)
