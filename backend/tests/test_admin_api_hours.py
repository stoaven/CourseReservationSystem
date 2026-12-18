"""管理端时间范围接口：三层窗口读取、新增 / 删除窗口与例外、生成与删除时间片。"""

import datetime as dt

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import ClubHours, ClubHoursException, CoachSlotState, SlotBoatUsage, TimeSlot
from app.services import booking as booking_service
from app.services import scheduling as scheduling_service
from tests.factories import make_boat_types, make_booking, make_member, make_slot, make_usage

TODAY = dt.date.today()
# 都是周一
JAN_RANGE = (dt.date(2026, 1, 5), dt.date(2026, 1, 26))


def _window(admin_client: TestClient, **overrides) -> dict:
    payload = {"weekday": 0, "start_time": "08:00", "end_time": "12:00", **overrides}
    return admin_client.post("/api/admin/club-hours", json=payload)


def _exception(admin_client: TestClient, **overrides):
    payload = {"date": TODAY.isoformat(), "mode": "closed", **overrides}
    return admin_client.post("/api/admin/club-hours/exceptions", json=payload)


# ---------- 读取 ----------


def test_hours_returns_three_layers_and_upcoming_slots(admin_client: TestClient, db):
    types = make_boat_types(db)
    permanent = scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(12, 0))
    permanent.enabled = False
    dated = scheduling_service.set_club_hours(
        db, 2, dt.time(14, 0), dt.time(16, 0), valid_from=JAN_RANGE[0], valid_to=JAN_RANGE[1]
    )
    closed = scheduling_service.set_exception(db, TODAY + dt.timedelta(days=1), "closed")
    extra = scheduling_service.set_exception(
        db, TODAY + dt.timedelta(days=2), "extra", dt.time(18, 0), dt.time(20, 0)
    )
    past_slot = make_slot(db, date=TODAY - dt.timedelta(days=1))
    make_usage(db, past_slot, types)
    kept = make_slot(db, date=TODAY + dt.timedelta(days=6))
    make_usage(db, kept, types)
    db.commit()

    resp = admin_client.get("/api/admin/hours")
    assert resp.status_code == 200
    data = resp.json()["data"]

    assert [g["weekday"] for g in data["weekly"]] == list(range(7))
    monday = data["weekly"][0]
    assert monday["weekday_text"] == "周一"
    assert monday["windows"] == [
        {"id": permanent.id, "start_time": "08:00", "end_time": "12:00", "enabled": False}
    ]
    assert monday["enabled"] is False
    assert data["weekly"][3]["windows"] == [] and data["weekly"][3]["enabled"] is False

    assert data["dated"] == [
        {
            "id": dated.id,
            "weekday": 2,
            "weekday_text": "周三",
            "start_time": "14:00",
            "end_time": "16:00",
            "enabled": True,
            "valid_from": JAN_RANGE[0].isoformat(),
            "valid_to": JAN_RANGE[1].isoformat(),
        }
    ]
    assert data["exceptions"] == [
        {
            "id": closed.id,
            "date": (TODAY + dt.timedelta(days=1)).isoformat(),
            "mode": "closed",
            "mode_text": "关闭当日",
            "start_time": None,
            "end_time": None,
        },
        {
            "id": extra.id,
            "date": (TODAY + dt.timedelta(days=2)).isoformat(),
            "mode": "extra",
            "mode_text": "加开时段",
            "start_time": "18:00",
            "end_time": "20:00",
        },
    ]

    # 未来七天：只含今天起的；没有已预约的标为可删
    assert [(d["date"], [s["id"] for s in d["slots"]]) for d in data["slot_days"]] == [
        (kept.date.isoformat(), [kept.id])
    ]
    assert data["slot_days"][0]["slots"][0] == {
        "id": kept.id,
        "start_text": "08:00",
        "end_text": "10:00",
        "deletable": True,
        "active_bookings": 0,
    }


