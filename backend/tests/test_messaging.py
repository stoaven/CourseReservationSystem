"""Task 6.x：系统消息与公告。

覆盖系统消息必达（不依赖订阅消息授权）、按会员聚合去重、未读计数与已读操作，
以及公告板的范围可见性、置顶、定时发布，以及公告与系统消息相互独立。
"""

import datetime as dt

from sqlalchemy import select

from app.models import Announcement, Booking, Message, SlotBoatUsage, TimeSlot
from app.security.auth import issue_token
from app.services import booking as booking_service
from app.services import members as member_service
from app.services import messages as message_service
from tests.factories import make_boat_types, make_boats, make_member, make_usage

FUTURE = dt.date.today() + dt.timedelta(days=3)


def _member(db, name="张三", phone="13800000001", is_coach=False):
    """建一个可用身份：绑定微信后拿到 active 状态，才能通过 current_member 校验。"""
    m = make_member(db, name=name, phone=phone, is_coach=is_coach)
    member_service.bind_openid(db, m, f"openid-{phone}")
    db.flush()
    return m


def _auth(member):
    return {"Authorization": f"Bearer {issue_token(member)}"}


def _cancel_world(db):
    """构造「13 条预约、11 名会员」的世界。

    时段 A 放 7 条、时段 B 放 6 条；会员 1 与会员 2 在两个时段各有一条，
    其余会员各一条，正好 13 条预约涉及 11 名会员。
    """
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot_a = TimeSlot(date=FUTURE, start_time=dt.time(8, 0), end_time=dt.time(10, 0))
    slot_b = TimeSlot(date=FUTURE, start_time=dt.time(10, 0), end_time=dt.time(12, 0))
    db.add_all([slot_a, slot_b])
    db.flush()
    make_usage(db, slot_a, types)
    make_usage(db, slot_b, types)

    members = [
        _member(db, name=f"会员{i}", phone=f"138100{i:04d}") for i in range(1, 12)
    ]
    coach = _member(db, name="王教练", phone="13900000001", is_coach=True)

    # (会员序号, 时间片, 艇号序号)，全部使用 1x 艇型
    plan = [(i, slot_a, i) for i in range(1, 8)]
    plan += [(1, slot_b, 1), (2, slot_b, 2)]
    plan += [(8, slot_b, 3), (9, slot_b, 4), (10, slot_b, 5), (11, slot_b, 6)]

    bookings = []
    for member_no, slot, boat_no in plan:
        member = members[member_no - 1]
        boat_type = types["1x"]
        boat = boats[("1x", boat_no)]
        booking = Booking(
            time_slot_id=slot.id,
            boat_type_id=boat_type.id,
            boat_id=boat.id,
            coach_id=None,
            actual_user_id=member.id,
            actual_name=member.name,
            actual_is_member=True,
            booked_by_user_id=member.id,
            status="booked",
        )
        db.add(booking)
        db.flush()
        booking_service._acquire_boat_slot(db, slot.id, boat_type.id)
        bookings.append(booking)

    return {
        "bookings": bookings,
        "members": members,
        "coach": coach,
        "slot_a": slot_a,
        "slot_b": slot_b,
        "types": types,
    }


# ---------------------------------------------------------------- 6.1 必达
def test_system_message_lands_in_inbox_and_counts_unread(client, db):
    """系统消息直接写消息表，不经过订阅消息通道，必定进入收件箱并计入未读。"""
    member = _member(db)
    message_service.create_system_message(
        db,
        member.id,
        message_service.BOOKING_CANCELLED,
        "你的预约已被取消",
        "10:00 的训练已被取消。",
    )
    db.commit()

    resp = client.get("/api/messages/unread-count", headers=_auth(member))
    assert resp.status_code == 200
    assert resp.json()["data"]["unread"] == 1

    resp = client.get("/api/messages", headers=_auth(member))
    assert resp.status_code == 200
    data = resp.json()["data"]
    assert data["unread"] == 1
    assert len(data["items"]) == 1
    assert data["items"][0]["title"] == "你的预约已被取消"
    assert data["items"][0]["read_at"] is None


