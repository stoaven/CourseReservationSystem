"""首页接口：今日统计、按时间段分组的今日明细、今日可预约时段。"""

import datetime as dt

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.services import booking as booking_service
from tests.factories import make_boat_types, make_boats, make_booking, make_member


def _slot(db: Session, day, start, end):
    from app.models import TimeSlot

    s = TimeSlot(date=day, start_time=start, end_time=end)
    db.add(s)
    db.flush()
    return s


def test_dashboard_counts_and_groups_today(admin_client: TestClient, db):
    """今天的两个时段：08:00 有 1 条有效 + 2 条已取消；10:00 只有 2 条已取消。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    day = dt.date.today()
    s1 = _slot(db, day, dt.time(8, 0), dt.time(10, 0))
    s2 = _slot(db, day, dt.time(10, 0), dt.time(12, 0))
    _slot(db, day, dt.time(14, 0), dt.time(16, 0))  # 没有任何预约
    people = [
        make_member(db, name=f"今日会员{i}", phone=phone)
        for i, phone in enumerate(("13800000031", "13800000032", "13800000033"))
    ]

    def book(slot, member, boat_no, seat):
        return make_booking(
            db,
            time_slot_id=slot.id,
            boat_type_id=types["2x"].id,
            boat_id=boats[("2x", boat_no)].id,
            seat_no=seat,
            actual_user_id=member.id,
            actual_name=member.name,
            booked_by_user_id=member.id,
            status="booked",
        )

    kept = book(s1, people[0], 1, 1)
    for slot, member, boat_no, seat in (
        (s1, people[1], 1, 2),
        (s1, people[2], 2, 1),
        (s2, people[0], 1, 1),
        (s2, people[1], 2, 1),
    ):
        b = book(slot, member, boat_no, seat)
        booking_service.cancel_booking(db, b)
    db.commit()

    resp = admin_client.get("/api/admin/dashboard")
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["stats"] == {
        "booking_count": 1,
        "slot_count": 3,
        "boat_count": len(boats),
        "member_count": 4,  # 3 位会员 + 管理员
        "unread": 0,
    }
    assert [(s["start_text"], s["end_text"]) for s in data["slots"]] == [
        ("08:00", "10:00"),
        ("10:00", "12:00"),
        ("14:00", "16:00"),
    ]
    # 没有预约的时间片不进明细
    assert [(g["slot"]["start_text"], g["slot"]["end_text"]) for g in data["groups"]] == [
        ("08:00", "10:00"),
        ("10:00", "12:00"),
    ]
    g1, g2 = data["groups"]
    assert (g1["active_count"], g1["cancelled_count"]) == (1, 2)
    assert (g2["active_count"], g2["cancelled_count"]) == (0, 2)
    # 组内按艇号、座位号、预约 ID 排序
    assert [(r["boat_code"], r["seat_no"]) for r in g1["rows"]] == [
        ("2x-01", 1),
        ("2x-01", 2),
        ("2x-02", 1),
    ]
    assert [r["status_text"] for r in g1["rows"]] == ["已预约", "已取消", "已取消"]
    assert g1["rows"][0]["member_name"] == "今日会员0"
    assert g1["rows"][0]["course_type"] == "自由训练"
    assert g1["rows"][0]["boat_type"] == "双人双桨"
    assert g1["rows"][0]["create_time"] == kept.created_at.strftime("%Y-%m-%d %H:%M:%S")
    assert "None" not in resp.text


def test_dashboard_orders_rows_by_boat_code_then_seat(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    day = dt.date.today()
    slot = _slot(db, day, dt.time(8, 0), dt.time(10, 0))
    people = [make_member(db, phone=f"1380000004{i}") for i in range(3)]
    # 先建 8+ 的预约，再建 2x 的：结果仍按艇号排
    for member, (code, no), seat in zip(
        people, (("8+", 1), ("2x", 1), ("2x", 1)), (1, 2, 1), strict=True
    ):
        make_booking(
            db,
            time_slot_id=slot.id,
            boat_type_id=types[code].id,
            boat_id=boats[(code, no)].id,
            seat_no=seat,
            actual_user_id=member.id,
            actual_name=member.name,
            booked_by_user_id=member.id,
            status="booked",
        )
    db.commit()
    data = admin_client.get("/api/admin/dashboard").json()["data"]
    assert [(r["boat_code"], r["seat_no"]) for r in data["groups"][0]["rows"]] == [
        ("2x-01", 1),
        ("2x-01", 2),
        ("8+-01", 1),
    ]


def test_dashboard_with_no_slots_today(admin_client: TestClient, db):
    data = admin_client.get("/api/admin/dashboard").json()["data"]
    assert data["slots"] == [] and data["groups"] == []
    assert data["stats"]["slot_count"] == 0 and data["stats"]["booking_count"] == 0
