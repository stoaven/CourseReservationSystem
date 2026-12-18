"""Task 3.x：会员档案、绑定匹配、资格校验、可见性裁剪与审计。"""

import datetime as dt

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.errors import AppError, Conflict
from app.models import Member
from app.security.auth import issue_token
from app.services import members as member_service
from app.services.wechat import reset_code2session_override, set_code2session_override

OPENID = "openid-test-001"


@pytest.fixture(autouse=True)
def _fake_wechat():
    set_code2session_override(lambda code: {"openid": OPENID, "session_key": "sk"})
    yield
    reset_code2session_override()


def _create(db, **kw):
    m = member_service.create_member(
        db,
        name=kw.get("name", "张三"),
        id_type=kw.get("id_type", "id_card"),
        id_number=kw.get("id_number", "330106199001011234"),
        phone=kw.get("phone", "13800000001"),
        ec_name=kw.get("ec_name", "张父"),
        ec_relation=kw.get("ec_relation", "父亲"),
        ec_phone=kw.get("ec_phone", "13900000001"),
        membership_start=kw.get("membership_start", dt.date(2026, 1, 1)),
        membership_end=kw.get("membership_end", dt.date(2026, 12, 31)),
        is_coach=kw.get("is_coach", False),
        role_bits=kw.get("role_bits"),
    )
    # 绑定微信后状态转为 active，才能拿到可用令牌
    member_service.bind_openid(db, m, kw.get("openid", f"openid-{m.id}"))
    db.commit()
    return m


def _auth(member):
    return {"Authorization": f"Bearer {issue_token(member)}"}


# ---------------------------------------------------------------- 3.1 档案
def test_create_member_and_read_back(db):
    m = _create(db)
    assert m.id is not None
    assert m.status == "active"
    view = member_service.member_view(m, role="staff")
    assert view["id_number"] == "330106199001011234"
    assert view["id_number_masked"] == "3301**********1234"


def test_set_membership(db):
    m = _create(db)
    member_service.set_membership(db, m.id, dt.date(2026, 3, 1), dt.date(2027, 3, 1))
    db.commit()
    assert m.membership_start == dt.date(2026, 3, 1)
    assert m.membership_end == dt.date(2027, 3, 1)


def test_membership_end_before_start_is_rejected(db):
    m = _create(db)
    with pytest.raises(AppError):
        member_service.set_membership(db, m.id, dt.date(2027, 1, 1), dt.date(2026, 1, 1))


# ---------------------------------------------------------------- 3.2 资格
def test_membership_validity_window(db):
    m = _create(db, membership_start=dt.date(2026, 1, 1), membership_end=dt.date(2026, 12, 31))
    assert member_service.is_membership_valid(m, dt.date(2026, 6, 1)) is True
    assert member_service.is_membership_valid(m, dt.date(2025, 12, 31)) is False
    assert member_service.is_membership_valid(m, dt.date(2027, 1, 1)) is False


def test_expired_member_cannot_book(db):
    m = _create(db, membership_end=dt.date(2026, 6, 30))
    m.safety_confirmed_at = dt.datetime.now()
    with pytest.raises(Conflict, match="过期"):
        member_service.assert_booking_allowed(m, dt.date(2026, 7, 1))


def test_safety_notice_required_before_booking(db):
    m = _create(db)
    with pytest.raises(Conflict, match="安全须知"):
        member_service.assert_booking_allowed(m, dt.date(2026, 6, 1))


