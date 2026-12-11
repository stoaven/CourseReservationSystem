"""成员登录密码规则：带教练/管理位的账号不得停在默认密码上。

普通会员沿用默认密码 00000000（小程序首次绑定微信时用手机号 + 密码匹配档案）；
教练/管理账号权限更大（点名、档期、PC 后台），新建时必须设置密码，
规则上线前留下的老账号在下一次保存时也必须一并改掉。
"""

import datetime as dt

import pytest
from sqlalchemy import func, select

from app.errors import Conflict
from app.models import Member
from app.security.password import verify_password
from app.services import members as member_service

STAFF_PASSWORD = "coach-pass-1"


def _new(db, **kw) -> Member:
    args = dict(
        name="密码测试",
        id_type="id_card",
        id_number="330106199001011234",
        phone="13800001234",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    args.update(kw)
    return member_service.create_member(db, **args)


def _legacy_staff_on_default(db) -> Member:
    """规则上线前留下的教练账号：带教练位，但仍是默认密码。"""
    m = _new(db)
    db.commit()
    m.role_bits = 3  # 会员|教练
    db.commit()
    return m


# ---------- 新建 ----------


def test_plain_member_keeps_default_password(db):
    m = _new(db)
    db.commit()
    assert member_service.uses_default_password(m) is True


def test_staff_role_requires_password_on_create(db):
    for bits in (2, 4, 7):
        with pytest.raises(Conflict, match="必须设置登录密码"):
            _new(db, role_bits=bits)
        db.rollback()
    assert db.scalar(select(func.count(Member.id))) == 0


def test_is_coach_flag_counts_as_staff_role(db):
    with pytest.raises(Conflict, match="必须设置登录密码"):
        _new(db, is_coach=True)
    db.rollback()


def test_staff_role_created_with_password(db):
    m = _new(db, role_bits=7, password=STAFF_PASSWORD)
    db.commit()
    assert verify_password(STAFF_PASSWORD, m.password_hash) is True
    assert member_service.uses_default_password(m) is False


@pytest.mark.parametrize(
    "password, message",
    [
        (member_service.DEFAULT_MEMBER_PASSWORD, "默认密码"),
        ("1234567", "8 到 64"),
        ("x" * 65, "8 到 64"),
    ],
)
def test_explicit_password_must_not_be_default_or_out_of_range(db, password, message):
    with pytest.raises(Conflict, match=message):
        _new(db, password=password)
    db.rollback()


# ---------- 编辑 ----------


def test_promoting_default_password_member_to_coach_requires_password(db):
    m = _new(db)
    db.commit()

    with pytest.raises(Conflict, match="必须设置登录密码"):
        member_service.admin_update_member(db, m, role_bits=3)
    db.rollback()
    db.refresh(m)
    assert m.role_bits == 1

    member_service.admin_update_member(db, m, role_bits=3, password=STAFF_PASSWORD)
    db.commit()
    db.refresh(m)
    assert m.role_bits == 3
    assert verify_password(STAFF_PASSWORD, m.password_hash) is True


def test_staff_account_still_on_default_password_must_be_fixed_on_save(db):
    m = _legacy_staff_on_default(db)

    with pytest.raises(Conflict, match="必须设置登录密码"):
        member_service.admin_update_member(db, m, nickname="只想改昵称")
    db.rollback()
    db.refresh(m)
    assert m.nickname == "密码测试"

    member_service.admin_update_member(db, m, nickname="只想改昵称", password=STAFF_PASSWORD)
    db.commit()
    db.refresh(m)
    assert m.nickname == "只想改昵称"
    assert member_service.uses_default_password(m) is False


def test_demoting_staff_account_needs_no_password(db):
    m = _legacy_staff_on_default(db)

    member_service.admin_update_member(db, m, role_bits=1)
    db.commit()
    db.refresh(m)
    assert m.role_bits == 1
    assert member_service.uses_default_password(m) is True


def test_blank_password_on_update_keeps_current_password(db):
    m = _new(db, role_bits=3, password=STAFF_PASSWORD)
    db.commit()
    before = m.password_hash

    member_service.admin_update_member(db, m, nickname="改昵称", password="")
    db.commit()
    db.refresh(m)
    assert m.password_hash == before


def test_password_rules_apply_to_api_update(client, db):
    """JSON 接口走同一个服务层：带 password 能设密码，不带到默认密码的教练位能过。"""
    from app.security.auth import issue_token

    staff = _new(
        db,
        name="接口管理员",
        id_number="330106199001019876",
        phone="13800009876",
        role_bits=5,  # 会员|管理
        password=STAFF_PASSWORD,
    )
    member_service.bind_openid(db, staff, "openid-staff-api")  # 激活，否则接口 401
    db.commit()
    headers = {"Authorization": f"Bearer {issue_token(staff)}"}

    m = _legacy_staff_on_default(db)
    resp = client.put(f"/api/admin/members/{m.id}", json={"nickname": "接口改"}, headers=headers)
    assert resp.status_code == 409
    assert "必须设置登录密码" in resp.json()["message"]

    resp = client.put(
        f"/api/admin/members/{m.id}",
        json={"nickname": "接口改", "password": STAFF_PASSWORD},
        headers=headers,
    )
    assert resp.status_code == 200
    db.refresh(m)
    assert m.nickname == "接口改"
    assert verify_password(STAFF_PASSWORD, m.password_hash) is True