def test_system_message_of_other_member_is_not_visible(client, db):
    """收件箱只包含自己的消息。"""
    member = _member(db, name="张三", phone="13800000001")
    other = _member(db, name="李四", phone="13800000002")
    message_service.create_system_message(
        db, other.id, message_service.BOOKED, "预约成功", "他人的消息"
    )
    db.commit()

    resp = client.get("/api/messages", headers=_auth(member))
    assert resp.json()["data"]["items"] == []
    assert resp.json()["data"]["unread"] == 0


# ---------------------------------------------------------------- 6.2 逐条通知
def test_batch_cancel_sends_one_message_per_booking(db):
    """13 条预约逐条通知：每条取消记录一条消息，不按会员合并。"""
    world = _cancel_world(db)

    result = booking_service.cancel_bookings(
        db, [b.id for b in world["bookings"]], by_staff=world["coach"]
    )
    assert result["cancelled"] == 13
    assert result["affected_members"] == 11

    msgs = db.scalars(
        select(Message).where(Message.type == message_service.BOOKING_CANCELLED)
    ).all()
    assert len(msgs) == 13
    # 每条消息只覆盖一条取消记录，版式与图一致
    for m in msgs:
        assert m.body.count("以下训练已被取消：") == 1
        assert m.body.endswith("如有疑问请联系教练或俱乐部。")
        assert "\n" not in m.body


def test_member_with_two_bookings_gets_two_messages(db):
    """同一会员两条预约被批量取消时收到两条独立通知（每条记录一条）。"""
    world = _cancel_world(db)
    booking_service.cancel_bookings(
        db, [b.id for b in world["bookings"]], by_staff=world["coach"]
    )

    twice_member = world["members"][0]  # 在两个时段各有一条
    mine = db.scalars(
        select(Message).where(Message.member_id == twice_member.id)
    ).all()
    assert len(mine) == 2
    bodies = [m.body for m in mine]
    assert any("08:00" in b for b in bodies)
    assert any("10:00" in b for b in bodies)
    # 每条消息只提到一个时段
    for b in bodies:
        assert b.count("以下训练已被取消：") == 1

    single_member = world["members"][7]
    theirs = db.scalars(
        select(Message).where(Message.member_id == single_member.id)
    ).all()
    assert len(theirs) == 1


def test_batch_cancel_marks_bookings_and_releases_boats(db):
    """批量取消同时把预约转为已取消并释放艇位。"""
    world = _cancel_world(db)
    booking_service.cancel_bookings(
        db, [b.id for b in world["bookings"]], by_staff=world["coach"]
    )

    for booking in world["bookings"]:
        db.refresh(booking)
        assert booking.status == "cancelled"
        assert booking.actual_user_id is None
        assert booking.cancelled_user_id is not None

    for slot in (world["slot_a"], world["slot_b"]):
        usage = db.scalars(
            select(SlotBoatUsage).where(
                SlotBoatUsage.time_slot_id == slot.id,
                SlotBoatUsage.boat_type_id == world["types"]["1x"].id,
            )
        ).first()
        assert usage.used == 0


# ---------------------------------------------------------------- 6.3 未读与已读
def test_unread_count_drops_after_single_read(client, db):
    """单条已读只影响该条消息。"""
    member = _member(db)
    for i in range(3):
        message_service.create_system_message(
            db, member.id, message_service.REMINDER, f"提醒{i}", "课前提醒"
        )
    db.commit()

    resp = client.get("/api/messages/unread-count", headers=_auth(member))
    assert resp.json()["data"]["unread"] == 3

    target = db.scalars(select(Message).order_by(Message.id)).first()
    resp = client.post(f"/api/messages/{target.id}/read", headers=_auth(member))
    assert resp.status_code == 200
    assert resp.json()["data"]["read"] is True

    resp = client.get("/api/messages/unread-count", headers=_auth(member))
    assert resp.json()["data"]["unread"] == 2

    db.refresh(target)
    assert target.read_at is not None


