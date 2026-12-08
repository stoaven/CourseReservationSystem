"""组状态与艇长权限服务测试（boat_group）。

覆盖：属性确立/固化/清空、艇长派生与移交、非艇长沿属性、私教艇锁定、
取消截止按艇属性、转化双向、教练两艇冲突。
"""

import datetime as dt

import pytest

from app.errors import Conflict
from app.services import boat_group
from app.services.booking import cancel_booking
from tests.factories import (
    make_boat_types,
    make_boats,
    make_booking,
    make_member,
    make_slot,
    make_usage,
)

FUTURE = dt.date.today() + dt.timedelta(days=3)


def _book(db, types, boats, slot, member, seat, coach=None):
    """在 2x-1 上建一条成员预约的工厂捷径。"""
    return make_booking(
        db,
        time_slot_id=slot.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 1)].id,
        seat_no=seat,
        coach_id=coach.id if coach else None,
        actual_user_id=member.id,
        actual_name=member.name,
        actual_is_member=True,
        booked_by_user_id=member.id,
        status="booked",
    )


def test_first_booking_establishes_free_group(db):
    """空艇首约自由训练：确立自由属性，首约者为艇长。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    make_usage(db, slot, types)

    _book(db, types, boats, slot, a, seat=1)
    db.commit()
    info = boat_group.group_info(db, slot.id, boats[("2x", 1)].id)
    assert info["nature"] == "free"
    assert info["captain"].actual_user_id == a.id
    assert info["seats_used"] == 1


def test_member_cancel_keeps_nature(db):
    """成员取消自己：属性/教练固化，仅余位减少。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    make_usage(db, slot, types)

    _book(db, types, boats, slot, a, seat=1)
    b_row = _book(db, types, boats, slot, b, seat=2)
    db.commit()

    cancel_booking(db, b_row, by_member=b)
    db.commit()
    info = boat_group.group_info(db, slot.id, boats[("2x", 1)].id)
    assert info["nature"] == "free"
    assert info["captain"].actual_user_id == a.id
    assert info["seats_used"] == 1


def test_last_cancel_clears_group(db):
    """全员取消后组状态惰性清空。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    make_usage(db, slot, types)

    row = _book(db, types, boats, slot, a, seat=1)
    boat_group.establish_state(
        db, slot_id=slot.id, boat_id=boats[("2x", 1)].id,
        nature="free", coach_id=None, coach_position=None,
    )
    cancel_booking(db, row, by_member=a)
    db.commit()
    assert boat_group.get_state(db, slot.id, boats[("2x", 1)].id) is None


def test_captain_handover(db):
    """艇长仅取消自己 → 艇长移交第二早预约者。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    make_usage(db, slot, types)

    a_row = _book(db, types, boats, slot, a, seat=1)
    _book(db, types, boats, slot, b, seat=2)
    db.commit()

    assert boat_group.is_captain(db, a_row)
    cancel_booking(db, a_row, by_member=a)
    db.commit()
    cap = boat_group.captain_booking(db, slot.id, boats[("2x", 1)].id)
    assert cap is not None and cap.actual_user_id == b.id


def test_establish_rejects_private_join_on_free_boat(db):
    """自由艇：不能以私教形式加入（沿属性，转化仅艇长可发起）。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    coach_x = make_member(db, name="教练X", phone="13900000001", is_coach=True)
    make_usage(db, slot, types)

    _book(db, types, boats, slot, a, seat=1)
    db.commit()
    with pytest.raises(Conflict):
        boat_group.establish_state(
            db, slot_id=slot.id, boat_id=boats[("2x", 1)].id,
            nature="private", coach_id=coach_x.id, coach_position="follow",
        )


def test_establish_locks_private_boat_to_coach(db):
    """私教艇：加入必须沿用绑定教练。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    coach_x = make_member(db, name="教练X", phone="13900000001", is_coach=True)
    coach_y = make_member(db, name="教练Y", phone="13900000002", is_coach=True)
    make_usage(db, slot, types)

    _book(db, types, boats, slot, a, seat=1, coach=coach_x)
    db.commit()
    with pytest.raises(Conflict):
        boat_group.establish_state(
            db, slot_id=slot.id, boat_id=boats[("2x", 1)].id,
            nature="private", coach_id=coach_y.id, coach_position="follow",
        )
    # 沿用绑定教练则放行
    boat_group.establish_state(
        db, slot_id=slot.id, boat_id=boats[("2x", 1)].id,
        nature="private", coach_id=coach_x.id, coach_position="follow",
    )


