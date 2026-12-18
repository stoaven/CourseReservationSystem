"""后台艇台账接口：新增 / 编辑 / 删除、登记当日不可用与恢复。"""

import datetime as dt

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.errors import Conflict, NotFound
from app.models import Boat, BoatUnavailability, SlotBoatUsage
from app.services import scheduling as scheduling_service
from tests.factories import make_boat_types, make_boats, make_booking, make_member, make_slot

TODAY = dt.date.today()


def _usage(db, slot, boat_type) -> SlotBoatUsage:
    return db.scalars(
        select(SlotBoatUsage).where(
            SlotBoatUsage.time_slot_id == slot.id,
            SlotBoatUsage.boat_type_id == boat_type.id,
        )
    ).one()


# ---------- 列表 ----------


def test_boat_types_listed_in_display_order(admin_client: TestClient, db):
    types = make_boat_types(db)
    make_boats(db, types)
    db.commit()
    items = admin_client.get("/api/admin/boat-types").json()["data"]["items"]
    assert [i["code"] for i in items] == ["1x", "2x", "2-", "4x", "4-", "8+"]
    assert items[0] == {
        "id": types["1x"].id,
        "code": "1x",
        "name": "单人双桨",
        "seat_count": 1,
        "oar_count": 2,
        "capacity": 8,
        "display_order": 0,
    }