def test_mark_all_read_clears_unread_count(client, db):
    """一键全部已读把未读数归零。"""
    member = _member(db)
    for i in range(3):
        message_service.create_system_message(
            db, member.id, message_service.REMINDER, f"提醒{i}", "课前提醒"
        )
    db.commit()

    resp = client.post("/api/messages/read-all", headers=_auth(member))
    assert resp.status_code == 200
    assert resp.json()["data"]["marked"] == 3

    resp = client.get("/api/messages/unread-count", headers=_auth(member))
    assert resp.json()["data"]["unread"] == 0

    unread_left = db.scalars(
        select(Message).where(Message.member_id == member.id, Message.read_at.is_(None))
    ).all()
    assert unread_left == []


def test_reading_other_member_message_does_not_change_own_unread(client, db):
    """不能把别人的消息标记为已读。"""
    member = _member(db, name="张三", phone="13800000001")
    other = _member(db, name="李四", phone="13800000002")
    message_service.create_system_message(
        db, other.id, message_service.BOOKING_CANCELLED, "他人消息", "正文"
    )
    db.commit()

    other_msg = db.scalars(select(Message)).first()
    resp = client.post(f"/api/messages/{other_msg.id}/read", headers=_auth(member))
    assert resp.status_code == 200

    db.refresh(other_msg)
    assert other_msg.read_at is None

    resp = client.get("/api/messages/unread-count", headers=_auth(other))
    assert resp.json()["data"]["unread"] == 1


# ---------------------------------------------------------------- 6.4 公告范围
def test_announcement_scope_visibility(client, db):
    """公告按发布范围可见：全体 / 仅教练 / 指定名单。"""
    coach = _member(db, name="王教练", phone="13900000001", is_coach=True)
    member = _member(db, name="张三", phone="13800000001")
    other = _member(db, name="李四", phone="13800000002")

    message_service.publish_announcement(db, title="全体公告", body="停训通知")
    message_service.publish_announcement(
        db, title="教练公告", body="仅教练可见", scope_type="by_coach"
    )
    message_service.publish_announcement(
        db,
        title="指定公告",
        body="仅名单可见",
        scope_type="members",
        scope_value=f"{member.id},{other.id}",
    )
    db.commit()

    resp = client.get("/api/announcements", headers=_auth(member))
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert "全体公告" in titles
    assert "指定公告" in titles
    assert "教练公告" not in titles

    resp = client.get("/api/announcements", headers=_auth(coach))
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert "全体公告" in titles
    assert "教练公告" in titles
    assert "指定公告" not in titles

    resp = client.get("/api/announcements", headers=_auth(other))
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert "指定公告" in titles
    assert "教练公告" not in titles


def test_announcement_board_is_readable_without_login(client, db):
    """未登录也能看到面向全体的公告。"""
    message_service.publish_announcement(db, title="全体公告", body="停训通知")
    db.commit()

    resp = client.get("/api/announcements")
    assert resp.status_code == 200
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert "全体公告" in titles


def test_only_coach_can_publish_announcement(client, db):
    """普通会员不能发布公告。"""
    member = _member(db)
    resp = client.post(
        "/api/announcements",
        headers=_auth(member),
        json={"title": "越权公告", "body": "正文"},
    )
    assert resp.status_code == 403


# ---------------------------------------------------------------- 6.5 置顶与定时
def test_pinned_announcement_comes_first(client, db):
    """置顶公告优先于更新的普通公告。"""
    member = _member(db)
    # 先发置顶公告（时间更早），再发普通公告（时间更新）
    message_service.publish_announcement(db, title="置顶公告", body="正文", pinned=True)
    message_service.publish_announcement(db, title="普通公告", body="正文")
    db.commit()

    resp = client.get("/api/announcements", headers=_auth(member))
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert titles[0] == "置顶公告"
    assert titles.index("置顶公告") < titles.index("普通公告")