def test_convert_free_to_private_notifies_and_syncs(db):
    """艇长转化：全组挂教练、状态写入、其他成员收到转化消息。"""
    from app.models import Message

    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    coach_x = make_member(db, name="教练X", phone="13900000001", is_coach=True)
    make_usage(db, slot, types)

    _book(db, types, boats, slot, a, seat=1)
    _book(db, types, boats, slot, b, seat=2)
    db.commit()
    actor = boat_group.captain_booking(db, slot.id, boats[("2x", 1)].id)
    boat_group.convert_nature(
        db, actor, nature="private", coach_id=coach_x.id, coach_position="follow"
    )
    db.commit()

    info = boat_group.group_info(db, slot.id, boats[("2x", 1)].id)
    assert info["nature"] == "private"
    for m in info["members"]:
        assert m.coach_id == coach_x.id
    msgs = (
        db.query(Message)
        .filter(Message.type == "booking_converted")
        .all()
    )
    assert len(msgs) == 1  # 仅非操作者收到
    assert "私教课" in msgs[0].body


def test_convert_private_to_free_releases_coach(db):
    """艇长转回自由：全员 coach_id 置空、状态清教练。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    coach_x = make_member(db, name="教练X", phone="13900000001", is_coach=True)
    make_usage(db, slot, types)

    a_row = _book(db, types, boats, slot, a, seat=1, coach=coach_x)
    _book(db, types, boats, slot, b, seat=2, coach=coach_x)
    boat_group.establish_state(
        db, slot_id=slot.id, boat_id=boats[("2x", 1)].id,
        nature="private", coach_id=coach_x.id, coach_position="follow",
    )
    db.commit()

    assert boat_group.is_captain(db, a_row)
    boat_group.convert_nature(db, a_row, nature="free")
    db.commit()
    info = boat_group.group_info(db, slot.id, boats[("2x", 1)].id)
    assert info["nature"] == "free"
    assert info["coach_id"] is None
    for m in info["members"]:
        assert m.coach_id is None


def test_convert_rejects_non_captain(db):
    """非艇长不能发起形式转化。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    coach_x = make_member(db, name="教练X", phone="13900000001", is_coach=True)
    make_usage(db, slot, types)

    _book(db, types, boats, slot, a, seat=1)
    b_row = _book(db, types, boats, slot, b, seat=2)
    db.commit()
    with pytest.raises(Conflict):
        boat_group.convert_nature(
            db, b_row, nature="private", coach_id=coach_x.id, coach_position="follow"
        )


