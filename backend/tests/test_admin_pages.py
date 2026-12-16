"""Task 9.x：PC 管理后台页面。"""

import datetime as dt
import re

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models import ClubHours, Member
from app.security.password import verify_password
from app.services import members as member_service

PAGES = [
    "/admin",
    "/admin/boats",
    "/admin/members",
    "/admin/hours",
    "/admin/coaches",
    "/admin/announcements",
    "/admin/attendance",
]


def _staff(db, name="运营", phone="13700000001"):
    m = member_service.create_member(
        db,
        name=name,
        id_type="id_card",
        id_number="330106199001010001",
        phone=phone,
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
        is_coach=True,
        role_bits=7,  # 会员|教练|管理
        password="s3cret-pass",  # 带教练/管理位的账号必须设置密码
    )
    member_service.bind_openid(db, m, f"openid-{m.id}")
    db.commit()
    return m


def _login(client: TestClient, phone="13700000001"):
    """登录拿 Cookie；之后的请求由 client 自动携带。"""
    resp = client.post(
        "/admin/login",
        data={"phone": phone, "password": "s3cret-pass"},
        follow_redirects=False,
    )
    assert resp.status_code == 303, resp.text


def _member(db, name="普通会员", phone="13700000009"):
    m = member_service.create_member(
        db,
        name=name,
        id_type="id_card",
        id_number="330106199001010002",
        phone=phone,
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    member_service.bind_openid(db, m, f"openid-{m.id}")
    db.commit()
    return m


@pytest.mark.parametrize("path", PAGES)
def test_admin_pages_render(client: TestClient, db, path):
    _staff(db)
    _login(client)
    resp = client.get(path)
    assert resp.status_code == 200, resp.text
    assert "赛艇俱乐部" in resp.text


def test_admin_requires_login(client: TestClient):
    resp = client.get("/admin", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"].startswith("/admin/login")


def test_admin_rejects_non_staff_member(client: TestClient, db):
    _member(db)
    resp = client.post(
        "/admin/login",
        data={"phone": "13700000009", "password": "s3cret-pass"},
        follow_redirects=False,
    )
    assert resp.status_code == 401


def test_admin_home_shows_today_stats(client: TestClient, db):
    _staff(db)
    _login(client)
    resp = client.get("/admin")
    assert "今日概览" in resp.text
    assert "今日预约" in resp.text


def test_boats_page_lists_boat_types(client: TestClient, db):
    from app.seed import seed_all

    seed_all(db, days=1)
    db.commit()
    _staff(db)
    _login(client)
    resp = client.get("/admin/boats")
    assert resp.status_code == 200
    assert "4x" in resp.text
    assert "艇型库存" in resp.text


def test_create_member_form_creates_member(client: TestClient, db):
    _staff(db)
    _login(client)
    resp = client.post(
        "/admin/members",
        data={
            "name": "新会员",
            "id_type": "id_card",
            "id_number": "330106199001019999",
            "phone": "13611112222",
            "ec_name": "张父",
            "ec_relation": "父亲",
            "ec_phone": "13722223333",
            "membership_start": "2026-01-01",
            "membership_end": "2027-12-31",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert db.scalars(select(Member).where(Member.phone == "13611112222")).first()


def test_create_window_form_rejects_bad_duration(client: TestClient, db):
    _staff(db)
    _login(client)
    resp = client.post(
        "/admin/hours",
        data={"weekday": "0", "start_time": "08:00", "end_time": "11:30"},
        follow_redirects=False,
    )
    assert resp.status_code == 409
    # 停在「可预约时间范围」页并显示错误条，不是一页 JSON
    assert resp.headers["content-type"].startswith("text/html")
    assert "可预约时间范围" in resp.text and "2 小时" in resp.text
    assert db.scalars(select(ClubHours)).all() == []


def test_create_window_form_accepts_two_hour_window(client: TestClient, db):
    _staff(db)
    _login(client)
    resp = client.post(
        "/admin/hours",
        data={"weekday": "0", "start_time": "08:00", "end_time": "12:00"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert len(db.scalars(select(ClubHours)).all()) == 1


# --------------------------------------------------------------------------
# 表单出错：停留在原页面看到错误条，已填的内容不丢
# --------------------------------------------------------------------------
def test_exception_form_error_is_shown_on_hours_page(client: TestClient, db):
    _staff(db)
    _login(client)
    resp = client.post(
        "/admin/hours/exceptions",
        data={"date": "2026-12-20", "mode": "extra"},  # 加开时段却没填起止时间
        follow_redirects=False,
    )
    assert resp.status_code == 409
    assert resp.headers["content-type"].startswith("text/html")
    assert "加开时段必须指定起止时间" in resp.text


def test_hours_page_forms_submit_without_leaving_the_page(client: TestClient, db):
    """三个新增表单都标了页内提交，并留了显示错误的位置：出错时已填的内容留在原处。"""
    _staff(db)
    _login(client)
    html = client.get("/admin/hours").text
    assert len(re.findall(r"<form[^>]*data-inline-error", html)) == 3
    assert html.count("data-form-error hidden") == 3


def test_deleting_a_slot_with_bookings_shows_error_on_hours_page(client: TestClient, db):
    from tests.factories import (
        make_boat_types,
        make_booking,
        make_member,
        make_slot,
        make_usage,
    )

    types = make_boat_types(db)
    slot = make_slot(db, date=dt.date.today() + dt.timedelta(days=2))
    make_usage(db, slot, types)
    member = make_member(db)
    make_booking(
        db,
        time_slot_id=slot.id,
        boat_type_id=types["2x"].id,
        actual_user_id=member.id,
        actual_name=member.name,
        booked_by_user_id=member.id,
        status="booked",
    )
    db.commit()
    _staff(db)
    _login(client)

    resp = client.post(f"/admin/hours/slots/{slot.id}/delete", follow_redirects=False)
    assert resp.status_code == 400
    assert resp.headers["content-type"].startswith("text/html")
    assert "该时段有 1 条预约" in resp.text


def test_saving_a_missing_announcement_shows_an_error_page(client: TestClient, db):
    _staff(db)
    _login(client)
    resp = client.post(
        "/admin/announcements/99999/edit", data={"title": "t", "body": "b"}, follow_redirects=False
    )
    assert resp.status_code == 404
    assert resp.headers["content-type"].startswith("text/html")
    assert "公告不存在" in resp.text


def test_publish_announcement_form(client: TestClient, db):
    from app.models import Announcement

    _staff(db)
    _login(client)
    resp = client.post(
        "/admin/announcements",
        data={
            "title": "周六封航",
            "body": "本周六因赛事封航，全天课程取消。",
            "scope_type": "all",
            "pinned": "1",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert db.scalars(select(Announcement)).first().title == "周六封航"


def test_static_css_is_served(client: TestClient):
    resp = client.get("/static/admin.css")
    assert resp.status_code == 200
    assert "sidebar" in resp.text or ".side" in resp.text

def test_member_edit_dialog_and_save(client: TestClient, db):
    """成员列表页内含编辑弹窗；提交后属性与有效期一并保存。"""
    _staff(db)
    _login(client)
    member = member_service.create_member(
        db,
        name="被编辑人",
        id_type="id_card",
        id_number="330106199001017777",
        phone="13800000777",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    db.commit()

    # 列表页包含该成员的编辑弹窗（含权限复选框与有效期字段）
    resp = client.get("/admin/members")
    assert resp.status_code == 200
    assert f'id="edit-{member.id}"' in resp.text
    assert "确认保存" in resp.text
    assert 'name="roles"' in resp.text

    # 弹窗提交（POST edit）：昵称 + 权限位 + 登录密码 + 有效期一并保存
    # （提为教练必须同时给密码：带教练/管理位的账号不能停在默认密码上）
    resp = client.post(
        f"/admin/members/{member.id}/edit",
        data={
            "nickname": "小被编",
            "gender": "female",
            "roles": ["1", "2"],           # 会员+教练 = 3
            "password": "coach-pass-1",
            "avatar_url": "",
            "ec_name": "联系人",
            "ec_relation": "父亲",
            "ec_phone": "13711112222",
            "membership_start": "2026-06-01",
            "membership_end": "2028-06-01",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(member)
    assert member.nickname == "小被编"
    assert member.gender == "female"
    assert member.role_bits == 3
    assert verify_password("coach-pass-1", member.password_hash) is True
    assert member.membership_start == dt.date(2026, 6, 1)
    assert member.membership_end == dt.date(2028, 6, 1)

    # 列表页不再渲染行内调有效期表单（并入弹窗）
    resp = client.get("/admin/members")
    assert "调有效期" not in resp.text

def test_disable_member_blocks_booking(client: TestClient, db):
    """禁用成员：立即无法预约课程；启用后恢复。"""
    _staff(db)
    _login(client)
    member = member_service.create_member(
        db,
        name="被禁用人",
        id_type="id_card",
        id_number="330106199001016666",
        phone="13800006666",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    member_service.bind_openid(db, member, f"openid-{member.id}")
    member.safety_confirmed_at = dt.datetime.now()
    db.commit()

    # 禁用
    resp = client.post(
        f"/admin/members/{member.id}/status",
        data={"status": "disabled"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(member)
    assert member.status == "disabled"

    # 禁用后无法预约（双保险：登录态失效 + 约课资格校验）
    from app.errors import Conflict

    with pytest.raises(Conflict, match="禁用"):
        member_service.assert_booking_allowed(member, dt.date(2026, 6, 1))

    # 列表页显示已禁用与启用按钮
    resp = client.get("/admin/members")
    assert "已禁用" in resp.text
    assert "启用" in resp.text

    # 启用恢复
    resp = client.post(
        f"/admin/members/{member.id}/status",
        data={"status": "active"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(member)
    assert member.status == "active"


def test_create_member_dialog_renders_not_inline(client: TestClient, db):
    """新增成员按钮 + 弹窗，页面不再内联展示新增表单。"""
    _staff(db)
    _login(client)
    resp = client.get("/admin/members")
    assert resp.status_code == 200
    assert "create-dialog" in resp.text
    assert "新增成员" in resp.text
    # 内联表单不再出现：表单在 dialog 里，页面 body 不直接含「确认新增」之外的新增面板
    assert resp.text.index("create-dialog") < resp.text.index("确认新增")
    # 内联新增面板已移除：弹窗标题只出现在 create-dialog 之后
    assert resp.text.index("新增成员</h2>") > resp.text.index("create-dialog")

def test_admin_can_edit_name_and_phone(client: TestClient, db):
    """管理员在编辑弹窗里可改姓名与手机号；用户侧不可（接口不接收）。"""
    _staff(db)
    _login(client)
    member = member_service.create_member(
        db,
        name="原名",
        id_type="id_card",
        id_number="330106199001015555",
        phone="13800005555",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    db.commit()

    resp = client.post(
        f"/admin/members/{member.id}/edit",
        data={
            "name": "改后名",
            "phone": "13900005555",
            "nickname": "昵称不变逻辑",
            "roles": ["1"],
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(member)
    assert member.name == "改后名"
    assert member.phone == "13900005555"

    # 手机号撞其他成员 → 409 且不改
    other = member_service.create_member(
        db,
        name="占用者",
        id_type="id_card",
        id_number="330106199001054444",
        phone="13700004444",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    db.commit()
    resp = client.post(
        f"/admin/members/{member.id}/edit",
        data={"name": member.name, "phone": other.phone, "roles": ["1"]},
    )
    assert resp.status_code == 409
    db.refresh(member)
    assert member.phone == "13900005555"


def test_member_self_can_edit_identity_fields(db):
    """用户可自助改姓名/手机号/证件；唯一性校验防冒用。"""
    m = member_service.create_member(
        db,
        name="自助人",
        id_type="id_card",
        id_number="330106199001022222",
        phone="13800002222",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    other = member_service.create_member(
        db,
        name="别人",
        id_type="id_card",
        id_number="330106199001023333",
        phone="13800003333",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    db.commit()

    member_service.update_self_profile(
        db,
        m,
        name="自助人改名",
        phone="13900002222",
        id_number="E87654321",
        id_type="passport",
        nickname="昵称",
        gender="female",
    )
    db.commit()
    db.refresh(m)
    assert m.name == "自助人改名"
    assert m.phone == "13900002222"
    assert m.id_type == "passport"
    from app.services.members import _id_tail_matches

    assert _id_tail_matches(m, "4321")

    # 手机号撞别人 → 拒
    from app.errors import Conflict

    with pytest.raises(Conflict, match="手机号"):
        member_service.update_self_profile(db, m, phone=other.phone)
    # 证件号撞别人 → 拒
    with pytest.raises(Conflict, match="证件号"):
        member_service.update_self_profile(
            db, m, id_number="330106199001023333", id_type="id_card"
        )
    db.rollback()

def test_admin_can_edit_id_number(client: TestClient, db):
    """管理员在编辑弹窗里可改证件号：重新加密存储、撞唯一被拒。"""
    _staff(db)
    _login(client)
    member = member_service.create_member(
        db,
        name="持证人",
        id_type="id_card",
        id_number="330106199001033333",
        phone="13800003333",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    other = member_service.create_member(
        db,
        name="另一位",
        id_type="id_card",
        id_number="330106199001044444",
        phone="13800004444",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    db.commit()

    # 改成新证件号（换类型为护照一起改）
    resp = client.post(
        f"/admin/members/{member.id}/edit",
        data={
            "name": member.name,
            "phone": member.phone,
            "id_type": "passport",
            "id_number": "E12345678",
            "roles": ["1"],
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(member)
    assert member.id_type == "passport"
    from app.services.members import _id_tail_matches

    assert _id_tail_matches(member, "5678")  # 新证件号可按后四位匹配登录

    # 撞另一位已有证件号 → 409 且不改
    resp = client.post(
        f"/admin/members/{member.id}/edit",
        data={
            "name": member.name,
            "phone": member.phone,
            "id_type": "id_card",
            "id_number": "330106199001044444",
            "roles": ["1"],
        },
    )
    assert resp.status_code == 409
    db.refresh(member)
    assert member.id_number_hash != other.id_number_hash

def test_contact_column_reveal_via_cookie_with_audit(client: TestClient, db):
    """表头眼睛：批量展开整列完整手机/证件号，一次点击写一条批量审计。"""
    _staff(db)
    _login(client)
    ids = []
    for i in range(3):
        m = member_service.create_member(
            db,
            name=f"列测试{i}",
            id_type="id_card",
            id_number=f"33010619900108000{i}",
            phone=f"1380000800{i}",
            membership_start=dt.date(2026, 1, 1),
            membership_end=dt.date(2027, 12, 31),
        )
        ids.append(m.id)
    db.commit()

    # 列表页：不再展示手机号/证件号列（含眼睛按钮与脱敏值）
    resp = client.get("/admin/members")
    assert resp.status_code == 200
    assert 'id="eye-phone"' not in resp.text
    assert 'id="eye-idno"' not in resp.text
    assert "col-phone" not in resp.text
    # 行信息弹窗（data-info）仅含脱敏值
    assert "138****8000" in resp.text
    assert "3301**********0000" in resp.text

    # 批量 reveal：返回完整值并写一条批量审计
    from sqlalchemy import func, select

    from app.models import AuditLog

    before = db.scalar(select(func.count(AuditLog.id)))
    resp = client.post(
        "/api/admin/members/reveal", json={"member_ids": ids}
    )
    assert resp.status_code == 200
    items = resp.json()["data"]["items"]
    assert {it["id"] for it in items} == set(ids)
    assert items[0]["phone"].startswith("1380000800")
    assert items[0]["id_number"].startswith("3301061990010800")

    after_rows = db.scalars(
        select(AuditLog).order_by(AuditLog.id.desc()).limit(1)
    ).all()
    assert after_rows[0].action == "member.batch_view_contact"
    after = db.scalar(select(func.count(AuditLog.id)))
    assert after == before + 1  # 一次点击一条审计

def test_member_self_updates_emergency_contact(db):
    """自助编辑里的紧急联系人：同时填写才生效，缺一被拒。"""
    from app.errors import Conflict
    from app.security.crypto import decrypt

    m = member_service.create_member(
        db,
        name="EC自助",
        id_type="id_card",
        id_number="330106199001095555",
        phone="13800009555",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    db.commit()

    # 只填姓名不填电话 → 拒
    with pytest.raises(Conflict, match="同时填写"):
        member_service.update_self_profile(db, m, ec_name="张紧急")
    db.rollback()

    # 同时填写 → 生效且加密存储
    member_service.update_self_profile(
        db, m, ec_name="张紧急", ec_relation="母亲", ec_phone="13700009999"
    )
    db.commit()
    db.refresh(m)
    assert m.ec_name == "张紧急"
    assert m.ec_relation == "母亲"
    assert decrypt(m.ec_phone_enc) == "13700009999"


# --------------------------------------------------------------------------
# 成员页：敏感信息只脱敏下发，明文点开编辑时经带审计的接口拉取
# --------------------------------------------------------------------------
CONTACT_MEMBER = dict(
    name="联系人甲",
    id_type="id_card",
    id_number="330106199001018888",
    phone="13800008888",
    ec_name="家长",
    ec_relation="父母",
    ec_phone="13700007777",
    membership_start=dt.date(2026, 1, 1),
    membership_end=dt.date(2027, 12, 31),
)


def test_members_page_never_embeds_plaintext_contact_info(client: TestClient, db):
    """列表页只下发脱敏值：完整手机号/证件号/紧急联系电话不进页面源码。"""
    _staff(db)
    _login(client)
    member = member_service.create_member(db, **CONTACT_MEMBER)
    db.commit()

    resp = client.get("/admin/members")
    assert resp.status_code == 200
    assert f'id="edit-{member.id}"' in resp.text  # 编辑弹窗仍内嵌在页面里
    for plaintext in (
        CONTACT_MEMBER["id_number"],  # 成员证件号
        CONTACT_MEMBER["phone"],  # 成员手机号
        CONTACT_MEMBER["ec_phone"],  # 成员紧急联系电话
        "330106199001010001",  # 操作人自己的证件号
        "13700000001",  # 操作人自己的手机号
    ):
        assert plaintext not in resp.text
    # 脱敏值仍在
    assert "138****8888" in resp.text
    assert "3301**********8888" in resp.text
    assert "137****7777" in resp.text
    # 编辑弹窗里的敏感输入框留空：点开弹窗时由前端经带审计的接口拉取明文回填
    assert 'data-reveal="phone"' in resp.text


def test_edit_form_blank_contact_fields_leave_them_unchanged(client: TestClient, db):
    """明文没载入（或管理员没改）就提交：手机号/证件号/紧急联系电话保持不变。"""
    from app.security.crypto import decrypt

    _staff(db)
    _login(client)
    member = member_service.create_member(db, **CONTACT_MEMBER)
    db.commit()

    resp = client.post(
        f"/admin/members/{member.id}/edit",
        data={
            "name": member.name,
            "phone": "",
            "id_number": "",
            "nickname": "只改昵称",
            "roles": ["1"],
            "ec_name": "家长",
            "ec_relation": "父母",
            "ec_phone": "",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(member)
    assert member.nickname == "只改昵称"
    assert member.phone == CONTACT_MEMBER["phone"]
    assert decrypt(member.id_number_enc) == CONTACT_MEMBER["id_number"]
    assert decrypt(member.ec_phone_enc) == CONTACT_MEMBER["ec_phone"]


def test_edit_form_can_clear_emergency_contact(client: TestClient, db):
    """留空不再等于清除；要清除需显式勾选。"""
    _staff(db)
    _login(client)
    member = member_service.create_member(db, **CONTACT_MEMBER)
    db.commit()

    resp = client.post(
        f"/admin/members/{member.id}/edit",
        data={"name": member.name, "roles": ["1"], "clear_ec": "1"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(member)
    assert member.ec_name is None
    assert member.ec_relation is None
    assert member.ec_phone_enc is None


# --------------------------------------------------------------------------
# 成员页：登录密码（带教练/管理位的账号不能停在默认密码上）
# --------------------------------------------------------------------------


def _legacy_coach_on_default_password(db, phone="13800006666") -> Member:
    """规则上线前留下的教练账号：带教练位，但仍是默认密码。"""
    m = member_service.create_member(
        db,
        name="老教练",
        id_type="id_card",
        id_number=f"33010619900101{phone[-4:]}",
        phone=phone,
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    m.role_bits = 3  # 会员|教练
    db.commit()
    return m


NEW_STAFF = {
    "name": "新教练",
    "id_type": "id_card",
    "id_number": "330106199001019998",
    "phone": "13611112223",
    "roles": ["1", "2"],  # 会员+教练
}
DEFAULT_PASSWORD_TAG = re.compile(r'<span class="tag warn"[^>]*>默认密码</span>')


def test_create_member_form_rejects_staff_role_without_password(client, db):
    _staff(db)
    _login(client)

    resp = client.post("/admin/members", data=NEW_STAFF, follow_redirects=False)
    assert resp.status_code == 409
    assert resp.headers["content-type"].startswith("text/html")  # 回成员页提示，不是一页 JSON
    assert "必须设置登录密码" in resp.text
    assert db.scalars(select(Member).where(Member.phone == NEW_STAFF["phone"])).first() is None


def test_create_member_form_sets_password_for_staff_role(client, db):
    _staff(db)
    _login(client)

    resp = client.post(
        "/admin/members", data={**NEW_STAFF, "password": "coach-pass-1"}, follow_redirects=False
    )
    assert resp.status_code == 303
    m = db.scalars(select(Member).where(Member.phone == NEW_STAFF["phone"])).one()
    assert verify_password("coach-pass-1", m.password_hash) is True


def test_member_form_password_length_error_is_shown_on_page(client, db):
    _staff(db)
    _login(client)

    resp = client.post(
        "/admin/members", data={**NEW_STAFF, "password": "123"}, follow_redirects=False
    )
    assert resp.status_code == 409
    assert resp.headers["content-type"].startswith("text/html")
    assert "8 到 64" in resp.text


def test_member_list_flags_staff_accounts_still_on_default_password(client, db):
    _staff(db)
    _login(client)
    legacy = _legacy_coach_on_default_password(db)

    resp = client.get("/admin/members")
    assert DEFAULT_PASSWORD_TAG.search(resp.text)

    # 只改别的字段也会被拦下：保存后这个账号仍带教练位且是默认密码
    resp = client.post(
        f"/admin/members/{legacy.id}/edit",
        data={"name": legacy.name, "nickname": "改昵称", "roles": ["1", "2"]},
        follow_redirects=False,
    )
    assert resp.status_code == 409
    assert resp.headers["content-type"].startswith("text/html")
    assert "必须设置登录密码" in resp.text
    db.refresh(legacy)
    assert legacy.nickname == "老教练"

    # 设置新密码后保存通过，标记消失
    resp = client.post(
        f"/admin/members/{legacy.id}/edit",
        data={
            "name": legacy.name,
            "nickname": "改昵称",
            "roles": ["1", "2"],
            "password": "coach-pass-1",
        },
        follow_redirects=False,
    )
    assert resp.status_code == 303
    resp = client.get("/admin/members")
    assert not DEFAULT_PASSWORD_TAG.search(resp.text)


def test_plain_member_on_default_password_is_not_flagged(client, db):
    """普通会员沿用默认密码（首次绑定微信要用），不算异常。"""
    _staff(db)
    _login(client)
    member_service.create_member(db, **CONTACT_MEMBER)
    db.commit()

    resp = client.get("/admin/members")
    assert not DEFAULT_PASSWORD_TAG.search(resp.text)


def test_edit_dialog_does_not_render_missing_emergency_contact_as_none(client, db):
    """没填紧急联系人的成员：弹窗里是空输入框，而不是字符串 "None"（保存时会被当成姓名写进库）。"""
    _staff(db)
    _login(client)
    no_contact = {**CONTACT_MEMBER, "ec_name": None, "ec_relation": None, "ec_phone": None}
    member = member_service.create_member(db, **no_contact)
    db.commit()

    resp = client.get("/admin/members")
    assert resp.status_code == 200
    assert 'name="ec_name" value="None"' not in resp.text
    # 不勾「清除紧急联系人」、也不填：原样提交不会写入 "None"
    resp = client.post(
        f"/admin/members/{member.id}/edit",
        data={"name": member.name, "roles": ["1"], "ec_name": "", "ec_relation": ""},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(member)
    assert member.ec_name is None


def test_set_member_password_route_refuses_default_for_staff(client, db):
    _staff(db)
    _login(client)
    legacy = _legacy_coach_on_default_password(db)

    resp = client.post(
        f"/admin/members/{legacy.id}/password",
        data={"password": "00000000"},
        follow_redirects=False,
    )
    assert resp.status_code == 409
    assert "默认密码" in resp.text


def test_login_page_copy_points_to_where_password_is_set(client: TestClient):
    """登录页提示要如实说明密码在哪设置（以前写的「设置初始密码」后台做不到）。"""
    resp = client.get("/admin/login")
    assert resp.status_code == 200
    assert "初始密码" not in resp.text
    assert "「成员管理」" in resp.text


# --------------------------------------------------------------------------
# 首页：数字与列表对得上，全取消的时段不留空表头
# --------------------------------------------------------------------------
def _today_with_bookings(db):
    """今天的两个时段：08:00 有 1 条有效预约 + 2 条已取消；10:00 只有 2 条已取消。

    直接造预约单：首页看的是今天的时段，而今天的课次往往已过「提前 2 小时」的预约截止。
    """
    from app.models import TimeSlot
    from app.services import booking as booking_service
    from tests.factories import (
        make_boat_types,
        make_boats,
        make_booking,
        make_member,
        make_usage,
    )

    types = make_boat_types(db)
    boats = make_boats(db, types)
    day = dt.date.today()
    slots = []
    for start, end in ((dt.time(8, 0), dt.time(10, 0)), (dt.time(10, 0), dt.time(12, 0))):
        s = TimeSlot(date=day, start_time=start, end_time=end)
        db.add(s)
        db.flush()
        make_usage(db, s, types)
        slots.append(s)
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

    kept = book(slots[0], people[0], 1, 1)
    cancelled = []
    for slot, member, boat_no, seat in (
        (slots[0], people[1], 1, 2),
        (slots[0], people[2], 2, 1),
        (slots[1], people[0], 1, 1),
        (slots[1], people[1], 2, 1),
    ):
        # 一人一时段只能有一条有效预约：约完立刻取消，下一条才建得出来
        b = book(slot, member, boat_no, seat)
        booking_service.cancel_booking(db, b)
        cancelled.append(b)
    db.commit()
    return {"kept": kept, "cancelled": cancelled}


def test_home_counts_only_bookings_that_are_still_on(client: TestClient, db):
    """「今日预约」与时段条上的「人次」不含已取消；已取消条数单独标出。"""
    _staff(db)
    _login(client)
    _today_with_bookings(db)

    resp = client.get("/admin")
    assert resp.status_code == 200
    assert "<b>1</b><span>今日预约</span>" in resp.text
    assert "1 人次" in resp.text and "0 人次" in resp.text
    assert "2 条已取消" in resp.text
    assert "5 人次" not in resp.text  # 以前的算法：把已取消也算进去


def test_home_hides_slots_whose_bookings_are_all_cancelled(client: TestClient, db):
    """全取消的时段整块默认不显示（勾选「显示已取消」后才出现），不再只剩空表头。"""
    _staff(db)
    _login(client)
    _today_with_bookings(db)

    html = client.get("/admin").text
    panel_before = r'<div class="panel([^"]*)">\s*<div class="day-band">\s*<span class="day-name">'
    kept = re.search(panel_before + r"08:00 - 10:00", html)
    empty = re.search(panel_before + r"10:00 - 12:00", html)
    assert kept, "有有效预约的时段应该显示"
    assert "all-cancelled" not in kept.group(1)
    assert empty, "全取消的时段勾选后还要能看到"
    assert "all-cancelled" in empty.group(1)
    # 隐藏靠的是面板上的类，不再依赖部分手机内核不支持的 :has()（注释里提到不算）
    css = re.sub(r"/\*.*?\*/", "", client.get("/static/admin.css").text, flags=re.S)
    assert "body:not(.show-cancelled) .panel.all-cancelled" in css
    assert ":has(" not in css


def test_deleting_a_missing_window_or_exception_shows_an_error_page(client: TestClient, db):
    _staff(db)
    _login(client)
    for path in ("/admin/hours/99999/delete", "/admin/hours/exceptions/99999/delete"):
        resp = client.post(path, follow_redirects=False)
        assert resp.status_code == 404, path
        assert resp.headers["content-type"].startswith("text/html"), path
        assert "可预约时间范围" in resp.text, path


def test_every_form_error_handler_receives_what_the_error_page_needs():
    """带 _form_error_page 的处理器都要收 request / db / staff：出错时重新渲染页面靠这三个。"""
    import inspect

    from app.routers import pages

    decorated = [r.endpoint for r in pages.router.routes if hasattr(r.endpoint, "__wrapped__")]
    assert len(decorated) >= 17
    for endpoint in decorated:
        params = set(inspect.signature(endpoint).parameters)
        assert {"request", "db", "staff"} <= params, endpoint.__name__


# --------------------------------------------------------------------------
# 手机端成员页：可以禁用 / 启用成员
# --------------------------------------------------------------------------
def test_member_rows_carry_status_for_the_mobile_toggle(client: TestClient, db):
    """手机端点行弹出的信息窗要能禁用/启用成员：行上的 data-info 带原始状态，弹窗里有这个按钮。"""
    import json

    _staff(db)
    _login(client)
    active = member_service.create_member(db, **{**CONTACT_MEMBER, "name": "手机端开关"})
    member_service.bind_openid(db, active, "openid-mobile-toggle")  # 绑定微信后才是正常状态
    disabled = member_service.create_member(
        db,
        name="已禁用的人",
        id_type="id_card",
        id_number="330106199001018889",
        phone="13800008889",
    )
    disabled.status = "disabled"
    db.commit()

    html = client.get("/admin/members").text
    assert 'id="member-info-status"' in html
    infos = [json.loads(x) for x in re.findall(r"<tr data-info='([^']*)'", html)]
    by_name = {i.get("姓名"): i for i in infos}
    assert by_name["手机端开关"]["_status"] == "active"
    assert by_name["已禁用的人"]["_status"] == "disabled"
    # 原始状态只给脚本用，信息窗里显示的仍是中文状态
    assert by_name["手机端开关"]["状态"] == "正常"