def test_upcoming_slot_is_not_deletable_while_booked(admin_client: TestClient, db):
    types = make_boat_types(db)
    slot = make_slot(db, date=TODAY)
    make_usage(db, slot, types)
    member = make_member(db, phone="13800000101")
    other = make_member(db, phone="13800000102")

    def book(m, seat):
        return make_booking(
            db,
            time_slot_id=slot.id,
            boat_type_id=types["2x"].id,
            seat_no=seat,
            actual_user_id=m.id,
            actual_name=m.name,
            booked_by_user_id=m.id,
            status="booked",
        )

    kept = book(member, 1)
    gone = book(other, 2)
    booking_service.cancel_booking(db, gone)
    db.commit()

    data = admin_client.get("/api/admin/hours").json()["data"]
    today_slots = next(d for d in data["slot_days"] if d["date"] == TODAY.isoformat())
    assert today_slots["slots"][0]["deletable"] is False
    assert today_slots["slots"][0]["active_bookings"] == 1

    booking_service.cancel_booking(db, kept)
    db.commit()
    data = admin_client.get("/api/admin/hours").json()["data"]
    today_slots = next(d for d in data["slot_days"] if d["date"] == TODAY.isoformat())
    assert today_slots["slots"][0]["deletable"] is True


# ---------- 新增窗口 ----------


def test_create_window_rejects_non_multiple_of_two_hours(admin_client: TestClient, db):
    resp = _window(admin_client, end_time="09:30")
    assert resp.status_code == 400
    assert resp.json()["message"] == "窗口时长必须为 2 小时的整数倍"
    assert db.scalars(select(ClubHours)).all() == []


def test_create_permanent_window(admin_client: TestClient, db):
    resp = _window(admin_client)
    assert resp.status_code == 200, resp.text
    row = db.scalars(select(ClubHours)).one()
    assert resp.json()["data"] == {"id": row.id}
    assert row.valid_from is None and row.valid_to is None


def test_create_dated_window(admin_client: TestClient, db):
    resp = _window(
        admin_client, valid_from=JAN_RANGE[0].isoformat(), valid_to=JAN_RANGE[1].isoformat()
    )
    assert resp.status_code == 200, resp.text
    row = db.scalars(select(ClubHours)).one()
    assert (row.valid_from, row.valid_to) == JAN_RANGE


def test_create_window_with_backwards_or_half_range_is_400(admin_client: TestClient, db):
    resp = _window(
        admin_client, valid_from="2026-06-01", valid_to="2026-05-01"
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "生效结束日期不能早于开始日期"

    resp = _window(admin_client, valid_from="2026-06-01")
    assert resp.status_code == 400
    assert "生效起止" in resp.json()["message"]
    assert db.scalars(select(ClubHours)).all() == []


def test_dated_window_cannot_take_over_permanent_one(admin_client: TestClient, db):
    permanent = scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(12, 0))
    db.commit()

    resp = _window(
        admin_client,
        end_time="10:00",
        valid_from=JAN_RANGE[0].isoformat(),
        valid_to=JAN_RANGE[1].isoformat(),
    )
    assert resp.status_code == 409
    assert "周一 已有长期窗口 08:00–12:00" in resp.json()["message"]
    db.refresh(permanent)
    assert permanent.end_time == dt.time(12, 0)


def test_same_start_same_dates_edits_end_time(admin_client: TestClient, db):
    _window(admin_client, valid_from=JAN_RANGE[0].isoformat(), valid_to=JAN_RANGE[1].isoformat())
    resp = _window(
        admin_client,
        end_time="14:00",
        valid_from=JAN_RANGE[0].isoformat(),
        valid_to=JAN_RANGE[1].isoformat(),
    )
    assert resp.status_code == 200
    row = db.scalars(select(ClubHours)).one()
    assert row.end_time == dt.time(14, 0)


def test_create_window_with_bad_weekday_is_422(admin_client: TestClient, db):
    assert _window(admin_client, weekday=7).status_code == 422


# ---------- 新增例外 ----------


def test_create_exception(admin_client: TestClient, db):
    resp = _exception(admin_client)
    assert resp.status_code == 200
    row = db.scalars(select(ClubHoursException)).one()
    assert (row.date, row.mode) == (TODAY, "closed")
    resp = _exception(
        admin_client, date=(TODAY + dt.timedelta(days=1)).isoformat(), mode="extra",
        start_time="18:00", end_time="20:00",
    )
    assert resp.status_code == 200, resp.text


def test_extra_exception_without_times_is_400(admin_client: TestClient, db):
    resp = _exception(admin_client, mode="extra")
    assert resp.status_code == 400
    assert resp.json()["message"] == "加开时段必须指定起止时间"


