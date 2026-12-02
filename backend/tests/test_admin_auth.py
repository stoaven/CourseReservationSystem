"""管理后台的登录与密码。"""

import datetime as dt

from fastapi.testclient import TestClient

from app.security.auth import ADMIN_COOKIE
from app.security.password import hash_password, verify_password
from app.services import members as member_service


def _staff(db, phone="13900000000", password="s3cret-pass", is_coach=True, role_bits=7):
    m = member_service.create_member(
        db,
        name="管理员",
        id_type="id_card",
        id_number=f"33010619900101{phone[-4:]}",
        phone=phone,
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
        is_coach=is_coach,
        role_bits=role_bits,
    )
    member_service.bind_openid(db, m, f"openid-{m.id}")
    m.password_hash = hash_password(password)
    db.commit()
    return m


def test_password_hash_roundtrip():
    h = hash_password("abc123")
    assert h != "abc123"
    assert verify_password("abc123", h) is True
    assert verify_password("wrong", h) is False
    assert verify_password("abc123", None) is False
    assert verify_password("abc123", "garbage") is False


def test_login_page_is_public(client: TestClient):
    resp = client.get("/admin/login")
    assert resp.status_code == 200
    assert "登录" in resp.text


def test_admin_page_requires_login(client: TestClient):
    resp = client.get("/admin")
    assert resp.status_code == 401


def test_login_with_password_sets_cookie_and_grants_access(client: TestClient, db):
    _staff(db)
    resp = client.post(
        "/admin/login",
        data={"phone": "13900000000", "password": "s3cret-pass"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin"
    assert ADMIN_COOKIE in resp.cookies

    # 带上 Cookie 后可以访问管理页
    resp2 = client.get("/admin")
    assert resp2.status_code == 200
    assert "今日概览" in resp2.text


def test_login_rejects_wrong_password(client: TestClient, db):
    _staff(db)
    resp = client.post(
        "/admin/login", data={"phone": "13900000000", "password": "nope"}
    )
    assert resp.status_code == 401
    assert "不正确" in resp.text


def test_login_rejects_non_staff_member(client: TestClient, db):
    # 只有会员位（1），没有管理位（4）：不能登录后台
    _staff(db, phone="13800000001", is_coach=False, role_bits=1)
    resp = client.post(
        "/admin/login", data={"phone": "13800000001", "password": "s3cret-pass"}
    )
    assert resp.status_code == 401


def test_logout_clears_cookie(client: TestClient, db):
    _staff(db)
    client.post(
        "/admin/login", data={"phone": "13900000000", "password": "s3cret-pass"}
    )
    resp = client.get("/admin/logout", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/login"
    client.cookies.clear()


def test_admin_can_set_member_password(client: TestClient, db):
    _staff(db)
    member = member_service.create_member(
        db,
        name="会员",
        id_type="id_card",
        id_number="330106199001019999",
        phone="13800000002",
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
    )
    db.commit()

    client.post(
        "/admin/login", data={"phone": "13900000000", "password": "s3cret-pass"}
    )
    resp = client.post(
        f"/admin/members/{member.id}/password",
        data={"password": "another-pass"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    db.refresh(member)
    assert verify_password("another-pass", member.password_hash) is True