def test_scheduled_announcement_is_hidden_before_publish_time(client, db):
    """定时发布的公告在设定时间之前对所有人不可见。"""
    member = _member(db)
    publish_at = dt.datetime.now() + dt.timedelta(days=1)
    message_service.publish_announcement(
        db, title="明日公告", body="明日生效", published_at=publish_at
    )
    db.commit()

    resp = client.get("/api/announcements", headers=_auth(member))
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert "明日公告" not in titles


def test_already_published_announcement_is_visible(client, db):
    """发布时间已过的公告可见。"""
    member = _member(db)
    message_service.publish_announcement(
        db,
        title="昨日公告",
        body="已生效",
        published_at=dt.datetime.now() - dt.timedelta(days=1),
    )
    db.commit()

    resp = client.get("/api/announcements", headers=_auth(member))
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert "昨日公告" in titles


# ---------------------------------------------------------------- 6.6 公告与消息独立
def test_system_message_never_appears_on_announcement_board(client, db):
    """系统消息不进公告板。"""
    member = _member(db)
    message_service.create_system_message(
        db,
        member.id,
        message_service.BOOKING_CANCELLED,
        "你的预约已被取消",
        "10:00 的训练已被取消。",
    )
    db.commit()

    resp = client.get("/api/announcements", headers=_auth(member))
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert "你的预约已被取消" not in titles
    assert resp.json()["data"]["items"] == []


def test_announcement_never_appears_in_message_center(client, db):
    """公告不进消息中心。"""
    member = _member(db)
    message_service.publish_announcement(db, title="停训公告", body="明日停训")
    db.commit()

    resp = client.get("/api/messages", headers=_auth(member))
    items = resp.json()["data"]["items"]
    assert items == []
    assert resp.json()["data"]["unread"] == 0


def test_batch_cancel_announcement_is_a_separate_record(client, db):
    """批量取消联动生成的停训公告是独立的 Announcement 记录，与系统消息不合并。"""
    world = _cancel_world(db)
    resp = client.post(
        "/api/coach/bookings/cancel",
        headers=_auth(world["coach"]),
        json={
            "booking_ids": [b.id for b in world["bookings"]],
            "publish_announcement": True,
            "announcement_title": "停训公告",
            "announcement_body": "因天气原因停训",
        },
    )
    assert resp.status_code == 200
    assert resp.json()["data"] == {"cancelled": 13, "affected_members": 11}

    anns = db.scalars(select(Announcement)).all()
    assert len(anns) == 1
    assert anns[0].title == "停训公告"
    assert anns[0].scope_type == "all"

    msgs = db.scalars(select(Message)).all()
    assert len(msgs) == 13  # 每条取消记录一条通知
    # 两者互不合并：系统消息里没有公告标题
    assert all(m.title != "停训公告" for m in msgs)

    # 公告出现在公告板，系统消息出现在消息中心
    member = world["members"][0]
    resp = client.get("/api/announcements", headers=_auth(member))
    titles = [i["title"] for i in resp.json()["data"]["items"]]
    assert "停训公告" in titles

    resp = client.get("/api/messages", headers=_auth(member))
    assert len(resp.json()["data"]["items"]) == 2  # 该会员两条预约 → 两条通知
    assert resp.json()["data"]["unread"] == 2      # 均未读


def test_announcement_unread_count_endpoint(client, db):
    """公告未读数接口：只统计可见且未读的公告（tabBar 红点）。"""
    member = _member(db)
    now = dt.datetime.now()
    message_service.publish_announcement(db, title="公告A", body="a", published_at=now)
    message_service.publish_announcement(db, title="公告B", body="b", published_at=now)
    db.commit()

    resp = client.get("/api/announcements/unread-count", headers=_auth(member))
    assert resp.status_code == 200
    assert resp.json()["data"]["unread"] == 2

    items = client.get(
        "/api/announcements", headers=_auth(member)
    ).json()["data"]["items"]
    client.post(f"/api/announcements/{items[0]['id']}/read", headers=_auth(member))

    resp = client.get("/api/announcements/unread-count", headers=_auth(member))
    assert resp.json()["data"]["unread"] == 1
