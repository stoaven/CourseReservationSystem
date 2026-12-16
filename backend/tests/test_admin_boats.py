"""后台艇台账：新增与删除。"""

import datetime as dt
import re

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


# --------------------------------------------------------------------------
# 艇当日不可用：页面上能登记、能看到、能恢复
# --------------------------------------------------------------------------
def _usage(db, slot, boat_type):
    from app.models import SlotBoatUsage

    db.expire_all()
    return db.scalars(
        select(SlotBoatUsage).where(
            SlotBoatUsage.time_slot_id == slot.id,
            SlotBoatUsage.boat_type_id == boat_type.id,
        )
    ).one()


def test_mark_a_boat_unavailable_for_a_day_from_the_page(client, db):
    from tests.factories import make_slot, make_usage

    types = make_boat_types(db)
    boats = make_boats(db, types)
    day = dt.date.today() + dt.timedelta(days=3)
    slot = make_slot(db, date=day)
    make_usage(db, slot, types)
    _staff(db)
    db.commit()
    _login(client, db)
    boat, two_x = boats[("2x", 1)], types["2x"]

    html = client.get("/admin/boats").text
    assert "当日不可用的艇" in html
    assert 'action="/admin/boats/unavailable"' in html
    assert 'name="boat_id"' in html and 'name="reason"' in html
    # 下拉按艇型的显示顺序分组（与上面的库存列表一致），不按代码的字母序（否则 2- 排在 2x 前面）
    order = [html.index(f'label="{code}"') for code in ("1x", "2x", "2-", "4x", "4-", "8+")]
    assert order == sorted(order)
    # 登记表单走普通提交（不用页内 fetch）：成功后跟着 303 落回这一块的锚点、列表是新的。
    # 页内提交只拿得到不带 # 的地址，同页面再 assign 过去也不会重新加载
    form_tag = re.search(r"<form[^>]*action=\"/admin/boats/unavailable\"[^>]*>", html)
    assert form_tag and "data-inline-error" not in form_tag.group(0)

    # 登记：当天这个艇型的座位数减掉这条艇，记录带原因出现在列表里
    resp = client.post(
        "/admin/boats/unavailable",
        data={"boat_id": str(boat.id), "date": day.isoformat(), "reason": "舵损坏"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert _usage(db, slot, two_x).capacity == (two_x.capacity - 1) * two_x.seat_count
    html = client.get("/admin/boats").text
    assert "舵损坏" in html and "恢复可用" in html

    # 恢复可用：座位数回来，记录消失
    resp = client.post(
        f"/admin/boats/{boat.id}/available", data={"date": day.isoformat()}, follow_redirects=False
    )
    assert resp.status_code == 303
    assert _usage(db, slot, two_x).capacity == two_x.capacity * two_x.seat_count
    assert "舵损坏" not in client.get("/admin/boats").text


def test_unavailable_list_hides_past_days_and_flags_bookings_on_the_boat(client, db):
    """只列今天及以后的记录；当天已约在这条艇上的预约要提示出来，它们不会被自动取消。"""
    from tests.factories import make_booking, make_slot

    types = make_boat_types(db)
    boats = make_boats(db, types)
    day = dt.date.today() + dt.timedelta(days=3)
    slot = make_slot(db, date=day)
    member = make_member(db, phone="13800000077")
    make_booking(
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
    scheduling_service.set_boat_unavailable(
        db, boats[("2x", 1)].id, day, "当天有预约在用"
    )
    scheduling_service.set_boat_unavailable(
        db, boats[("2x", 2)].id, dt.date.today() - dt.timedelta(days=1), "过期记录"
    )
    _staff(db)
    db.commit()
    _login(client, db)

    html = client.get("/admin/boats").text
    assert "当天有预约在用" in html
    assert "需另行处理" in html
    assert "过期记录" not in html


def test_marking_an_unknown_boat_shows_an_error_page(client, db):
    _staff(db)
    db.commit()
    _login(client, db)
    resp = client.post(
        "/admin/boats/unavailable",
        data={"boat_id": "99999", "date": "2026-12-20", "reason": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("text/html")
    assert "艇不存在" in resp.text


def test_marking_a_past_date_is_rejected(client, db):
    """过去的日期登记了也列不出来、没法从页面上恢复，所以直接拒绝。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    _staff(db)
    db.commit()
    _login(client, db)
    boat = boats[("2x", 1)]

    html = client.get("/admin/boats").text
    assert f'min="{dt.date.today().isoformat()}"' in html  # 日期选择器本身也限住

    resp = client.post(
        "/admin/boats/unavailable",
        data={
            "boat_id": str(boat.id),
            "date": (dt.date.today() - dt.timedelta(days=1)).isoformat(),
            "reason": "",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 400
    assert "今天及以后" in resp.text
    assert not db.scalars(select(BoatUnavailability)).all()


def test_marking_with_a_malformed_date_shows_an_error_page(client, db):
    """日期格式不对（手改请求）时给错误页，而不是 500。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    _staff(db)
    db.commit()
    _login(client, db)

    resp = client.post(
        "/admin/boats/unavailable",
        data={"boat_id": str(boats[("2x", 1)].id), "date": "2026-13-45", "reason": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 400
    assert resp.headers["content-type"].startswith("text/html")
    assert "日期格式" in resp.text
