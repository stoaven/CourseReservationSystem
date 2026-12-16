"""后台考勤操作（签到 / 取消）的逻辑测试。

覆盖：正常流、状态机防呆、艇位释放、消息通知、代约场景、
取消后重新预约、查询范围保持、权限入口。
"""

import datetime as dt
import re

from sqlalchemy import select

from app.models import Booking, Message, SlotBoatUsage
from app.security.password import hash_password
from app.services import booking as booking_service
from tests.factories import make_boat_types, make_boats, make_member, make_usage

FUTURE = dt.date.today() + dt.timedelta(days=3)


def _staff(db, phone="13900000888"):
    m = make_member(
        db, name="考勤管理员", phone=phone, role_bits=7
    )
    m.password_hash = hash_password("s3cret-pass")
    m.status = "active"
    db.commit()
    return m


def _login(client, phone="13900000888"):
    resp = client.post(
        "/admin/login",
        data={"phone": phone, "password": "s3cret-pass"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def _world(db):
    types = make_boat_types(db)
    make_boats(db, types)
    slot = dt.date.today() + dt.timedelta(days=3)
    from app.models import TimeSlot

    s = TimeSlot(date=slot, start_time=dt.time(8, 0), end_time=dt.time(10, 0))
    db.add(s)
    db.flush()
    make_usage(db, s, types)
    member = make_member(db, phone="13800000001")
    member.safety_confirmed_at = dt.datetime.now()
    other = make_member(db, name="李四", phone="13800000002")
    other.safety_confirmed_at = dt.datetime.now()
    staff = _staff(db)
    db.flush()
    return {"types": types, "slot": s, "member": member, "other": other, "staff": staff}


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


def test_checkin_marks_attended_and_records_staff(client, db):
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    db.commit()
    resp = client.post(
        f"/admin/attendance/{result['booking_id']}/checkin", follow_redirects=False
    )
    assert resp.status_code == 303
    b = db.get(Booking, result["booking_id"])
    assert b.status == "attended"
    assert b.checked_in_by == w["staff"].id
    assert b.checked_in_at is not None


def test_checkin_rejects_already_cancelled(client, db):
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    booking_service.cancel_booking(db, db.get(Booking, result["booking_id"]))
    db.commit()
    resp = client.post(
        f"/admin/attendance/{result['booking_id']}/checkin", follow_redirects=False
    )
    assert resp.status_code == 400


def test_checkin_rejects_twice(client, db):
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    client.post(f"/admin/attendance/{result['booking_id']}/checkin")
    resp = client.post(
        f"/admin/attendance/{result['booking_id']}/checkin", follow_redirects=False
    )
    assert resp.status_code == 400


def test_checkin_error_stays_on_the_page_with_a_message(client, db):
    """点不了签到时：回到考勤页看到错误条（查询范围保留），不是一页 JSON。"""
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    booking_service.cancel_booking(db, db.get(Booking, result["booking_id"]))
    db.commit()

    resp = client.post(
        f"/admin/attendance/{result['booking_id']}/checkin",
        data={"start": FUTURE.isoformat(), "end": FUTURE.isoformat()},
        follow_redirects=False,
    )
    assert resp.status_code == 400
    assert resp.headers["content-type"].startswith("text/html")
    assert "考勤报表" in resp.text and "不可签到" in resp.text
    assert f'value="{FUTURE.isoformat()}"' in resp.text  # 日期范围没丢


def _buttons(html, booking_id):
    """考勤表里这条预约所在行的「签到」「缺勤」按钮标签（看有没有 disabled）。"""
    row = re.search(
        rf"<tr>((?:(?!</tr>).)*?/admin/attendance/{booking_id}/checkin(?:(?!</tr>).)*?)</tr>",
        html,
        re.S,
    )
    assert row, "考勤表里没找到这条预约"
    return {
        label: re.search(rf"<button[^>]*>{label}</button>", row.group(0)).group(0)
        for label in ("签到", "缺勤")
    }


def test_mark_absent_records_status_and_staff(client, db):
    """后台可以标缺勤：状态、操作人都记下，缺勤统计跟着变（以前只能签到或取消）。"""
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    db.commit()

    resp = client.post(
        f"/admin/attendance/{result['booking_id']}/absent", follow_redirects=False
    )
    assert resp.status_code == 303
    b = db.get(Booking, result["booking_id"])
    assert b.status == "absent"
    assert b.checked_in_by == w["staff"].id
    assert b.checked_in_at is not None

    page = client.get(
        f"/admin/attendance?start={FUTURE.isoformat()}&end={FUTURE.isoformat()}"
    ).text
    assert "<b>1</b><span>缺勤</span>" in page


def test_absent_and_attended_can_correct_each_other(client, db):
    """点错了能改：缺勤 ↔ 已到可以互相改判。"""
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    db.commit()
    bid = result["booking_id"]

    client.post(f"/admin/attendance/{bid}/absent")
    client.post(f"/admin/attendance/{bid}/checkin")
    db.expire_all()
    assert db.get(Booking, bid).status == "attended"

    client.post(f"/admin/attendance/{bid}/absent")
    db.expire_all()
    assert db.get(Booking, bid).status == "absent"


def test_absent_rejects_cancelled_booking(client, db):
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    booking_service.cancel_booking(db, db.get(Booking, result["booking_id"]))
    db.commit()

    resp = client.post(
        f"/admin/attendance/{result['booking_id']}/absent", follow_redirects=False
    )
    assert resp.status_code == 400
    assert resp.headers["content-type"].startswith("text/html")
    assert "不可标记缺勤" in resp.text


def test_absent_button_is_enabled_only_when_it_makes_sense(client, db):
    """已预约：签到、缺勤都可点；已签到：只能改判缺勤；缺勤：只能改判签到。"""
    w = _world(db)
    _login(client)
    r1 = _book(db, w, w["member"])
    r2 = _book(db, w, w["other"])
    db.commit()
    url = f"/admin/attendance?start={FUTURE.isoformat()}&end={FUTURE.isoformat()}"

    booked = _buttons(client.get(url).text, r1["booking_id"])
    assert "disabled" not in booked["签到"] and "disabled" not in booked["缺勤"]

    client.post(f"/admin/attendance/{r1['booking_id']}/checkin")
    attended = _buttons(client.get(url).text, r1["booking_id"])
    assert "disabled" in attended["签到"] and "disabled" not in attended["缺勤"]

    client.post(f"/admin/attendance/{r2['booking_id']}/absent")
    absent = _buttons(client.get(url).text, r2["booking_id"])
    assert "disabled" not in absent["签到"] and "disabled" in absent["缺勤"]


def test_checkin_missing_booking_400(client, db):
    _world(db)
    _login(client)
    resp = client.post("/admin/attendance/99999/checkin", follow_redirects=False)
    assert resp.status_code == 400


def test_cancel_releases_boat_and_notifies_member(client, db):
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    db.commit()
    assert _usage(db, w).used == 1

    resp = client.post(
        f"/admin/attendance/{result['booking_id']}/cancel", follow_redirects=False
    )
    assert resp.status_code == 303
    b = db.get(Booking, result["booking_id"])
    assert b.status == "cancelled"
    assert b.boat_id is None                    # 艇位释放
    assert b.cancelled_boat_id is not None      # 原艇号留档
    assert b.cancelled_by == w["staff"].id
    assert _usage(db, w).used == 0              # 库存归还
    msg = db.scalars(
        select(Message).where(
            Message.member_id == w["member"].id,
            Message.type == "booking_cancelled",
        )
    ).all()
    assert len(msg) == 1                        # 会员收到取消通知


def test_cancel_proxy_booking_notifies_actual_user(client, db):
    """管理员取消代约：通知实际下水人，cancelled_user_id 留档。"""
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"], actual_user_id=w["other"].id)
    b = db.get(Booking, result["booking_id"])
    db.commit()
    resp = client.post(
        f"/admin/attendance/{b.id}/cancel", follow_redirects=False
    )
    assert resp.status_code == 303
    db.expire_all()
    b = db.get(Booking, b.id)
    assert b.status == "cancelled"
    assert b.cancelled_user_id == w["other"].id
    msg = db.scalars(
        select(Message).where(Message.member_id == w["other"].id)
    ).all()
    assert len(msg) == 1


def test_cancel_then_rebook_same_slot_succeeds(client, db):
    """取消后：同会员同时段的唯一约束解除、库存归还，可重新预约。"""
    w = _world(db)
    result = _book(db, w, w["member"])
    booking_service.cancel_booking(db, db.get(Booking, result["booking_id"]))
    db.commit()
    again = _book(db, w, w["member"])
    assert again["requires_confirm"] is False
    assert _usage(db, w).used == 1


def test_cancel_rejects_attended(client, db):
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    client.post(f"/admin/attendance/{result['booking_id']}/checkin")
    resp = client.post(
        f"/admin/attendance/{result['booking_id']}/cancel", follow_redirects=False
    )
    assert resp.status_code == 400


def test_page_shows_buttons_only_for_booked(client, db):
    w = _world(db)
    _login(client)
    r1 = _book(db, w, w["member"])
    db.commit()
    client.post(f"/admin/attendance/{r1['booking_id']}/checkin")

    resp = client.get(
        f"/admin/attendance?start={FUTURE.isoformat()}&end={FUTURE.isoformat()}"
    )
    assert resp.status_code == 200
    # 已签到行的按钮保留但置灰禁用（后端仍会 400 兜底）
    assert ">签到<" in resp.text and "disabled" in resp.text


def test_cancel_redirect_preserves_range(client, db):
    w = _world(db)
    _login(client)
    result = _book(db, w, w["member"])
    db.commit()
    resp = client.post(
        f"/admin/attendance/{result['booking_id']}/cancel",
        data={"start": FUTURE.isoformat(), "end": FUTURE.isoformat()},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert f"start={FUTURE.isoformat()}" in resp.headers["location"]


def test_admin_pages_require_login(client, db):
    post_paths = ("/admin/attendance/1/checkin", "/admin/attendance/1/cancel")
    for path in (
        "/admin/attendance",
        "/admin/attendance/1/checkin",
        "/admin/attendance/1/cancel",
    ):
        if path in post_paths:
            resp = client.post(path, follow_redirects=False)
        else:
            resp = client.get(path, follow_redirects=False)
        assert resp.status_code in (303, 401, 403), (path, resp.status_code)


def test_page_orders_rows_by_slot_time_not_booking_id(client, db):
    """同时段多天/多片时按时间片时间排序，而不是按预约创建顺序。

    回归：先约晚时段（id 更小）、后约早时段时，早时段仍须排在前面。
    """
    from app.models import TimeSlot

    w = _world(db)
    day = w["slot"].date
    later = TimeSlot(date=day, start_time=dt.time(10, 0), end_time=dt.time(12, 0))
    db.add(later)
    db.flush()
    make_usage(db, later, w["types"])

    _login(client)
    first = _book(db, w, w["member"], time_slot_id=later.id)  # 先约 10:00 片
    second = _book(db, w, w["member"], time_slot_id=w["slot"].id)  # 再约 08:00 片
    db.commit()
    assert first["booking_id"] < second["booking_id"]  # 前置：id 序与时间序相反

    resp = client.get(f"/admin/attendance?start={day.isoformat()}&end={day.isoformat()}")
    assert resp.status_code == 200
    body = resp.text
    assert body.index("08:00 - 10:00") < body.index("10:00 - 12:00")


def test_page_hides_cancelled_bookings(client, db):
    """已取消的预约不出现在考勤列表，只在顶部统计里保留计数。"""
    w = _world(db)
    _login(client)
    r1 = _book(db, w, w["member"])
    _book(db, w, w["other"])
    db.commit()

    resp = client.post(
        f"/admin/attendance/{r1['booking_id']}/cancel", follow_redirects=False
    )
    assert resp.status_code == 303

    resp = client.get(
        f"/admin/attendance?start={w['slot'].date.isoformat()}"
        f"&end={w['slot'].date.isoformat()}"
    )
    assert resp.status_code == 200
    body = resp.text
    assert w["member"].name not in body            # 已取消的行不展现
    assert w["other"].name in body                 # 有效预约仍在
    assert "<b>1</b><span>已取消</span>" in body   # 统计计数保留
