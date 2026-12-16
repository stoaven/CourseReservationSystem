"""预约窗口的生效日期范围。"""

import datetime as dt

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.errors import Conflict
from app.models import ClubHours
from app.services import members as member_service
from app.services import scheduling as scheduling_service


def _login_admin(client: TestClient, db):
    coach = member_service.create_member(
        db,
        name="管理员",
        id_type="id_card",
        id_number="330106199001017777",
        phone="13900000777",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
        is_coach=True,
        role_bits=7,  # 会员|教练|管理
        password="s3cret-pass",
    )
    member_service.bind_openid(db, coach, f"openid-{coach.id}")
    db.commit()
    resp = client.post(
        "/admin/login",
        data={"phone": "13900000777", "password": "s3cret-pass"},
        follow_redirects=False,
    )
    assert resp.status_code == 303


def test_window_with_validity_range_only_generates_slots_inside(db):
    """带生效范围的窗口只在范围内生成时间片。"""
    future = dt.date.today() + dt.timedelta(days=7)

    # 只在未来那周生效
    scheduling_service.set_club_hours(
        db,
        future.weekday(),
        dt.time(8, 0),
        dt.time(12, 0),
        valid_from=future - dt.timedelta(days=1),
        valid_to=future + dt.timedelta(days=1),
    )
    db.commit()

    inside = scheduling_service.windows_for_date(db, future)
    outside = scheduling_service.windows_for_date(db, future - dt.timedelta(days=7))
    assert inside == [(dt.time(8, 0), dt.time(12, 0))]
    assert outside == []


def test_window_without_validity_is_permanent(db):
    some_day = dt.date.today() + dt.timedelta(days=3)
    scheduling_service.set_club_hours(db, some_day.weekday(), dt.time(8, 0), dt.time(12, 0))
    db.commit()
    assert scheduling_service.windows_for_date(db, some_day) == [(dt.time(8, 0), dt.time(12, 0))]
    assert (
        scheduling_service.windows_for_date(db, some_day + dt.timedelta(days=700))
        == [(dt.time(8, 0), dt.time(12, 0))]
    )


def test_validity_range_end_before_start_rejected(db):
    with pytest.raises(Conflict, match="结束日期"):
        scheduling_service.set_club_hours(
            db,
            0,
            dt.time(8, 0),
            dt.time(12, 0),
            valid_from=dt.date(2026, 6, 1),
            valid_to=dt.date(2026, 5, 1),
        )


def test_closed_exception_still_overrides_valid_window(db):
    some_day = dt.date.today() + dt.timedelta(days=3)
    scheduling_service.set_club_hours(db, some_day.weekday(), dt.time(8, 0), dt.time(12, 0))
    scheduling_service.set_exception(db, some_day, "closed")
    db.commit()
    assert scheduling_service.windows_for_date(db, some_day) == []