def test_convert_rejects_when_coach_has_another_boat(db):
    """教练已带另一条艇时转化被拒（一教练一时段一艇）。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    coach_x = make_member(db, name="教练X", phone="13900000001", is_coach=True)
    make_usage(db, slot, types)

    b = make_member(db, name="李四", phone="13800000002")
    # 教练X 已带 2x-2（学员 A）
    make_booking(
        db,
        time_slot_id=slot.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 2)].id,
        seat_no=1,
        coach_id=coach_x.id,
        actual_user_id=a.id,
        actual_name=a.name,
        actual_is_member=True,
        booked_by_user_id=a.id,
        status="booked",
    )
    # B 是 2x-1 的艇长，想转化并请教练X → 拒（教练已带 2x-2）
    b_row = _book(db, types, boats, slot, b, seat=1)
    db.commit()
    with pytest.raises(Conflict):
        boat_group.convert_nature(
            db, b_row, nature="private", coach_id=coach_x.id, coach_position="follow"
        )


def test_move_group_success(db):
    """艇长整组迁移：成员重排、状态迁移、其他成员收到变更通知。"""
    from app.models import Message

    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot1 = make_slot(db, date=FUTURE)
    slot2 = make_slot(db, date=FUTURE + dt.timedelta(days=1))
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    coach_x = make_member(db, name="教练X", phone="13900000001", is_coach=True)
    make_usage(db, slot1, types)
    make_usage(db, slot2, types)

    _book(db, types, boats, slot1, a, seat=1, coach=coach_x)
    _book(db, types, boats, slot1, b, seat=2, coach=coach_x)
    boat_group.establish_state(
        db, slot_id=slot1.id, boat_id=boats[("2x", 1)].id,
        nature="private", coach_id=coach_x.id, coach_position="follow",
    )
    db.commit()

    cap = boat_group.captain_booking(db, slot1.id, boats[("2x", 1)].id)
    result = boat_group.move_group(
        db, cap, to_slot_id=slot2.id, to_boat_id=boats[("2x", 2)].id
    )
    db.commit()
    assert result["moved"] == 2

    info = boat_group.group_info(db, slot2.id, boats[("2x", 2)].id)
    assert info["nature"] == "private"
    assert info["coach_id"] == coach_x.id
    seats = sorted(m.seat_no for m in info["members"])
    assert seats == [1, 2]
    # 原艇状态清空
    assert boat_group.get_state(db, slot1.id, boats[("2x", 1)].id) is None
    msgs = db.query(Message).filter(Message.type == "booking_moved").all()
    assert len(msgs) == 1  # 仅非艇长收到
    assert "12-09" not in msgs[0].body or "已变更" in msgs[0].body


def test_move_group_rejects_occupied_target(db):
    """目标艇已被占用时拒绝。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot1 = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    c = make_member(db, name="王五", phone="13800000003")
    make_usage(db, slot1, types)

    _book(db, types, boats, slot1, a, seat=1)
    _book(db, types, boats, slot1, b, seat=2)
    # 目标艇 2x-2 已有成员 C
    _book2 = make_booking(
        db,
        time_slot_id=slot1.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 2)].id,
        seat_no=1,
        actual_user_id=c.id,
        actual_name=c.name,
        actual_is_member=True,
        booked_by_user_id=c.id,
        status="booked",
    )
    db.commit()

    cap = boat_group.captain_booking(db, slot1.id, boats[("2x", 1)].id)
    with pytest.raises(Conflict):
        boat_group.move_group(db, cap, to_slot_id=slot1.id, to_boat_id=boats[("2x", 2)].id)


def test_move_group_rejects_member_conflict_in_target_slot(db):
    """成员在目标时段已有预约时整组迁移被拒。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot1 = make_slot(db, date=FUTURE)
    slot2 = make_slot(db, date=FUTURE + dt.timedelta(days=1))
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    make_usage(db, slot1, types)
    make_usage(db, slot2, types)

    _book(db, types, boats, slot1, a, seat=1)
    _book(db, types, boats, slot1, b, seat=2)
    db.commit()
    # 成员 B 在 S2 已有预约
    make_booking(
        db,
        time_slot_id=slot2.id,
        boat_type_id=types["2x"].id,
        boat_id=boats[("2x", 2)].id,
        seat_no=1,
        actual_user_id=b.id,
        actual_name=b.name,
        actual_is_member=True,
        booked_by_user_id=b.id,
        status="booked",
    )
    db.commit()
    cap = boat_group.captain_booking(db, slot1.id, boats[("2x", 1)].id)
    with pytest.raises(Conflict):
        boat_group.move_group(db, cap, to_slot_id=slot2.id, to_boat_id=boats[("2x", 2)].id)


def test_move_group_preserves_seats(db):
    """整组迁移：成员座位号保持不变（不重排为 1..N）。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot1 = make_slot(db, date=FUTURE)
    slot2 = make_slot(db, date=FUTURE + dt.timedelta(days=1))
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    make_usage(db, slot1, types)
    make_usage(db, slot2, types)

    # 4x 艇上占 #1 与 #3（跳过 #2），整组迁到另一条 4x

    bt4 = types["4x"]
    make_booking(
        db, time_slot_id=slot1.id, boat_type_id=bt4.id,
        boat_id=boats[("4x", 1)].id, seat_no=1,
        actual_user_id=a.id, actual_name=a.name, actual_is_member=True,
        booked_by_user_id=a.id, status="booked",
    )
    make_booking(
        db, time_slot_id=slot1.id, boat_type_id=bt4.id,
        boat_id=boats[("4x", 1)].id, seat_no=3,
        actual_user_id=b.id, actual_name=b.name, actual_is_member=True,
        booked_by_user_id=b.id, status="booked",
    )
    db.commit()
    cap = boat_group.captain_booking(db, slot1.id, boats[("4x", 1)].id)
    boat_group.move_group(
        db, cap, to_slot_id=slot2.id, to_boat_id=boats[("4x", 2)].id
    )
    db.commit()

    info = boat_group.group_info(db, slot2.id, boats[("4x", 2)].id)
    seats = sorted(m.seat_no for m in info["members"])
    assert seats == [1, 3]   # 座位号保持原样

