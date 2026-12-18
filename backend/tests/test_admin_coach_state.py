"""管理端教练档期接口：范围矩阵读取、单个时段设置（不在场级联取消）、全天批量。"""

import datetime as dt

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Message, SlotBoatUsage, TimeSlot
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service
from tests.factories import make_boat_types, make_boats, make_booking, make_member, make_usage

DAY = dt.date.today() + dt.timedelta(days=3)


def _setup(db):
    """两个教练 + 两个时间片 + 王教练在片 A 有两节已约私教。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot_a = TimeSlot(date=DAY, start_time=dt.time(8, 0), end_time=dt.time(10, 0))
    slot_b = TimeSlot(date=DAY, start_time=dt.time(10, 0), end_time=dt.time(12, 0))
    db.add_all([slot_a, slot_b])
    db.flush()
    make_usage(db, slot_a, types)
    make_usage(db, slot_b, types)

    coach = make_member(db, name="王教练", phone="13900000111", role_bits=3)
    other_coach = make_member(db, name="李教练", phone="13900000112", is_coach=True)
    students = [make_member(db, name=f"学员{i}", phone=f"1380000012{i}") for i in (0, 1)]
    bookings = []
    for student, boat_no in zip(students, (1, 2), strict=True):
        bookings.append(
            make_booking(
                db,
                time_slot_id=slot_a.id,
                boat_type_id=types["2x"].id,
                boat_id=boats[("2x", boat_no)].id,
                seat_no=1,
                coach_id=coach.id,
                actual_user_id=student.id,
                actual_name=student.name,
                actual_is_member=True,
                booked_by_user_id=student.id,
                status="booked",
            )
        )
        booking_service._acquire_boat_slot(db, slot_a.id, types["2x"].id)
    db.commit()
    return {
        "coach": coach,
        "other_coach": other_coach,
        "students": students,
        "slot_a": slot_a,
        "slot_b": slot_b,
        "bookings": bookings,
        "types": types,
    }


# ---------- 读取 ----------


def test_matrix_defaults_to_today_with_all_coaches_available(admin_client: TestClient, db):
    coach = make_member(db, name="教练甲", phone="13900000121", is_coach=True)
    plain = make_member(db, name="普通会员", phone="13800000122")
    slot = TimeSlot(date=dt.date.today(), start_time=dt.time(8, 0), end_time=dt.time(10, 0))
    other_day = TimeSlot(date=DAY, start_time=dt.time(8, 0), end_time=dt.time(10, 0))
    db.add_all([slot, other_day])
    db.commit()

    resp = admin_client.get("/api/admin/coaches")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert (data["start"], data["end"]) == (dt.date.today().isoformat(),) * 2
    assert data["coaches"] == [{"id": coach.id, "name": "教练甲"}]
    assert data["days"] == [
        {
            "date": dt.date.today().isoformat(),
            "slots": [{"id": slot.id, "start_text": "08:00", "end_text": "10:00"}],
        }
    ]
    # 普通会员不在矩阵里；没设置的格子是「可约」
    assert data["states"] == {str(coach.id): {str(slot.id): "available"}}
    assert str(plain.id) not in data["states"]


def test_matrix_range_is_swapped_when_end_precedes_start(admin_client: TestClient, db):
    world = _setup(db)
    start = (DAY + dt.timedelta(days=2)).isoformat()
    end = (DAY - dt.timedelta(days=2)).isoformat()
    data = admin_client.get(
        "/api/admin/coaches", params={"start": start, "end": end}
    ).json()["data"]
    assert (data["start"], data["end"]) == (end, start)
    assert [d["date"] for d in data["days"]] == [DAY.isoformat()]
    assert [c["id"] for c in data["coaches"]] == sorted(
        [world["coach"].id, world["other_coach"].id]
    )
    assert set(data["states"]) == {str(world["coach"].id), str(world["other_coach"].id)}


def test_matrix_shows_explicit_state(admin_client: TestClient, db):
    world = _setup(db)
    scheduling_service.set_coach_state(db, world["coach"].id, world["slot_b"].id, "absent")
    db.commit()
    data = admin_client.get("/api/admin/coaches", params={"start": DAY.isoformat()}).json()["data"]
    assert data["states"][str(world["coach"].id)] == {
        str(world["slot_a"].id): "available",
        str(world["slot_b"].id): "absent",
    }


def test_matrix_counts_booked_private_lessons_per_cell(admin_client: TestClient, db):
    """前端据此决定设「不在场」前要不要弹确认框：只数已预约的私教，按教练 × 时间片。"""
    world = _setup(db)
    data = admin_client.get("/api/admin/coaches", params={"start": DAY.isoformat()}).json()["data"]
    coach = str(world["coach"].id)
    # 只列有预约的格子，没有的由前端当作 0
    assert data["private_counts"] == {coach: {str(world["slot_a"].id): 2}}
    assert str(world["other_coach"].id) not in data["private_counts"]

    world["bookings"][0].status = "cancelled"
    db.commit()
    data = admin_client.get("/api/admin/coaches", params={"start": DAY.isoformat()}).json()["data"]
    assert data["private_counts"][coach][str(world["slot_a"].id)] == 1


# ---------- 单个时段 ----------


def test_set_single_slot_state_only_touches_that_slot(admin_client: TestClient, db):
    world = _setup(db)
    resp = admin_client.put(
        f"/api/admin/coaches/{world['coach'].id}/slots",
        json={"time_slot_id": world["slot_b"].id, "state": "present_only"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {
        "state": "present_only",
        "cancelled_count": 0,
        "affected_members": 0,
    }
    assert (
        scheduling_service.coach_state(db, world["coach"].id, world["slot_a"].id)
        == "available"
    )


def test_absent_cascades_private_bookings_and_notifies(admin_client: TestClient, db):
    """管理员把教练设为不在场 → 该片两节私教被取消、两位会员各收到一条改约消息。"""
    world = _setup(db)
    resp = admin_client.put(
        f"/api/admin/coaches/{world['coach'].id}/slots",
        json={"time_slot_id": world["slot_a"].id, "state": "absent"},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {
        "state": "absent",
        "cancelled_count": 2,
        "affected_members": 2,
    }

    for b in world["bookings"]:
        db.refresh(b)
        assert b.status == "cancelled"
        assert b.boat_id is None
        assert b.cancelled_boat_id is not None
    for student in world["students"]:
        msgs = db.scalars(select(Message).where(Message.member_id == student.id)).all()
        assert [(m.type, m.title) for m in msgs] == [
            ("reschedule_offer", "教练关闭了时段，请改约")
        ]
    usage = db.scalars(
        select(SlotBoatUsage).where(
            SlotBoatUsage.time_slot_id == world["slot_a"].id,
            SlotBoatUsage.boat_type_id == world["types"]["2x"].id,
        )
    ).one()
    assert usage.used == 0


def test_switching_back_to_available_cancels_nothing(admin_client: TestClient, db):
    world = _setup(db)
    slot = world["slot_b"]
    admin_client.put(
        f"/api/admin/coaches/{world['coach'].id}/slots",
        json={"time_slot_id": slot.id, "state": "absent"},
    )
    resp = admin_client.put(
        f"/api/admin/coaches/{world['coach'].id}/slots",
        json={"time_slot_id": slot.id, "state": "available"},
    )
    assert resp.status_code == 200
    assert resp.json()["data"]["cancelled_count"] == 0
    assert scheduling_service.coach_state(db, world["coach"].id, slot.id) == "available"
    for b in world["bookings"]:
        db.refresh(b)
        assert b.status == "booked"
    assert not db.scalars(select(Message)).all()


def test_unknown_state_is_400(admin_client: TestClient, db):
    world = _setup(db)
    resp = admin_client.put(
        f"/api/admin/coaches/{world['coach'].id}/slots",
        json={"time_slot_id": world["slot_b"].id, "state": "bogus"},
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "未知的状态"
    assert (
        scheduling_service.coach_state(db, world["coach"].id, world["slot_b"].id)
        == "available"
    )


# ---------- 全天批量 ----------


def test_bulk_absent_for_the_day_cascades_too(admin_client: TestClient, db):
    world = _setup(db)
    slot_c = TimeSlot(date=DAY, start_time=dt.time(14, 0), end_time=dt.time(16, 0))
    db.add(slot_c)
    db.commit()

    resp = admin_client.post(
        f"/api/admin/coaches/{world['coach'].id}/presence",
        json={"date": DAY.isoformat(), "present": False},
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {"updated": 3}
    for slot in (world["slot_a"], world["slot_b"], slot_c):
        assert scheduling_service.coach_state(db, world["coach"].id, slot.id) == "absent"
    for b in world["bookings"]:
        db.refresh(b)
        assert b.status == "cancelled"
    # 别的教练不受影响
    assert (
        scheduling_service.coach_state(db, world["other_coach"].id, world["slot_a"].id)
        == "available"
    )


def test_bulk_present_resets_every_slot(admin_client: TestClient, db):
    world = _setup(db)
    scheduling_service.bulk_set_presence(db, DAY, [world["coach"].id], False)
    db.commit()
    resp = admin_client.post(
        f"/api/admin/coaches/{world['coach'].id}/presence",
        json={"date": DAY.isoformat(), "present": True},
    )
    assert resp.status_code == 200
    assert resp.json()["data"] == {"updated": 2}
    for slot in (world["slot_a"], world["slot_b"]):
        assert scheduling_service.coach_state(db, world["coach"].id, slot.id) == "available"


def test_bulk_presence_with_malformed_date_is_400(admin_client: TestClient, db):
    resp = admin_client.post("/api/admin/coaches/1/presence", json={"date": "2026-13-45"})
    assert resp.status_code == 400
    assert resp.json()["message"] == "日期格式不对，应为 YYYY-MM-DD"
