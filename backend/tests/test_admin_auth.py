"""管理后台的登录与密码。"""

import datetime as dt
import urllib.parse

import pytest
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
        password=password,
    )
    member_service.bind_openid(db, m, f"openid-{m.id}")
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
    """未登录打开后台页面：跳登录页（不是一页 JSON）。首页本就是登录后的默认去向，不用带 next。"""
    resp = client.get("/admin", follow_redirects=False)
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/login"


def test_expired_login_redirects_to_login_and_keeps_query(client: TestClient):
    client.cookies.set(ADMIN_COOKIE, "not-a-valid-token")
    resp = client.get("/admin/members?q=%E5%BC%A0", follow_redirects=False)
    assert resp.status_code == 303
    # 原地址（含查询串）整体编码后放进 next
    assert resp.headers["location"] == (
        "/admin/login?next=" + urllib.parse.quote("/admin/members?q=%E5%BC%A0", safe="")
    )


def test_form_submitted_after_login_expires_redirects_to_login(client: TestClient, db):
    from sqlalchemy import func, select

    from app.models import Announcement

    client.cookies.set(ADMIN_COOKIE, "not-a-valid-token")
    resp = client.post(
        "/admin/announcements",
        data={"title": "过期后提交", "body": "不应发布"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/login"
    assert db.scalar(select(func.count(Announcement.id))) == 0


def test_login_comes_back_to_the_page_you_were_trying_to_open(client: TestClient, db):
    _staff(db)
    page = client.get("/admin/login?next=/admin/boats")
    assert page.status_code == 200
    assert 'name="next" value="/admin/boats"' in page.text

    resp = client.post(
        "/admin/login",
        data={"phone": "13900000000", "password": "s3cret-pass", "next": "/admin/boats"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin/boats"


@pytest.mark.parametrize(
    "bad_target",
    [
        "https://evil.example/admin",  # 外站
        "//evil.example/admin",  # 协议相对地址，浏览器会当成外站
        "/api/admin/members",  # 不是后台页面
        "/admin/login",  # 回到登录页会打转
        "/admin/logout",
    ],
)
def test_login_ignores_return_targets_outside_admin_pages(client: TestClient, db, bad_target):
    _staff(db)
    resp = client.post(
        "/admin/login",
        data={"phone": "13900000000", "password": "s3cret-pass", "next": bad_target},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    assert resp.headers["location"] == "/admin"


def test_disabled_admin_sees_an_explainer_page_instead_of_json(client: TestClient, db):
    m = _staff(db)
    client.post(
        "/admin/login", data={"phone": "13900000000", "password": "s3cret-pass"}
    )
    m.status = "disabled"
    db.commit()

    resp = client.get("/admin/members")
    assert resp.status_code == 403
    assert resp.headers["content-type"].startswith("text/html")
    assert "没有管理后台权限" in resp.text


def test_disabled_admin_cannot_log_in(client: TestClient, db):
    m = _staff(db)
    m.status = "disabled"
    db.commit()

    resp = client.post(
        "/admin/login",
        data={"phone": "13900000000", "password": "s3cret-pass"},
        follow_redirects=False,
    )
    assert resp.status_code == 401
    assert "已被禁用" in resp.text
    assert ADMIN_COOKIE not in resp.cookies


def test_api_still_answers_json_when_not_logged_in(client: TestClient, db):
    """跳转只给浏览器打开的页面用；接口没登录时仍然是 JSON。"""
    m = _staff(db)
    resp = client.get(f"/api/admin/members/{m.id}", follow_redirects=False)
    assert resp.status_code == 401
    assert resp.json()["code"] == 40100
    assert resp.headers["content-type"].startswith("application/json")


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