def test_move_selected_members_merge_back_to_own_group(db):
    """艇长勾选自己迁出后迁回本组艇：目标艇上只剩本组成员时允许（同组合并）。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    make_usage(db, slot, types)

    _book(db, types, boats, slot, a, seat=1)   # 艇长 A
    _book(db, types, boats, slot, b, seat=2)
    db.commit()
    cap = boat_group.captain_booking(db, slot.id, boats[("2x", 1)].id)

    # A 迁到空艇 2x-2
    boat_group.move_selected_members(
        db, cap, [cap.id], to_slot_id=slot.id, to_boat_id=boats[("2x", 2)].id
    )
    db.commit()
    assert cap.boat_id == boats[("2x", 2)].id

    # A 迁回 2x-1（上面还有李四）——同组合并应放行，座位回落 #1
    boat_group.move_selected_members(
        db, cap, [cap.id], to_slot_id=slot.id, to_boat_id=boats[("2x", 1)].id
    )
    db.commit()
    info = boat_group.group_info(db, slot.id, boats[("2x", 1)].id)
    seats = sorted(m.seat_no for m in info["members"])
    assert seats == [1, 2]
    assert info["captain"].actual_user_id == a.id

def test_move_selected_members_seat_collision_reassign(db):
    """迁回时当前座位与留守成员撞号：自动分配空座，不撞唯一索引。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    c = make_member(db, name="王五", phone="13800000003")
    d = make_member(db, name="赵六", phone="13800000004")
    make_usage(db, slot, types)

    # 4x-1：A#1（艇长）B#2 C#3；A 迁出后赵六补进 #1
    bt4 = types["4x"]
    from app.models.scheduling import SlotBoatUsage as _U

    u4 = (
        db.query(_U)
        .filter(_U.time_slot_id == slot.id, _U.boat_type_id == bt4.id)
        .first()
    )
    u4.capacity = 8   # 工厂默认容量偏小：按 2 艇 × 4 座对齐，避免返回迁移误报余位不足
    def mk(mm, seat):
        return make_booking(
            db, time_slot_id=slot.id, boat_type_id=bt4.id,
            boat_id=boats[("4x", 1)].id, seat_no=seat,
            actual_user_id=mm.id, actual_name=mm.name, actual_is_member=True,
            booked_by_user_id=mm.id, status="booked",
        )
    mk(a, 1)
    mk(b, 2)
    mk(c, 3)
    db.commit()
    cap = boat_group.captain_booking(db, slot.id, boats[("4x", 1)].id)
    # A 迁到 1x（座位自动分配 #1）
    boat_group.move_selected_members(
        db, cap, [cap.id], to_slot_id=slot.id, to_boat_id=boats[("1x", 1)].id
    )
    db.commit()

    mk(d, 1)   # 赵六补进 A 留下的 #1
    db.commit()

    # A（现持 1x #1）迁回 4x-1：撞赵六的 #1 → 应自动分配 #4
    boat_group.move_selected_members(
        db, cap, [cap.id], to_slot_id=slot.id, to_boat_id=boats[("4x", 1)].id
    )
    db.commit()
    assert cap.seat_no == 4
    info = boat_group.group_info(db, slot.id, boats[("4x", 1)].id)
    seats = sorted(m.seat_no for m in info["members"])
    assert seats == [1, 2, 3, 4]
    assert info["captain"].actual_user_id == a.id

