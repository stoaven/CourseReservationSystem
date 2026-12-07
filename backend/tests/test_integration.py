"""Task 10.1 / 10.2：初始化数据与端到端集成测试。"""

import datetime as dt

from fastapi.testclient import TestClient
from sqlalchemy import func, select

from app.models import (
    Announcement,
    Boat,
    BoatType,
    ClubHours,
    Message,
    TimeSlot,
    Water,
)
from app.security.auth import issue_token
from app.seed import seed_all
from app.services import booking as booking_service
from app.services import messages as message_service
from tests.factories import make_member


# ---------------------------------------------------------------- 10.1 初始化
def test_seed_is_idempotent(db):
    seed_all(db, days=3)
    db.commit()
    assert db.scalar(select(func.count()).select_from(BoatType)) == 6
    assert db.scalar(select(func.count()).select_from(Boat)) == 19
    assert db.scalar(select(func.count()).select_from(Water)) == 1
    assert db.scalar(select(func.count()).select_from(ClubHours)) > 0

    second = seed_all(db, days=3)
    db.commit()
    assert db.scalar(select(func.count()).select_from(BoatType)) == 6
    assert db.scalar(select(func.count()).select_from(Boat)) == 19
    assert db.scalar(select(func.count()).select_from(Water)) == 1
    assert second["slots_created"] == 0


def test_seed_creates_fleet_with_expected_capacity(db):
    seed_all(db, days=1)
    db.commit()
    caps = {
        bt.code: bt.capacity
        for bt in db.scalars(select(BoatType)).all()
    }
    assert caps == {"1x": 8, "2x": 5, "2-": 1, "4x": 2, "4-": 1, "8+": 2}
    assert sum(caps.values()) == 19


def test_seed_creates_two_hour_slots_only(db):
    seed_all(db, days=2)
    db.commit()
    slots = db.scalars(select(TimeSlot)).all()
    assert slots
    for s in slots:
        minutes = (s.end_time.hour * 60 + s.end_time.minute) - (
            s.start_time.hour * 60 + s.start_time.minute
        )
        assert minutes == 120


def test_seed_sets_policies(db):
    seed_all(db, days=1)
    db.commit()
    free = booking_service.get_policy(db, "free")
    private = booking_service.get_policy(db, "private")
    assert free.min_lead_hours == 2
    assert free.cancel_deadline_hours == 4
    assert private.min_lead_hours == 24


# ---------------------------------------------------------------- 10.2 端到端
def _member(db, name, phone, is_coach=False):
    m = make_member(db, name=name, phone=phone, is_coach=is_coach)
    m.safety_confirmed_at = dt.datetime.now()
    db.flush()
    return m


