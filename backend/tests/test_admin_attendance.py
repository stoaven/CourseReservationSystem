"""管理端考勤接口：范围 + 统计 + 分组明细（含 allowed_actions），签到 / 标缺勤 / 取消。

覆盖：正常流、状态机防呆、艇位释放、消息通知、代约场景、取消后重新预约。
"""

import datetime as dt

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Booking, Message, SlotBoatUsage, TimeSlot
from app.services import booking as booking_service
from tests.factories import make_boat_types, make_boats, make_member, make_usage

DAY = dt.date.today() + dt.timedelta(days=3)
RANGE = {"start": DAY.isoformat(), "end": DAY.isoformat()}


def _world(db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = TimeSlot(date=DAY, start_time=dt.time(8, 0), end_time=dt.time(10, 0))
    db.add(slot)
    db.flush()
    make_usage(db, slot, types)
    member = make_member(db, phone="13800000001")
    member.safety_confirmed_at = dt.datetime.now()
    other = make_member(db, name="李四", phone="13800000002")
    other.safety_confirmed_at = dt.datetime.now()
    db.flush()
    return {"types": types, "boats": boats, "slot": slot, "member": member, "other": other}


def _book(db, world, actor, **kw):
    args = {
        "actor": actor,
        "time_slot_id": world["slot"].id,
        "boat_type_id": world["types"]["2x"].id,
    }
    args.update(kw)
    return booking_service.submit_booking(db, **args)


def _usage(db, world):
    return db.scalars(
        select(SlotBoatUsage).where(
            SlotBoatUsage.time_slot_id == world["slot"].id,
            SlotBoatUsage.boat_type_id == world["types"]["2x"].id,
        )
    ).first()


def _rows(data: dict) -> list[dict]:
    return [row for d in data["days"] for s in d["slots"] for row in s["rows"]]


# ---------- 读取 ----------


def test_report_groups_by_day_and_slot_with_counts(admin_client: TestClient, db):
    w = _world(db)
    later = TimeSlot(date=DAY, start_time=dt.time(10, 0), end_time=dt.time(12, 0))
    db.add(later)
    db.flush()
    make_usage(db, later, w["types"])
    first = _book(db, w, w["member"], time_slot_id=later.id)
    second = _book(db, w, w["member"], boat_id=w["boats"][("2x", 1)].id, seat_no=1)
    cancelled = _book(db, w, w["other"])
    db.commit()
    assert first["booking_id"] < second["booking_id"]  # 前置：id 序与时间序相反
    admin_client.post(f"/api/admin/attendance/{cancelled['booking_id']}/cancel")

    resp = admin_client.get("/api/admin/attendance", params=RANGE)
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert (data["start"], data["end"]) == (DAY.isoformat(), DAY.isoformat())
    assert data["counts"] == {
        "attended": 0,
        "absent": 0,
        "adjusted": 0,
        "booked": 2,
        "cancelled": 1,
    }
    assert [(d["date"], d["weekday_text"], d["count"]) for d in data["days"]] == [
        (DAY.isoformat(), "周" + "一二三四五六日"[DAY.weekday()], 2)
    ]
    slots = data["days"][0]["slots"]
    assert [(s["start_text"], s["end_text"], s["count"]) for s in slots] == [
        ("08:00", "10:00", 1),
        ("10:00", "12:00", 1),
    ]
    booked = slots[0]["rows"][0]
    assert booked == {
        "id": second["booking_id"],
        "member_name": w["member"].name,
        "course_type": "自由训练",
        "coach_name": "",
        "boat_type": "双人双桨",
        "boat_label": f"{w['boats'][('2x', 1)].code} · #1",
        "status": "booked",
        "status_text": "已预约",
        "checker_name": "",
        "created_at": db.get(Booking, second["booking_id"]).created_at.strftime(
            "%Y-%m-%d %H:%M:%S"
        ),
        "allowed_actions": ["checkin", "absent", "cancel"],
    }
    assert w["other"].name not in {r["member_name"] for r in _rows(data)}


def test_report_defaults_to_today_and_swaps_backwards_range(admin_client: TestClient, db):
    w = _world(db)
    _book(db, w, w["member"])
    db.commit()
    today = dt.date.today().isoformat()
    data = admin_client.get("/api/admin/attendance").json()["data"]
    assert (data["start"], data["end"]) == (today, today)
    assert data["days"] == []

    data = admin_client.get(
        "/api/admin/attendance",
        params={"start": (DAY + dt.timedelta(days=2)).isoformat(), "end": DAY.isoformat()},
    ).json()["data"]
    later_day = (DAY + dt.timedelta(days=2)).isoformat()
    assert (data["start"], data["end"]) == (DAY.isoformat(), later_day)
    assert len(_rows(data)) == 1


def test_private_lesson_row_shows_coach(admin_client: TestClient, db):
    w = _world(db)
    coach = make_member(db, name="王教练", phone="13900000111", is_coach=True)
    _book(db, w, w["member"], coach_id=coach.id)
    db.commit()
    row = _rows(admin_client.get("/api/admin/attendance", params=RANGE).json()["data"])[0]
    assert (row["course_type"], row["coach_name"]) == ("私教课", "王教练")


# ---------- 签到 ----------


def test_checkin_marks_attended_and_records_staff(admin_client: TestClient, db, admin_staff):
    w = _world(db)
    result = _book(db, w, w["member"])
    db.commit()
    resp = admin_client.post(f"/api/admin/attendance/{result['booking_id']}/checkin")
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {"status": "attended"}
    b = db.get(Booking, result["booking_id"])
    assert b.status == "attended"
    assert b.checked_in_by == admin_staff.id
    assert b.checked_in_at is not None

    data = admin_client.get("/api/admin/attendance", params=RANGE).json()["data"]
    row = _rows(data)[0]
    assert (row["status_text"], row["checker_name"]) == ("已签到", admin_staff.name)
    assert row["allowed_actions"] == ["absent"]
    assert data["counts"]["attended"] == 1


def test_checkin_rejects_cancelled(admin_client: TestClient, db):
    w = _world(db)
    result = _book(db, w, w["member"])
    booking_service.cancel_booking(db, db.get(Booking, result["booking_id"]))
    db.commit()
    resp = admin_client.post(f"/api/admin/attendance/{result['booking_id']}/checkin")
    assert resp.status_code == 400
    assert resp.json()["message"] == "该预约当前状态不可签到"


def test_checkin_rejects_twice(admin_client: TestClient, db):
    w = _world(db)
    result = _book(db, w, w["member"])
    db.commit()
    admin_client.post(f"/api/admin/attendance/{result['booking_id']}/checkin")
    resp = admin_client.post(f"/api/admin/attendance/{result['booking_id']}/checkin")
    assert resp.status_code == 400


# ---------- 缺勤 ----------


def test_mark_absent_records_status_and_staff(admin_client: TestClient, db, admin_staff):
    w = _world(db)
    result = _book(db, w, w["member"])
    db.commit()
    resp = admin_client.post(f"/api/admin/attendance/{result['booking_id']}/absent")
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {"status": "absent"}
    b = db.get(Booking, result["booking_id"])
    assert b.status == "absent"
    assert b.checked_in_by == admin_staff.id
    assert b.checked_in_at is not None

    data = admin_client.get("/api/admin/attendance", params=RANGE).json()["data"]
    assert data["counts"]["absent"] == 1
    assert _rows(data)[0]["allowed_actions"] == ["checkin"]


def test_absent_and_attended_can_correct_each_other(admin_client: TestClient, db):
    """点错了能改：缺勤 ↔ 已到可以互相改判。"""
    w = _world(db)
    bid = _book(db, w, w["member"])["booking_id"]
    db.commit()
    admin_client.post(f"/api/admin/attendance/{bid}/absent")
    admin_client.post(f"/api/admin/attendance/{bid}/checkin")
    db.expire_all()
    assert db.get(Booking, bid).status == "attended"

    admin_client.post(f"/api/admin/attendance/{bid}/absent")
    db.expire_all()
    assert db.get(Booking, bid).status == "absent"


def test_absent_rejects_cancelled_booking(admin_client: TestClient, db):
    w = _world(db)
    result = _book(db, w, w["member"])
    booking_service.cancel_booking(db, db.get(Booking, result["booking_id"]))
    db.commit()
    resp = admin_client.post(f"/api/admin/attendance/{result['booking_id']}/absent")
    assert resp.status_code == 400
    assert resp.json()["message"] == "该预约当前状态不可标记缺勤"


def test_missing_booking_is_404(admin_client: TestClient, db):
    for action in ("checkin", "absent", "cancel"):
        resp = admin_client.post(f"/api/admin/attendance/99999/{action}")
        assert resp.status_code == 404, action
        assert resp.json()["message"] == "预约不存在"


# ---------- 取消 ----------


def test_cancel_releases_boat_and_notifies_member(admin_client: TestClient, db, admin_staff):
    w = _world(db)
    result = _book(db, w, w["member"])
    db.commit()
    assert _usage(db, w).used == 1

    resp = admin_client.post(f"/api/admin/attendance/{result['booking_id']}/cancel")
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {"status": "cancelled"}
    b = db.get(Booking, result["booking_id"])
    assert b.status == "cancelled"
    assert b.boat_id is None  # 艇位释放
    assert b.cancelled_boat_id is not None  # 原艇号留档
    assert b.cancelled_by == admin_staff.id
    assert _usage(db, w).used == 0  # 库存归还
    msgs = db.scalars(
        select(Message).where(
            Message.member_id == w["member"].id, Message.type == "booking_cancelled"
        )
    ).all()
    assert len(msgs) == 1  # 会员收到取消通知


def test_cancel_proxy_booking_notifies_actual_user(admin_client: TestClient, db):
    """管理员取消代约：通知实际下水人，cancelled_user_id 留档。"""
    w = _world(db)
    result = _book(db, w, w["member"], actual_user_id=w["other"].id)
    db.commit()
    resp = admin_client.post(f"/api/admin/attendance/{result['booking_id']}/cancel")
    assert resp.status_code == 200, resp.text
    b = db.get(Booking, result["booking_id"])
    assert b.status == "cancelled"
    assert b.cancelled_user_id == w["other"].id
    assert len(db.scalars(select(Message).where(Message.member_id == w["other"].id)).all()) == 1


def test_cancel_rejects_attended(admin_client: TestClient, db):
    w = _world(db)
    result = _book(db, w, w["member"])
    db.commit()
    admin_client.post(f"/api/admin/attendance/{result['booking_id']}/checkin")
    resp = admin_client.post(f"/api/admin/attendance/{result['booking_id']}/cancel")
    assert resp.status_code == 400
    assert resp.json()["message"] == "该预约当前状态不可取消"


def test_cancel_then_rebook_same_slot_succeeds(db):
    """取消后：同会员同时段的唯一约束解除、库存归还，可重新预约。"""
    w = _world(db)
    result = _book(db, w, w["member"])
    booking_service.cancel_booking(db, db.get(Booking, result["booking_id"]))
    db.commit()
    again = _book(db, w, w["member"])
    assert again["requires_confirm"] is False
    assert _usage(db, w).used == 1