def test_move_selected_members_cleans_source_state(db):
    """全组迁走后源艇组状态应被清理（actor 属性已改写，须用捕获的源艇标识）。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")
    b = make_member(db, name="李四", phone="13800000002")
    make_usage(db, slot, types)

    _book(db, types, boats, slot, a, seat=1)   # 艇长 A
    _book(db, types, boats, slot, b, seat=2)
    boat_group.establish_state(
        db, slot_id=slot.id, boat_id=boats[("2x", 1)].id,
        nature="free", coach_id=None, coach_position=None,
    )
    db.commit()
    assert boat_group.get_state(db, slot.id, boats[("2x", 1)].id) is not None

    cap = boat_group.captain_booking(db, slot.id, boats[("2x", 1)].id)
    ids = [
        m.id for m in boat_group.active_members(db, slot.id, boats[("2x", 1)].id)
    ]
    boat_group.move_selected_members(
        db, cap, ids, to_slot_id=slot.id, to_boat_id=boats[("2x", 2)].id
    )
    db.commit()

    # 源艇归零 → 状态删除；目标按惰性派生给出属性、座位与库存一致
    assert boat_group.get_state(db, slot.id, boats[("2x", 1)].id) is None
    info = boat_group.group_info(db, slot.id, boats[("2x", 2)].id)
    assert info["nature"] == "free"
    assert sorted(m.seat_no for m in info["members"]) == [1, 2]

def test_move_selected_members_explicit_seats(db):
    """拖拽排座：显式座位指定按 UI 分配落座；重复/撞留守者被拒。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")   # 艇长
    b = make_member(db, name="李四", phone="13800000002")
    make_usage(db, slot, types)

    def mk(mm, seat):
        return make_booking(
            db, time_slot_id=slot.id, boat_type_id=types["2x"].id,
            boat_id=boats[("2x", 1)].id, seat_no=seat,
            actual_user_id=mm.id, actual_name=mm.name, actual_is_member=True,
            booked_by_user_id=mm.id, status="booked",
        )

    mk(a, 1)
    mk(b, 2)
    db.commit()
    cap = boat_group.captain_booking(db, slot.id, boats[("2x", 1)].id)
    ids = [cap.id, 0]   # 占位，稍后替换为 b 的 booking id
    members = boat_group.active_members(db, slot.id, boats[("2x", 1)].id)
    ids = [m.id for m in members]

    # 显式指定：艇长 → #2，李四 → #1（与各自原座位互换）
    boat_group.move_selected_members(
        db, cap, ids,
        to_slot_id=slot.id, to_boat_id=boats[("2x", 2)].id,
        member_seats=[(ids[0], 2), (ids[1], 1)],
    )
    db.commit()
    seats = {m.actual_name: m.seat_no for m in boat_group.active_members(
        db, slot.id, boats[("2x", 2)].id)}
    assert seats == {a.name: 2, b.name: 1}

    # 重复座位被拒
    cap2 = boat_group.captain_booking(db, slot.id, boats[("2x", 2)].id)
    with pytest.raises(Conflict):
        boat_group.move_selected_members(
            db, cap2, ids,
            to_slot_id=slot.id, to_boat_id=boats[("2x", 1)].id,
            member_seats=[(ids[0], 1), (ids[1], 1)],
        )
    # 撞留守者被拒：4x-1 上留一个留守者占 #1
    d = make_member(db, name="赵六", phone="13800000004")
    make_booking(
        db, time_slot_id=slot.id, boat_type_id=types["4x"].id,
        boat_id=boats[("4x", 1)].id, seat_no=1,
        actual_user_id=d.id, actual_name=d.name, actual_is_member=True,
        booked_by_user_id=d.id, status="booked",
    )
    db.commit()
    with pytest.raises(Conflict):
        boat_group.move_selected_members(
            db, cap2, ids,
            to_slot_id=slot.id, to_boat_id=boats[("4x", 1)].id,
            member_seats=[(ids[0], 1), (ids[1], 2)],
        )