def test_end_to_end_member_books_then_coach_checks_in(client: TestClient, db):
    """会员约课 → 教练点名核销 → 会员看到出勤结果。"""
    types = {bt.code: bt for bt in db.scalars(select(BoatType)).all()} if False else None
    # 准备艇池与时段
    from tests.factories import make_boat_types, make_boats, make_usage

    types = make_boat_types(db)
    make_boats(db, types)
    slot = TimeSlot(
        date=dt.date.today() + dt.timedelta(days=3),
        start_time=dt.time(8, 0),
        end_time=dt.time(10, 0),
    )
    db.add(slot)
    db.flush()
    make_usage(db, slot, types)

    member = _member(db, "张三", "13800000001")
    coach = _member(db, "王教练", "13900000001", is_coach=True)
    db.commit()

    member_token = {"Authorization": f"Bearer {issue_token(member)}"}
    coach_token = {"Authorization": f"Bearer {issue_token(coach)}"}

    # 1. 会员查看可约时段与艇型余量
    slots_resp = client.get(
        "/api/booking/slots",
        params={"date": slot.date.isoformat()},
        headers=member_token,
    )
    assert slots_resp.status_code == 200
    assert any(s["id"] == slot.id for s in slots_resp.json()["data"]["items"])

    types_resp = client.get(
        "/api/booking/boat-types",
        params={"slot_id": slot.id},
        headers=member_token,
    )
    two_x = next(t for t in types_resp.json()["data"]["items"] if t["code"] == "2x")
    assert two_x["remaining"] == 5

    # 2. 会员约课
    book_resp = client.post(
        "/api/booking",
        json={"time_slot_id": slot.id, "boat_type_id": types["2x"].id},
        headers=member_token,
    )
    assert book_resp.status_code == 200, book_resp.text
    booking_id = book_resp.json()["data"]["booking_id"]

    # 3. 教练的每日预约列表里能看到
    daily = client.get(
        "/api/schedule/daily",
        params={"date": slot.date.isoformat()},
        headers=coach_token,
    )
    assert daily.status_code == 200
    assert any(i["id"] == booking_id for i in daily.json()["data"]["items"])

    # 4. 教练点名（按艇分组）
    roll = client.get(
        f"/api/coach/slots/{slot.id}/rollcall", headers=coach_token
    )
    assert roll.status_code == 200, roll.text
    boats = roll.json()["data"]["boats"]
    assert len(boats) == 1
    assert boats[0]["bookings"][0]["actual_name"] == "张三"

    # 时间推进：课次进入开始前 60 分钟的签到窗口（模拟时间流逝）
    slot.date = dt.date.today()
    slot.start_time = (
        dt.datetime.now() + dt.timedelta(minutes=30)
    ).time().replace(second=0, microsecond=0)
    slot.end_time = (
        dt.datetime.now() + dt.timedelta(minutes=150)
    ).time().replace(second=0, microsecond=0)
    db.commit()

    # 5. 教练标记签到
    mark = client.post(
        f"/api/coach/bookings/{booking_id}/checkin",
        json={"status": "attended"},
        headers=coach_token,
    )
    assert mark.status_code == 200

    # 6. 会员在"我的约课"里看到已签到（课次已被推进到今天，落在"今天"组）
    mine = client.get("/api/booking/mine", headers=member_token)
    assert mine.status_code == 200
    groups = {g["key"]: g["items"] for g in mine.json()["data"]["groups"]}
    item = next(i for g in groups.values() for i in g if i["id"] == booking_id)
    assert item["status_text"] == "已签到"


def test_end_to_end_coach_bulk_cancel_notifies_members(client: TestClient, db):
    """教练批量取消 → 会员收到公告与合并后的系统消息。"""
    from tests.factories import make_boat_types, make_boats, make_usage

    types = make_boat_types(db)
    make_boats(db, types)
    slot = TimeSlot(
        date=dt.date.today() + dt.timedelta(days=3),
        start_time=dt.time(8, 0),
        end_time=dt.time(10, 0),
    )
    db.add(slot)
    db.flush()
    make_usage(db, slot, types)

    members = [_member(db, f"会员{i}", f"1380000{i:02d}") for i in range(3)]
    coach = _member(db, "王教练", "13900000001", is_coach=True)
    db.commit()

    member_token = {"Authorization": f"Bearer {issue_token(members[0])}"}
    coach_token = {"Authorization": f"Bearer {issue_token(coach)}"}

    booking_ids = []
    for m in members:
        resp = client.post(
            "/api/booking",
            json={"time_slot_id": slot.id, "boat_type_id": types["2x"].id},
            headers={"Authorization": f"Bearer {issue_token(m)}"},
        )
        booking_ids.append(resp.json()["data"]["booking_id"])

    # 教练批量取消 + 联动公告
    cancel = client.post(
        "/api/coach/bookings/cancel",
        json={
            "booking_ids": booking_ids,
            "reason": "天气原因",
            "publish_announcement": True,
            "announcement_title": "3月8日全日课程取消",
            "announcement_body": "因大风封航，全天课程取消。",
        },
        headers=coach_token,
    )
    assert cancel.status_code == 200, cancel.text
    assert cancel.json()["data"]["affected_members"] == 3

    # 每位会员收到一条系统消息
    for m in members:
        msgs = db.scalars(select(Message).where(Message.member_id == m.id)).all()
        cancelled = [
            x for x in msgs if x.type == message_service.BOOKING_CANCELLED
        ]
        assert len(cancelled) == 1

    # 公告板上有停训公告
    anns = db.scalars(select(Announcement)).all()
    assert any(a.title == "3月8日全日课程取消" for a in anns)

    # 会员在消息中心能看到
    msgs_resp = client.get("/api/messages", headers=member_token)
    assert msgs_resp.status_code == 200
    assert any(
        i["type"] == message_service.BOOKING_CANCELLED
        for i in msgs_resp.json()["data"]["items"]
    )

    # 艇位已释放
    availability = booking_service.slot_availability(db, slot)
    two_x = next(i for i in availability["items"] if i["code"] == "2x")
    assert two_x["remaining"] == 5