# ---------------------------------------------------------------- 3.3 绑定
def test_login_matches_by_phone_and_default_password(client, db):
    """首次绑定：手机号 + 默认登录密码（00000000，create_member 自动设置）。"""
    _create(db, name="张三", phone="13800000001", id_number="330106199001011234")
    resp = client.post(
        "/api/auth/login",
        json={"code": "any", "phone": "13800000001", "password": "00000000"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["token"]
    member = db.scalars(select(Member)).first()
    assert member.openid == OPENID
    assert member.status == "active"


def test_login_rejects_wrong_password(client, db):
    _create(db, name="张三", phone="13800000001", id_number="330106199001011234", openid=None)
    resp = client.post(
        "/api/auth/login",
        json={"code": "any", "phone": "13800000001", "password": "111111"},
    )
    assert resp.status_code == 401
    member = db.scalars(select(Member)).first()
    assert member.openid is None  # 密码错误不绑定


def test_login_rejects_member_without_password(client, db):
    """无密码的历史档案：登录拒绝（管理员可用后台重置密码后登录）。"""
    m = _create(db, id_number="330106199001011234", phone="13800000001", openid=None)
    m.password_hash = None
    db.commit()
    resp = client.post(
        "/api/auth/login", json={"code": "any", "phone": "13800000001", "password": "00000000"}
    )
    assert resp.status_code == 401


def test_login_does_not_self_register(client: TestClient, db):
    resp = client.post(
        "/api/auth/login",
        json={"code": "any", "phone": "13999999999", "password": "00000000"},
    )
    assert resp.status_code == 401
    assert db.scalars(select(Member)).all() == []


def test_cancel_account_scrubs_identity(client: TestClient, db):
    m = _create(db)
    member_service.bind_openid(db, m, OPENID)
    db.commit()
    resp = client.post("/api/members/me/cancel", headers=_auth(m))
    assert resp.status_code == 200
    db.refresh(m)
    assert m.status == "cancelled"
    assert m.openid is None
    assert m.id_number_enc == ""
    assert m.ec_phone_enc is None


# ---------------------------------------------------------------- 3.8 安全须知
def test_safety_notice_confirm(client: TestClient, db):
    m = _create(db)
    resp = client.post("/api/members/me/safety-confirm", headers=_auth(m))
    assert resp.status_code == 200
    db.refresh(m)
    assert m.safety_confirmed_at is not None


def test_booking_blocked_without_emergency_contact(db):
    """规格 membership-1：紧急联系人缺失时不允许预约。"""
    m = member_service.create_member(
        db,
        name="无紧急联系人",
        id_type="id_card",
        id_number="330106199001018888",
        phone="13800009999",
        membership_start=dt.date.today(),
        membership_end=dt.date.today() + dt.timedelta(days=365),
    )
    m.safety_confirmed_at = dt.datetime.now()
    member_service.bind_openid(db, m, f"openid-{m.id}")  # 转为 active
    db.commit()
    with pytest.raises(Conflict, match="紧急联系人"):
        member_service.assert_booking_allowed(m, dt.date.today() + dt.timedelta(days=3))


def test_auto_login_by_openid(client, db):
    """已绑定微信的老用户：只带 code 即可登录，无需再填手机号/证件号。"""
    m = _create(db, name="老会员", phone="13800000010", id_number="330106199001019999")
    member_service.bind_openid(db, m, OPENID)
    db.commit()

    resp = client.post("/api/auth/login", json={"code": "any"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0 and body["data"]["token"]
    assert body["data"]["auto"] is True
    assert body["data"]["member"]["name"] == "老会员"


def test_login_without_binding_requires_credentials(client, db):
    """未绑定微信且未提供手机/证件：提示先绑定（40102）。"""
    resp = client.post("/api/auth/login", json={"code": "any"})
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == 40102
    assert "尚未绑定" in body["message"]


def test_disabled_member_cannot_auto_login(client, db):
    m = _create(db, name="被禁用户", phone="13800000011", id_number="330106199001018888")
    member_service.bind_openid(db, m, OPENID)
    m.status = "disabled"
    db.commit()

    resp = client.post("/api/auth/login", json={"code": "any"})
    assert resp.status_code == 403


def test_pending_bind_member_can_bind_with_password(client, db):
    """待绑定（pending_bind）成员：手机号 + 默认密码即可完成首次绑定。"""
    m = _create(
        db, name="待绑定户", phone="13800000012", id_number="330106199001017777", openid=None
    )
    m.status = "pending_bind"  # 模拟后台新建、尚未绑定微信的初始状态
    db.commit()

    resp = client.post(
        "/api/auth/login",
        json={"code": "any", "phone": "13800000012", "password": "00000000"},
    )
    assert resp.status_code == 200
    db.refresh(m)
    assert m.status == "active"  # 绑定后转正
    assert m.openid == OPENID


def test_reset_safety_confirmations_clears_all(db):
    """每日例行：所有会员的安全须知重置为未确认。"""
    a = _create(db, name="甲", phone="13800000021", id_number="330106199001010021")
    b = _create(db, name="乙", phone="13800000022", id_number="330106199001010022")
    a.safety_confirmed_at = dt.datetime.now()
    # 乙保持未确认
    db.commit()

    count = member_service.reset_safety_confirmations(db)
    db.expire_all()
    assert count >= 1
    assert db.get(Member, a.id).safety_confirmed_at is None
    assert db.get(Member, b.id).safety_confirmed_at is None


def test_form_login_takes_precedence_over_bound_openid(client, db):
    """提交了手机号+密码：凭据优先。

    微信已绑定会员 A 时，用会员 B 的手机号+密码登录应登上 B
    并把微信绑定转移到 B（此前会忽略凭据直接登上 A，导致串号）。
    """
    set_code2session_override(lambda code: {"openid": "ox-winxin-he", "session_key": "sk"})
    a = _create(
        db, name="会员A", phone="13800000021", id_number="330106199001011234", openid="ox-winxin-he"
    )
    b = _create(db, name="会员B", phone="13800000022", id_number="330106199001019999", openid=None)
    b.status = "pending_bind"
    from app.security.password import hash_password

    b.password_hash = hash_password("12345678")
    db.commit()

    resp = client.post(
        "/api/auth/login",
        json={"code": "c", "phone": "13800000022", "password": "12345678"},
    )
    assert resp.status_code == 200
    body = resp.json()["data"]
    assert body["member"]["id"] == b.id
    assert body["auto"] is False
    db.refresh(a)
    db.refresh(b)
    assert a.openid is None  # 绑定已从 A 转移
    assert b.openid == "ox-winxin-he"
    assert b.status == "active"  # pending_bind → active


# --------------------------------------------------------------------------
# 会员自助编辑资料（服务层）
# --------------------------------------------------------------------------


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
        member_service.update_self_profile(db, m, id_number="330106199001023333", id_type="id_card")
    db.rollback()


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