def test_exception_with_unknown_mode_is_400(admin_client: TestClient, db):
    resp = _exception(admin_client, mode="bogus")
    assert resp.status_code == 400
    assert resp.json()["message"] == "例外类型只能是 closed 或 extra"


# ---------- 删除 ----------


def test_delete_window_and_exception(admin_client: TestClient, db):
    window = scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(12, 0))
    exception = scheduling_service.set_exception(db, TODAY, "closed")
    db.commit()

    assert admin_client.delete(f"/api/admin/club-hours/{window.id}").status_code == 200
    resp = admin_client.delete(f"/api/admin/club-hours/exceptions/{exception.id}")
    assert resp.status_code == 200
    assert db.scalars(select(ClubHours)).all() == []
    assert db.scalars(select(ClubHoursException)).all() == []


def test_delete_missing_window_or_exception_is_404(admin_client: TestClient, db):
    resp = admin_client.delete("/api/admin/club-hours/99999")
    assert resp.status_code == 404
    assert resp.json()["message"] == "时间窗口不存在"
    resp = admin_client.delete("/api/admin/club-hours/exceptions/99999")
    assert resp.status_code == 404
    assert resp.json()["message"] == "例外不存在"


# ---------- 生成时间片 ----------


def test_generate_slots_returns_count_and_is_idempotent(admin_client: TestClient, db):
    make_boat_types(db)
    scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(12, 0))
    db.commit()
    mondays = sum(
        1 for i in range(7) if (TODAY + dt.timedelta(days=i)).weekday() == 0
    )
    expected = 2 * mondays  # 每天 2 个两小时片

    resp = admin_client.post("/api/admin/slots/generate")
    assert resp.status_code == 200, resp.text
    assert resp.json()["data"] == {"created": expected}
    assert len(db.scalars(select(TimeSlot)).all()) == expected

    # 已有的不受影响，再生成一次不新增
    resp = admin_client.post("/api/admin/slots/generate", params={"days": 7})
    assert resp.json()["data"] == {"created": 0}
    assert len(db.scalars(select(TimeSlot)).all()) == expected


# ---------- 删除时间片 ----------


def test_delete_slot_cleans_usage_and_coach_states(admin_client: TestClient, db):
    types = make_boat_types(db)
    slot = make_slot(db, date=TODAY + dt.timedelta(days=1))
    make_usage(db, slot, types)
    other = make_slot(db, date=TODAY + dt.timedelta(days=1), start=dt.time(10, 0))
    coach = make_member(db, phone="13800000103", role_bits=3)
    scheduling_service.set_coach_state(db, coach.id, slot.id, "absent")
    db.commit()

    resp = admin_client.delete(f"/api/admin/slots/{slot.id}")
    assert resp.status_code == 200, resp.text
    assert db.get(TimeSlot, slot.id) is None
    assert db.get(TimeSlot, other.id) is not None
    assert not db.scalars(select(SlotBoatUsage).where(SlotBoatUsage.time_slot_id == slot.id)).all()
    assert not db.scalars(
        select(CoachSlotState).where(CoachSlotState.time_slot_id == slot.id)
    ).all()


def test_delete_slot_with_active_bookings_is_409(admin_client: TestClient, db):
    types = make_boat_types(db)
    slot = make_slot(db, date=TODAY + dt.timedelta(days=1))
    for i, phone in enumerate(("13800000104", "13800000105")):
        m = make_member(db, phone=phone)
        make_booking(
            db,
            time_slot_id=slot.id,
            boat_type_id=types["2x"].id,
            seat_no=i + 1,
            actual_user_id=m.id,
            actual_name=m.name,
            booked_by_user_id=m.id,
            status="booked",
        )
    db.commit()

    resp = admin_client.delete(f"/api/admin/slots/{slot.id}")
    assert resp.status_code == 409
    assert resp.json()["message"] == "该时段有 2 条预约，请先在考勤或约课列表中取消"
    assert db.get(TimeSlot, slot.id) is not None


def test_delete_missing_slot_is_404(admin_client: TestClient, db):
    resp = admin_client.delete("/api/admin/slots/99999")
    assert resp.status_code == 404
    assert resp.json()["message"] == "时间片不存在"