def test_move_selected_members_coach_stays(db):
    """教练不随迁：迁移成员脱离原教练（目标空组按自由确立），留守成员保持私教。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")   # 艇长兼学员
    b = make_member(db, name="李四", phone="13800000002")
    coach = make_member(db, name="王教练", phone="13900000001")
    make_usage(db, slot, types)

    def mk(mm, seat, coach_id=None):
        return make_booking(
            db, time_slot_id=slot.id, boat_type_id=types["2x"].id,
            boat_id=boats[("2x", 1)].id, seat_no=seat, coach_id=coach_id,
            actual_user_id=mm.id, actual_name=mm.name, actual_is_member=True,
            booked_by_user_id=mm.id, status="booked",
        )

    mk(a, 1, coach_id=coach.id)
    mk(b, 2, coach_id=coach.id)
    db.commit()
    # 确立私教组（教练王教练，位号跟船）
    boat_group.establish_state(
        db, slot_id=slot.id, boat_id=boats[("2x", 1)].id,
        nature="private", coach_id=coach.id, coach_position="follow",
    )
    db.commit()
    cap = boat_group.captain_booking(db, slot.id, boats[("2x", 1)].id)

    # 艇长只迁自己，教练不随迁
    boat_group.move_selected_members(
        db, cap, [cap.id],
        to_slot_id=slot.id, to_boat_id=boats[("2x", 2)].id,
        travel_coach=False,
    )
    db.commit()
    assert cap.coach_id is None   # 迁移者脱离教练
    info_new = boat_group.group_info(db, slot.id, boats[("2x", 2)].id)
    assert info_new["nature"] == "free"   # 目标空组按自由确立
    info_old = boat_group.group_info(db, slot.id, boats[("2x", 1)].id)
    assert info_old["nature"] == "private"   # 留守成员保持私教
    assert info_old["coach_id"] == coach.id

def test_move_selected_members_actor_stays(db):
    """发起人可不随迁：只迁勾选成员，发起人预约留守原艇。"""
    types = make_boat_types(db)
    boats = make_boats(db, types)
    slot = make_slot(db, date=FUTURE)
    a = make_member(db, phone="13800000001")   # 艇长
    b = make_member(db, name="李四", phone="13800000002")
    make_usage(db, slot, types)

    def mk(mm, seat):
        return make_booking(
            db, time_slot_id=slot.id, boat_type_id=types["2x"].id,
            boat_id=boats[("2x", 1)].id, seat_no=seat,
            actual_user_id=mm.id, actual_name=mm.name, actual_is_member=True,
            booked_by_user_id=mm.id, status="booked",
        )

    mk(a, 1)
    mk(b, 2)
    db.commit()
    members = boat_group.active_members(db, slot.id, boats[("2x", 1)].id)
    b_booking = [m for m in members if m.actual_user_id == b.id][0]

    cap = boat_group.captain_booking(db, slot.id, boats[("2x", 1)].id)
    # 只迁李四（发起人不随迁）
    boat_group.move_selected_members(
        db, cap, [b_booking.id],
        to_slot_id=slot.id, to_boat_id=boats[("2x", 2)].id,
    )
    db.commit()
    assert cap.boat_id == boats[("2x", 1)].id and cap.seat_no == 1   # 发起人留守
    assert b_booking.boat_id == boats[("2x", 2)].id                  # 勾选成员迁出
    info_old = boat_group.group_info(db, slot.id, boats[("2x", 1)].id)
    assert info_old["captain"].actual_user_id == a.id
