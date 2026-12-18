"""管理端成员接口：脱敏列表、带审计的详情、新增 / 编辑 / 启用禁用。"""

import datetime as dt

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.errors import Conflict
from app.models import AuditLog, Member
from app.security.crypto import decrypt
from app.security.password import verify_password
from app.services import members as member_service

STAFF_PASSWORD = "coach-pass-1"
NEW_COACH = {"name": "新教练", "phone": "13611112223", "id_number": "330106199001019998"}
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


def _member(db, **kw) -> Member:
    args = dict(
        name="普通会员",
        id_type="id_card",
        id_number="330106199001010002",
        phone="13800000009",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    args.update(kw)
    m = member_service.create_member(db, **args)
    db.commit()
    return m


def _legacy_coach_on_default_password(db) -> Member:
    """规则上线前留下的教练账号：带教练位，但仍是默认密码。"""
    m = _member(db, name="老教练", id_number="330106199001016666", phone="13800006666")
    m.role_bits = 3  # 会员|教练
    db.commit()
    return m


def _item(admin_client: TestClient, member_id: int) -> dict:
    items = admin_client.get("/api/admin/members").json()["data"]["items"]
    return next(i for i in items if i["id"] == member_id)


# ---------- 列表 ----------


def test_list_is_masked_and_searchable(admin_client: TestClient, db):
    member = _member(db, **CONTACT_MEMBER)
    other = _member(db, name="路人乙", id_number="330106199001010003", phone="13800000010")

    data = admin_client.get("/api/admin/members").json()["data"]
    assert [i["id"] for i in data["items"]] == sorted(i["id"] for i in data["items"])  # 按 ID 排序
    assert {member.id, other.id} <= {i["id"] for i in data["items"]}

    item = next(i for i in data["items"] if i["id"] == member.id)
    assert item["phone_masked"] == "138****8888"
    assert item["id_number_masked"] == "3301**********8888"
    assert item["ec_phone_masked"] == "137****7777"
    assert item["has_emergency_contact"] is True
    assert item["default_password"] is False
    assert item["role_tags"] == ["会员"]
    assert item["status"] == "pending_bind" and item["status_text"] == "待绑定"
    plaintexts = (
        CONTACT_MEMBER["phone"],
        CONTACT_MEMBER["id_number"],
        CONTACT_MEMBER["ec_phone"],
    )
    for plaintext in plaintexts:
        assert plaintext not in admin_client.get("/api/admin/members").text
    assert not {"phone", "id_number", "ec_phone"} & item.keys()

    # 搜索：姓名或手机号包含关键字
    found = admin_client.get("/api/admin/members", params={"q": "联系人"}).json()["data"]["items"]
    assert [i["id"] for i in found] == [member.id]
    found = admin_client.get("/api/admin/members", params={"q": "0000001"}).json()["data"]["items"]
    assert [i["id"] for i in found] == [other.id]


def test_list_flags_staff_on_default_password(admin_client: TestClient, db):
    legacy = _legacy_coach_on_default_password(db)
    plain = _member(db, name="普通会员", id_number="330106199001010004", phone="13800000011")

    assert _item(admin_client, legacy.id)["default_password"] is True
    assert _item(admin_client, legacy.id)["role_tags"] == ["会员", "教练"]
    assert _item(admin_client, plain.id)["default_password"] is False


def test_list_member_without_contact(admin_client: TestClient, db):
    m = _member(db)
    item = _item(admin_client, m.id)
    assert item["has_emergency_contact"] is False
    assert item["ec_phone_masked"] == ""
    assert item["ec_name"] is None


# ---------- 详情（明文 + 审计） ----------


def test_detail_returns_plaintext_and_logs_audit(admin_client: TestClient, db, admin_staff):
    member = _member(db, **CONTACT_MEMBER)

    resp = admin_client.get(f"/api/admin/members/{member.id}")
    assert resp.status_code == 200
    detail = resp.json()["data"]["member"]
    assert detail["phone"] == CONTACT_MEMBER["phone"]
    assert detail["id_number"] == CONTACT_MEMBER["id_number"]
    assert detail["ec_phone"] == CONTACT_MEMBER["ec_phone"]
    assert detail["phone_masked"] == "138****8888"

    logs = db.scalars(select(AuditLog).where(AuditLog.target_member_id == member.id)).all()
    assert len(logs) == 1
    assert logs[0].operator_id == admin_staff.id
    assert logs[0].action == "member.view_id_number"

    # 再看一次再记一条
    admin_client.get(f"/api/admin/members/{member.id}")
    logs = select(AuditLog).where(AuditLog.target_member_id == member.id)
    assert len(db.scalars(logs).all()) == 2


def test_detail_of_missing_member_is_404(admin_client: TestClient, db):
    resp = admin_client.get("/api/admin/members/99999")
    assert resp.status_code == 404
    assert resp.json()["message"] == "会员不存在"


def test_reveal_endpoint_is_gone(admin_client: TestClient, db):
    resp = admin_client.post("/api/admin/members/reveal", json={"member_ids": [1]})
    assert resp.status_code in (404, 405)


# ---------- 新增 ----------


def test_create_with_only_required_fields_uses_defaults(admin_client: TestClient, db):
    today = dt.date.today()
    resp = admin_client.post(
        "/api/admin/members",
        json={"name": "新会员", "phone": "13611112222", "id_number": "330106199001019999"},
    )
    assert resp.status_code == 200, resp.text
    m = db.scalars(select(Member).where(Member.phone == "13611112222")).one()
    assert resp.json()["data"] == {"id": m.id}
    assert m.status == "pending_bind"
    assert m.nickname == "新会员"
    assert m.id_type == "id_card"
    assert m.role_bits == 1
    assert (m.membership_start, m.membership_end) == (today, today + dt.timedelta(days=365))
    assert member_service.uses_default_password(m) is True


def test_create_with_full_form(admin_client: TestClient, db):
    resp = admin_client.post(
        "/api/admin/members",
        json={
            "name": "新教练",
            "phone": "13611112223",
            "id_type": "passport",
            "id_number": "E12345678",
            "nickname": "小新",
            "gender": "female",
            "avatar_url": "https://example.com/a.png",
            "role_bits": 3,
            "password": STAFF_PASSWORD,
            "ec_name": "张父",
            "ec_relation": "父亲",
            "ec_phone": "13722223333",
            "membership_start": "2026-01-01",
            "membership_end": "2027-12-31",
        },
    )
    assert resp.status_code == 200, resp.text
    m = db.scalars(select(Member).where(Member.phone == "13611112223")).one()
    assert m.nickname == "小新" and m.gender == "female"
    assert m.avatar_url == "https://example.com/a.png"
    assert m.role_bits == 3
    assert verify_password(STAFF_PASSWORD, m.password_hash) is True
    assert decrypt(m.ec_phone_enc) == "13722223333"
    assert (m.membership_start, m.membership_end) == (dt.date(2026, 1, 1), dt.date(2027, 12, 31))


def test_create_staff_role_without_password_is_400(admin_client: TestClient, db):
    resp = admin_client.post(
        "/api/admin/members",
        json={**NEW_COACH, "role_bits": 3},
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "带教练或管理权限的账号必须设置登录密码"
    assert db.scalars(select(Member).where(Member.phone == "13611112223")).first() is None


@pytest.mark.parametrize(
    "password, message",
    [("00000000", "默认密码"), ("1234567", "8 到 64"), ("x" * 65, "8 到 64")],
)
def test_create_rejects_bad_password(admin_client: TestClient, db, password, message):
    resp = admin_client.post(
        "/api/admin/members",
        json={**NEW_COACH, "role_bits": 3, "password": password},
    )
    assert resp.status_code == 400
    assert message in resp.json()["message"]


def test_create_duplicate_phone_or_id_is_409(admin_client: TestClient, db):
    _member(db, **CONTACT_MEMBER)
    resp = admin_client.post(
        "/api/admin/members",
        json={
            "name": "撞手机号",
            "phone": CONTACT_MEMBER["phone"],
            "id_number": "330106199001019997",
        },
    )
    assert resp.status_code == 409
    assert resp.json()["message"] == "手机号已存在"
    resp = admin_client.post(
        "/api/admin/members",
        json={"name": "撞证件号", "phone": "13611112224", "id_number": CONTACT_MEMBER["id_number"]},
    )
    assert resp.status_code == 409
    assert resp.json()["message"] == "证件号已存在"


# ---------- 编辑 ----------


def test_edit_saves_fields_roles_password_and_membership(admin_client: TestClient, db):
    member = _member(db, name="被编辑人", id_number="330106199001017777", phone="13800000777")

    resp = admin_client.put(
        f"/api/admin/members/{member.id}",
        json={
            "nickname": "小被编",
            "gender": "female",
            "role_bits": 3,
            "password": STAFF_PASSWORD,
            "ec_name": "联系人",
            "ec_relation": "父亲",
            "ec_phone": "13711112222",
            "membership_start": "2026-06-01",
            "membership_end": "2028-06-01",
        },
    )
    assert resp.status_code == 200, resp.text
    db.refresh(member)
    assert member.nickname == "小被编"
    assert member.gender == "female"
    assert member.role_bits == 3
    assert verify_password(STAFF_PASSWORD, member.password_hash) is True
    assert decrypt(member.ec_phone_enc) == "13711112222"
    assert member.membership_start == dt.date(2026, 6, 1)
    assert member.membership_end == dt.date(2028, 6, 1)
    # 响应是脱敏视图，列表标记同步消失
    assert resp.json()["data"]["member"]["default_password"] is False
    assert "phone" not in resp.json()["data"]["member"]


def test_edit_blank_sensitive_fields_leave_them_unchanged(admin_client: TestClient, db):
    member = _member(db, **CONTACT_MEMBER)

    resp = admin_client.put(
        f"/api/admin/members/{member.id}",
        json={
            "phone": "",
            "id_number": "",
            "nickname": "只改昵称",
            "ec_name": "家长",
            "ec_relation": "父母",
            "ec_phone": "",
        },
    )
    assert resp.status_code == 200, resp.text
    db.refresh(member)
    assert member.nickname == "只改昵称"
    assert member.phone == CONTACT_MEMBER["phone"]
    assert decrypt(member.id_number_enc) == CONTACT_MEMBER["id_number"]
    assert decrypt(member.ec_phone_enc) == CONTACT_MEMBER["ec_phone"]


def test_edit_can_change_name_phone_and_id_number(admin_client: TestClient, db):
    member = _member(db, name="原名", id_number="330106199001015555", phone="13800005555")
    other = _member(db, name="占用者", id_number="330106199001054444", phone="13700004444")

    resp = admin_client.put(
        f"/api/admin/members/{member.id}",
        json={
            "name": "改后名",
            "phone": "13900005555",
            "id_type": "passport",
            "id_number": "E12345678",
        },
    )
    assert resp.status_code == 200, resp.text
    db.refresh(member)
    assert (member.name, member.phone, member.id_type) == ("改后名", "13900005555", "passport")
    assert member_service._id_tail_matches(member, "5678")

    # 撞其他成员 → 409 且不改
    resp = admin_client.put(f"/api/admin/members/{member.id}", json={"phone": other.phone})
    assert resp.status_code == 409
    assert "已被其他成员使用" in resp.json()["message"]
    resp = admin_client.put(
        f"/api/admin/members/{member.id}",
        json={"id_type": "id_card", "id_number": "330106199001054444"},
    )
    assert resp.status_code == 409
    assert resp.json()["message"] == "证件号已被其他成员使用"
    db.refresh(member)
    assert member.phone == "13900005555" and member.id_type == "passport"


def test_edit_can_clear_emergency_contact(admin_client: TestClient, db):
    member = _member(db, **CONTACT_MEMBER)

    resp = admin_client.put(f"/api/admin/members/{member.id}", json={"clear_ec": True})
    assert resp.status_code == 200, resp.text
    db.refresh(member)
    assert member.ec_name is None and member.ec_relation is None and member.ec_phone_enc is None


def test_edit_membership_rules(admin_client: TestClient, db):
    member = _member(db, **CONTACT_MEMBER)

    resp = admin_client.put(
        f"/api/admin/members/{member.id}",
        json={"membership_start": "2027-01-01", "membership_end": "2026-01-01"},
    )
    assert resp.status_code == 400
    assert resp.json()["message"] == "有效期结束日不能早于开始日"

    # 只填一端不更新
    resp = admin_client.put(
        f"/api/admin/members/{member.id}", json={"membership_start": "2026-03-01"}
    )
    assert resp.status_code == 200
    db.refresh(member)
    assert member.membership_start == dt.date(2026, 1, 1)
    assert member.membership_end == dt.date(2027, 12, 31)


def test_edit_staff_on_default_password_must_set_one(admin_client: TestClient, db):
    legacy = _legacy_coach_on_default_password(db)

    resp = admin_client.put(f"/api/admin/members/{legacy.id}", json={"nickname": "改昵称"})
    assert resp.status_code == 400
    assert resp.json()["message"] == "带教练或管理权限的账号必须设置登录密码"
    db.refresh(legacy)
    assert legacy.nickname == "老教练"

    # 把教练位去掉就不用设密码
    resp = admin_client.put(
        f"/api/admin/members/{legacy.id}", json={"nickname": "改昵称", "role_bits": 1}
    )
    assert resp.status_code == 200
    # 或者这次顺手设密码
    resp = admin_client.put(
        f"/api/admin/members/{legacy.id}",
        json={"nickname": "改昵称", "role_bits": 3, "password": STAFF_PASSWORD},
    )
    assert resp.status_code == 200, resp.text
    db.refresh(legacy)
    assert legacy.nickname == "改昵称" and legacy.role_bits == 3
    assert _item(admin_client, legacy.id)["default_password"] is False


def test_edit_promoting_member_to_coach_needs_password(admin_client: TestClient, db):
    member = _member(db)
    resp = admin_client.put(f"/api/admin/members/{member.id}", json={"role_bits": 3})
    assert resp.status_code == 400
    assert resp.json()["message"] == "带教练或管理权限的账号必须设置登录密码"
    db.refresh(member)
    assert member.role_bits == 1


def test_edit_default_password_is_rejected(admin_client: TestClient, db):
    member = _member(db)
    resp = admin_client.put(f"/api/admin/members/{member.id}", json={"password": "00000000"})
    assert resp.status_code == 400
    assert "默认密码" in resp.json()["message"]


def test_edit_missing_member_is_404(admin_client: TestClient, db):
    resp = admin_client.put("/api/admin/members/99999", json={"nickname": "x"})
    assert resp.status_code == 404
    assert resp.json()["message"] == "会员不存在"


# ---------- 启用 / 禁用 ----------


def test_disable_then_enable_member(admin_client: TestClient, db):
    member = _member(db, name="被禁用人")
    member_service.bind_openid(db, member, f"openid-{member.id}")
    member.safety_confirmed_at = dt.datetime.now()
    db.commit()

    resp = admin_client.post(f"/api/admin/members/{member.id}/status", json={"status": "disabled"})
    assert resp.status_code == 200, resp.text
    db.refresh(member)
    assert member.status == "disabled"
    assert resp.json()["data"]["member"]["status_text"] == "已禁用"
    with pytest.raises(Conflict, match="禁用"):
        member_service.assert_booking_allowed(member, dt.date(2026, 6, 1))

    resp = admin_client.post(f"/api/admin/members/{member.id}/status", json={"status": "active"})
    assert resp.status_code == 200
    db.refresh(member)
    assert member.status == "active"


def test_status_with_unknown_value_is_400(admin_client: TestClient, db):
    member = _member(db)
    resp = admin_client.post(f"/api/admin/members/{member.id}/status", json={"status": "bogus"})
    assert resp.status_code == 400
    assert resp.json()["message"] == "未知的状态"


def test_cancelled_member_status_is_untouched(admin_client: TestClient, db):
    member = _member(db)
    member.status = "cancelled"
    db.commit()
    resp = admin_client.post(f"/api/admin/members/{member.id}/status", json={"status": "active"})
    assert resp.status_code == 200
    db.refresh(member)
    assert member.status == "cancelled"