def test_boats_listed_by_code_including_retired(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    boats[("1x", 1)].status = "retired"
    db.commit()
    items = admin_client.get("/api/admin/boats").json()["data"]["items"]
    assert [i["code"] for i in items] == sorted(i["code"] for i in items)
    assert len(items) == len(boats)
    assert {"id", "code", "boat_type_id", "boat_type_code", "status", "note"} <= items[0].keys()
    assert items[0]["boat_type_code"] == "1x"


# ---------- 新增 / 编辑 / 删除 ----------


def test_create_boat_adds_ledger_and_recalc_capacity(admin_client: TestClient, db):
    types = make_boat_types(db)
    make_boats(db, types)
    db.commit()
    resp = admin_client.post(
        "/api/admin/boats",
        json={"code": "1x-99", "boat_type_id": types["1x"].id, "note": "新购"},
    )
    assert resp.status_code == 200
    boat = db.scalars(select(Boat).where(Boat.code == "1x-99")).one()
    assert resp.json()["data"] == {"id": boat.id}
    assert boat.boat_type_id == types["1x"].id
    assert boat.status == "in_service"
    db.refresh(types["1x"])
    assert types["1x"].capacity == 9  # 原 8 条 + 新增 1 条


def test_create_duplicate_code_is_409(admin_client: TestClient, db):
    types = make_boat_types(db)
    make_boats(db, types)
    db.commit()
    resp = admin_client.post(
        "/api/admin/boats", json={"code": "1x-01", "boat_type_id": types["1x"].id}
    )
    assert resp.status_code == 409
    assert resp.json()["message"] == "艇编号 1x-01 已存在"
    assert resp.json()["data"] is None


@pytest.mark.parametrize("code", ["", "   "])
def test_create_empty_code_is_409(admin_client: TestClient, db, code):
    types = make_boat_types(db)
    db.commit()
    resp = admin_client.post(
        "/api/admin/boats", json={"code": code, "boat_type_id": types["1x"].id}
    )
    assert resp.status_code == 409
    assert resp.json()["message"] == "艇编号不能为空"


def test_create_with_unknown_type_is_400(admin_client: TestClient, db):
    make_boat_types(db)
    db.commit()
    resp = admin_client.post("/api/admin/boats", json={"code": "x-1", "boat_type_id": 99999})
    assert resp.status_code == 400
    assert resp.json()["message"] == "艇型不存在"


def test_update_boat_renames_and_recalc(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    db.commit()
    boat = boats[("1x", 1)]
    resp = admin_client.put(
        f"/api/admin/boats/{boat.id}",
        json={"code": "1x-11", "boat_type_id": types["2x"].id, "note": "调拨"},
    )
    assert resp.status_code == 200
    db.refresh(boat)
    assert boat.code == "1x-11"
    assert boat.boat_type_id == types["2x"].id
    db.refresh(types["1x"])
    db.refresh(types["2x"])
    assert types["1x"].capacity == 7  # 1x 少一条
    assert types["2x"].capacity == 6  # 2x 多一条


def test_update_boat_duplicate_code_self_excluded(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    db.commit()
    boat = boats[("1x", 1)]
    # 改成自己的编号（未变）应允许；改成他人编号应拒绝
    resp = admin_client.put(
        f"/api/admin/boats/{boat.id}",
        json={"code": "1x-01", "boat_type_id": types["1x"].id},
    )
    assert resp.status_code == 200
    resp = admin_client.put(
        f"/api/admin/boats/{boat.id}",
        json={"code": "1x-02", "boat_type_id": types["1x"].id},
    )
    assert resp.status_code == 409
    assert "已存在" in resp.json()["message"]


def test_update_boat_retire_recalc_capacity(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    db.commit()
    boat = boats[("1x", 1)]
    resp = admin_client.put(
        f"/api/admin/boats/{boat.id}",
        json={"code": "1x-01", "boat_type_id": types["1x"].id, "status": "retired"},
    )
    assert resp.status_code == 200
    db.refresh(boat)
    assert boat.status == "retired"
    db.refresh(types["1x"])
    assert types["1x"].capacity == 7  # 停用后不在册可用数减少


def test_update_boat_invalid_status_is_400(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    db.commit()
    resp = admin_client.put(
        f"/api/admin/boats/{boats[('1x', 1)].id}",
        json={"code": "1x-01", "boat_type_id": types["1x"].id, "status": "bogus"},
    )
    assert resp.status_code == 400
    assert "艇状态" in resp.json()["message"]


def test_update_missing_boat_is_404(admin_client: TestClient, db):
    make_boat_types(db)
    db.commit()
    resp = admin_client.put(
        "/api/admin/boats/99999", json={"code": "x", "boat_type_id": 1}
    )
    assert resp.status_code == 404
    assert resp.json()["message"] == "艇不存在"


def test_delete_boat_removes_ledger_and_unavailability(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    boat = boats[("1x", 1)]
    scheduling_service.set_boat_unavailable(db, boat.id, TODAY, "维修")
    db.commit()
    resp = admin_client.delete(f"/api/admin/boats/{boat.id}")
    assert resp.status_code == 200
    assert db.get(Boat, boat.id) is None
    assert not db.scalars(
        select(BoatUnavailability).where(BoatUnavailability.boat_id == boat.id)
    ).all()
    db.refresh(types["1x"])
    assert types["1x"].capacity == 7  # 原 8 条 - 删除 1 条


def test_delete_boat_with_active_booking_is_409(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    boat = boats[("1x", 1)]
    member = make_member(db, phone="13800000999")
    slot = make_slot(db, date=TODAY + dt.timedelta(days=3))
    make_booking(
        db,
        time_slot_id=slot.id,
        boat_type_id=types["1x"].id,
        boat_id=boat.id,
        actual_user_id=member.id,
        booked_by_user_id=member.id,
        actual_name="占用者",
        actual_is_member=True,
        status="booked",
    )
    db.commit()
    resp = admin_client.delete(f"/api/admin/boats/{boat.id}")
    assert resp.status_code == 409
    assert resp.json()["message"] == "该艇有进行中的预约，请先取消或改派后再删除"
    assert db.get(Boat, boat.id) is not None


def test_delete_missing_boat_is_404(admin_client: TestClient, db):
    assert admin_client.delete("/api/admin/boats/99999").status_code == 404


# ---------- 服务层（与接口无关的规则） ----------


def test_service_delete_missing_boat(db):
    make_boat_types(db)
    with pytest.raises(NotFound):
        scheduling_service.delete_boat(db, 99999)


def test_service_create_empty_code(db):
    types = make_boat_types(db)
    with pytest.raises(Conflict):
        scheduling_service.create_boat(db, "  ", types["1x"].id)


# ---------- 当日不可用 ----------


def test_mark_a_boat_unavailable_for_a_day(admin_client: TestClient, db):
    from tests.factories import make_usage

    types = make_boat_types(db)
    boats = make_boats(db, types)
    day = TODAY + dt.timedelta(days=3)
    slot = make_slot(db, date=day)
    make_usage(db, slot, types)
    db.commit()
    boat, two_x = boats[("2x", 1)], types["2x"]

    resp = admin_client.post(
        f"/api/admin/boats/{boat.id}/unavailable",
        json={"date": day.isoformat(), "reason": "舵损坏"},
    )
    assert resp.status_code == 200, resp.text
    # 当天这个艇型的座位数减掉这条艇
    assert _usage(db, slot, two_x).capacity == (two_x.capacity - 1) * two_x.seat_count
    items = admin_client.get("/api/admin/boats/unavailable").json()["data"]["items"]
    assert items == [
        {
            "boat_id": boat.id,
            "boat_code": "2x-01",
            "boat_type_code": "2x",
            "date": day.isoformat(),
            "reason": "舵损坏",
            "bookings": 0,
        }
    ]

    # 恢复可用：座位数回来，记录消失
    resp = admin_client.delete(
        f"/api/admin/boats/{boat.id}/unavailable", params={"date": day.isoformat()}
    )
    assert resp.status_code == 200
    assert _usage(db, slot, two_x).capacity == two_x.capacity * two_x.seat_count
    assert admin_client.get("/api/admin/boats/unavailable").json()["data"]["items"] == []


def test_unavailable_keeps_existing_booking_untouched(admin_client: TestClient, db):
    from tests.factories import make_usage

    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=TODAY)
    make_usage(db, slot, types)
    member = make_member(db, phone="13800000077")
    booking = make_booking(
        db,
        time_slot_id=slot.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 1)].id,
        seat_no=1,
        actual_user_id=member.id,
        actual_name=member.name,
        booked_by_user_id=member.id,
        status="booked",
    )
    db.commit()
    resp = admin_client.post(
        f"/api/admin/boats/{boats[('2x', 1)].id}/unavailable",
        json={"date": TODAY.isoformat()},
    )
    assert resp.status_code == 200
    db.refresh(booking)
    assert booking.status == "booked" and booking.boat_id == boats[("2x", 1)].id
    assert _usage(db, slot, types["2x"]).capacity == (types["2x"].capacity - 1) * 2


def test_unavailable_list_hides_past_days_and_flags_bookings(admin_client: TestClient, db):
    """只列今天及以后的记录；当天已约在这条艇上的预约要提示出来，它们不会被自动取消。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    day = TODAY + dt.timedelta(days=3)
    slot = make_slot(db, date=day)
    members = [make_member(db, phone=f"1380000007{i}") for i in (1, 2)]
    for member, seat in zip(members, (1, 2), strict=True):
        make_booking(
            db,
            time_slot_id=slot.id,
            boat_type_id=types["2x"].id,
            boat_id=boats[("2x", 1)].id,
            seat_no=seat,
            actual_user_id=member.id,
            actual_name=member.name,
            booked_by_user_id=member.id,
            status="booked",
        )
    passerby = make_member(db, phone="13800000079")
    make_booking(  # 已取消的不计
        db,
        time_slot_id=slot.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 1)].id,
        seat_no=3,
        actual_user_id=passerby.id,
        booked_by_user_id=passerby.id,
        actual_name=passerby.name,
        status="cancelled",
    )
    scheduling_service.set_boat_unavailable(db, boats[("2x", 1)].id, day, "当天有预约在用")
    scheduling_service.set_boat_unavailable(db, boats[("2x", 2)].id, TODAY, "今天")
    scheduling_service.set_boat_unavailable(
        db, boats[("2x", 3)].id, TODAY - dt.timedelta(days=1), "过期记录"
    )
    db.commit()
    items = admin_client.get("/api/admin/boats/unavailable").json()["data"]["items"]
    assert [(i["date"], i["boat_code"], i["reason"], i["bookings"]) for i in items] == [
        (TODAY.isoformat(), "2x-02", "今天", 0),
        (day.isoformat(), "2x-01", "当天有预约在用", 2),
    ]


def test_marking_an_unknown_boat_is_404(admin_client: TestClient, db):
    resp = admin_client.post(
        "/api/admin/boats/99999/unavailable", json={"date": "2026-12-20"}
    )
    assert resp.status_code == 404
    assert resp.json()["message"] == "艇不存在"


def test_marking_a_retired_boat_is_400(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    boats[("2x", 1)].status = "retired"
    db.commit()
    resp = admin_client.post(
        f"/api/admin/boats/{boats[('2x', 1)].id}/unavailable",
        json={"date": TODAY.isoformat()},
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "只能登记在役的艇"


def test_marking_a_past_date_is_rejected(admin_client: TestClient, db):
    """过去的日期登记了也列不出来、没法从页面上恢复，所以直接拒绝。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    db.commit()
    resp = admin_client.post(
        f"/api/admin/boats/{boats[('2x', 1)].id}/unavailable",
        json={"date": (TODAY - dt.timedelta(days=1)).isoformat(), "reason": ""},
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "只能登记今天及以后的日期"
    assert not db.scalars(select(BoatUnavailability)).all()


def test_marking_with_a_long_reason_is_rejected(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    db.commit()
    resp = admin_client.post(
        f"/api/admin/boats/{boats[('2x', 1)].id}/unavailable",
        json={"date": TODAY.isoformat(), "reason": "长" * 65},
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "原因最多 64 个字"


def test_marking_with_a_malformed_date_is_400(admin_client: TestClient, db):
    """日期格式不对（手改请求）时给 400，而不是 500。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    db.commit()
    resp = admin_client.post(
        f"/api/admin/boats/{boats[('2x', 1)].id}/unavailable", json={"date": "2026-13-45"}
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "日期格式不对，应为 YYYY-MM-DD"


def test_clearing_a_missing_unavailability_is_404(admin_client: TestClient, db):
    types = make_boat_types(db)
    boats = make_boats(db, types)
    db.commit()
    resp = admin_client.delete(
        f"/api/admin/boats/{boats[('2x', 1)].id}/unavailable",
        params={"date": TODAY.isoformat()},
    )
    assert resp.status_code == 404
    assert resp.json()["message"] == "不可用记录不存在"
