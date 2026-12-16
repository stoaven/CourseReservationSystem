"""管理端教练状态：单时段设置 + 不在场时的级联取消。"""

import datetime as dt

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import Booking, Message, SlotBoatUsage, TimeSlot
from app.services import members as member_service
from app.services import scheduling as scheduling_service
from tests.factories import make_boat_types, make_boats, make_usage

DAY = dt.date.today() + dt.timedelta(days=3)


def _setup(db, client: TestClient):
    """一个教练 + 两个时间片 + 教练在片 A 有一条已约私教。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot_a = TimeSlot(date=DAY, start_time=dt.time(8, 0), end_time=dt.time(10, 0))
    slot_b = TimeSlot(date=DAY, start_time=dt.time(10, 0), end_time=dt.time(12, 0))
    db.add_all([slot_a, slot_b])
    db.flush()
    make_usage(db, slot_a, types)
    make_usage(db, slot_b, types)

    coach = member_service.create_member(
        db,
        name="王教练",
        id_type="id_card",
        id_number="330106199001011111",
        phone="13900000111",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
        is_coach=True,
        role_bits=7,  # 测试场景：教练兼管理
        password="s3cret-pass",
    )
    member_service.bind_openid(db, coach, f"openid-{coach.id}")

    student = member_service.create_member(
        db,
        name="学员",
        id_type="id_card",
        id_number="330106199001012222",
        phone="13800000111",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    student.safety_confirmed_at = dt.datetime.now()
    db.flush()

    booking = Booking(
        time_slot_id=slot_a.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 1)].id,
        coach_id=coach.id,
        actual_user_id=student.id,
        actual_name=student.name,
        actual_is_member=True,
        booked_by_user_id=student.id,
        status="booked",
    )
    db.add(booking)
    db.flush()
    booking._acquire = None  # 占位标记
    from app.services.booking import _acquire_boat_slot

    _acquire_boat_slot(db, slot_a.id, types["2x"].id)
    db.commit()

    # 管理员登录
    resp = client.post(
        "/admin/login",
        data={"phone": "13900000111", "password": "s3cret-pass"},
        follow_redirects=False,
    )
    assert resp.status_code == 303

    return {
        "coach": coach,
        "student": student,
        "slot_a": slot_a,
        "slot_b": slot_b,
        "booking": booking,
        "types": types,
    }


def test_page_renders_single_slot_controls(client: TestClient, db):
    _setup(db, client)
    resp = client.get(f"/admin/coaches?date={DAY.isoformat()}")
    assert resp.status_code == 200
    # 当前状态用状态块显式标出（点击即循环切换）
    assert "chip-available" in resp.text
    assert "可约" in resp.text
    # 点击状态块提交的是下一个状态
    assert 'name="state" value="present_only"' in resp.text
    assert "全天可约" in resp.text
    assert "全天不在" in resp.text


def test_page_shows_state_change_after_switch(client: TestClient, db):
    """切到不在场后，刷新页面该格显示『不在场』状态块。"""
    world = _setup(db, client)
    client.post(
        f"/admin/coaches/{world['coach'].id}/slots/{world['slot_b'].id}/state",
        data={"state": "absent", "date": DAY.isoformat()},
        follow_redirects=False,
    )
    resp = client.get(f"/admin/coaches?date={DAY.isoformat()}")
    assert "chip-absent" in resp.text
    assert resp.text.count("state-chip chip-absent") == 1  # 只有被切的那一格
    assert 'value="available"' in resp.text  # 该格点击后切回可约


def test_admin_can_set_single_slot_state(client: TestClient, db):
    world = _setup(db, client)
    resp = client.post(
        f"/admin/coaches/{world['coach'].id}/slots/{world['slot_b'].id}/state",
        data={"state": "present_only", "date": DAY.isoformat()},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert (
        scheduling_service.coach_state(db, world["coach"].id, world["slot_b"].id)
        == "present_only"
    )
    # 只影响这一个时间片
    assert (
        scheduling_service.coach_state(db, world["coach"].id, world["slot_a"].id)
        == "available"
    )


def test_admin_absent_cascades_private_bookings(client: TestClient, db):
    """管理员把教练设为不在场 → 该片私教被级联取消 + 会员收到改约邀请。"""
    world = _setup(db, client)
    resp = client.post(
        f"/admin/coaches/{world['coach'].id}/slots/{world['slot_a'].id}/state",
        data={"state": "absent", "date": DAY.isoformat()},
        follow_redirects=False,
    )
    assert resp.status_code == 303

    db.refresh(world["booking"])
    assert world["booking"].status == "cancelled"
    assert world["booking"].boat_id is None  # 艇位已释放
    assert world["booking"].cancelled_boat_id is not None  # 原艇号保留

    msgs = db.scalars(
        select(Message).where(Message.member_id == world["student"].id)
    ).all()
    assert any(m.type == "reschedule_offer" for m in msgs)

    usage = db.scalars(
        select(SlotBoatUsage).where(
            SlotBoatUsage.time_slot_id == world["slot_a"].id,
            SlotBoatUsage.boat_type_id == world["types"]["2x"].id,
        )
    ).first()
    assert usage.used == 0


def test_admin_bulk_absent_cascades_too(client: TestClient, db):
    """全日批量「不在场」同样级联。"""
    world = _setup(db, client)
    resp = client.post(
        f"/admin/coaches/{world['coach'].id}/presence",
        data={"date": DAY.isoformat(), "present": "0"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(world["booking"])
    assert world["booking"].status == "cancelled"
    assert (
        scheduling_service.coach_state(db, world["coach"].id, world["slot_b"].id)
        == "absent"
    )


def test_invalid_state_is_rejected(client: TestClient, db):
    world = _setup(db, client)
    resp = client.post(
        f"/admin/coaches/{world['coach'].id}/slots/{world['slot_b'].id}/state",
        data={"state": "bogus", "date": DAY.isoformat()},
        follow_redirects=False,
    )
    assert resp.status_code == 400
    # 回到档期页看到错误条，不是一页 JSON
    assert resp.headers["content-type"].startswith("text/html")
    assert "教练与档期" in resp.text and "未知的状态" in resp.text