def test_admin_form_saves_validity_range(client: TestClient, db):
    _login_admin(client, db)
    target = dt.date.today() + dt.timedelta(days=10)
    resp = client.post(
        "/admin/hours",
        data={
            "weekday": str(target.weekday()),
            "start_time": "08:00",
            "end_time": "12:00",
            "valid_from": (target - dt.timedelta(days=2)).isoformat(),
            "valid_to": (target + dt.timedelta(days=2)).isoformat(),
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    row = db.scalars(
        select(ClubHours).where(
            ClubHours.weekday == target.weekday(), ClubHours.start_time == dt.time(8, 0)
        )
    ).first()
    assert row is not None
    assert row.valid_from == target - dt.timedelta(days=2)
    assert row.valid_to == target + dt.timedelta(days=2)

    # 页面列表带出日期列
    page = client.get("/admin/hours")
    assert "生效起" in page.text
    assert row.valid_from.isoformat() in page.text


def test_form_rejects_backwards_range(client: TestClient, db):
    _login_admin(client, db)
    resp = client.post(
        "/admin/hours",
        data={
            "weekday": "0",
            "start_time": "08:00",
            "end_time": "12:00",
            "valid_from": "2026-06-01",
            "valid_to": "2026-05-01",
        },
    )
    assert resp.status_code == 409
    # 停在「可预约时间范围」页并显示错误条，不是一页 JSON
    assert resp.headers["content-type"].startswith("text/html")
    assert "结束日期" in resp.text
    assert db.scalars(select(ClubHours)).all() == []


def test_slot_generation_respects_validity_range(db):
    from app.seed import seed_boat_types

    seed_boat_types(db)
    target = dt.date.today() + dt.timedelta(days=7)
    scheduling_service.set_club_hours(
        db,
        target.weekday(),
        dt.time(8, 0),
        dt.time(12, 0),
        valid_from=target,
        valid_to=target,
    )
    db.commit()
    scheduling_service.generate_upcoming_slots(db, days=8)
    slots = scheduling_service.list_slots(db, target)
    assert any(s.start_time == dt.time(8, 0) for s in slots)
    # 范围外的同星期几没有窗口
    other = target - dt.timedelta(days=7)
    assert scheduling_service.list_slots(db, other) == []


# --------------------------------------------------------------------------
# 同一星期几、同一开始时间只存一行：长期与临时之间不能互相改写
# （2026-01-05、2026-01-12、2026-02-02 都是周一）
# --------------------------------------------------------------------------
JAN_RANGE = (dt.date(2026, 1, 5), dt.date(2026, 1, 26))
FEB_RANGE = (dt.date(2026, 2, 2), dt.date(2026, 2, 23))


def _dated(db, weekday, start, end, date_range) -> ClubHours:
    """带生效日期范围的窗口（生效日期必须用关键字传：第 5 个位置参数是 enabled）。"""
    return scheduling_service.set_club_hours(
        db, weekday, start, end, valid_from=date_range[0], valid_to=date_range[1]
    )


def _only_window(db) -> ClubHours:
    return db.scalars(select(ClubHours)).one()


def test_temporary_window_cannot_take_over_a_permanent_one(db):
    """以前：新增临时窗口会直接改写同开始时间的长期窗口，日期一过那个星期就没有课。"""
    scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(12, 0))
    db.commit()

    with pytest.raises(Conflict, match="长期窗口"):
        _dated(db, 0, dt.time(8, 0), dt.time(10, 0), JAN_RANGE)
    db.rollback()

    row = _only_window(db)
    assert (row.end_time, row.valid_from, row.valid_to) == (dt.time(12, 0), None, None)
    assert scheduling_service.windows_for_date(db, dt.date(2026, 2, 2)) == [
        (dt.time(8, 0), dt.time(12, 0))
    ]


def test_permanent_window_cannot_strip_a_temporary_windows_dates(db):
    """以前：新增长期窗口会清掉同开始时间的临时窗口的生效日期，让它一直生效。"""
    _dated(db, 0, dt.time(8, 0), dt.time(10, 0), JAN_RANGE)
    db.commit()

    with pytest.raises(Conflict, match="临时窗口"):
        scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(12, 0))
    db.rollback()

    row = _only_window(db)
    assert (row.end_time, row.valid_from, row.valid_to) == (dt.time(10, 0), *JAN_RANGE)
    assert scheduling_service.windows_for_date(db, FEB_RANGE[0]) == []


def test_temporary_window_cannot_take_over_another_with_different_dates(db):
    _dated(db, 0, dt.time(8, 0), dt.time(10, 0), JAN_RANGE)
    db.commit()

    with pytest.raises(Conflict, match="临时窗口"):
        _dated(db, 0, dt.time(8, 0), dt.time(12, 0), FEB_RANGE)
    db.rollback()

    row = _only_window(db)
    assert (row.end_time, row.valid_from, row.valid_to) == (dt.time(10, 0), *JAN_RANGE)


def test_readding_with_the_same_dates_edits_the_end_time(db):
    """同样的生效日期、同一开始时间：当成修改结束时间（页面没有单独的编辑入口）。"""
    scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(12, 0))
    scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(14, 0))
    row = _only_window(db)
    assert (row.end_time, row.valid_from, row.valid_to) == (dt.time(14, 0), None, None)

    _dated(db, 1, dt.time(9, 0), dt.time(11, 0), JAN_RANGE)
    _dated(db, 1, dt.time(9, 0), dt.time(13, 0), JAN_RANGE)
    other = db.scalars(select(ClubHours).where(ClubHours.weekday == 1)).one()
    assert (other.end_time, other.valid_from, other.valid_to) == (dt.time(13, 0), *JAN_RANGE)


def test_different_start_times_still_work_across_layers(db):
    """开始时间不同：临时窗口照常覆盖长期窗口的重叠部分，三层优先级不变。"""
    scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(12, 0))
    _dated(db, 0, dt.time(9, 0), dt.time(11, 0), JAN_RANGE)
    db.commit()
    inside, after = JAN_RANGE[0] + dt.timedelta(days=7), FEB_RANGE[0]
    assert scheduling_service.windows_for_date(db, inside) == [(dt.time(9, 0), dt.time(11, 0))]
    assert scheduling_service.windows_for_date(db, after) == [(dt.time(8, 0), dt.time(12, 0))]


def test_admin_form_reports_the_takeover_instead_of_doing_it(client: TestClient, db):
    _login_admin(client, db)
    scheduling_service.set_club_hours(db, 0, dt.time(8, 0), dt.time(12, 0))
    db.commit()

    resp = client.post(
        "/admin/hours",
        data={
            "weekday": "0",
            "start_time": "08:00",
            "end_time": "10:00",
            "valid_from": JAN_RANGE[0].isoformat(),
            "valid_to": JAN_RANGE[1].isoformat(),
        },
        follow_redirects=False,
    )
    assert resp.status_code == 409
    assert resp.headers["content-type"].startswith("text/html")
    assert "周一 已有长期窗口 08:00–12:00" in resp.text
    assert _only_window(db).end_time == dt.time(12, 0)
