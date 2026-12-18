"""管理端 JSON 接口的登录态：登录 / 当前操作人 / 登出 / 密码版本吊销 / 限流 / Origin 校验。"""

import datetime as dt
import hashlib
import hmac
import json
import time

import pytest
from fastapi.testclient import TestClient

from app.security import auth as auth_mod
from app.security.auth import ADMIN_COOKIE
from app.security.password import hash_password
from app.services import members as member_service

LOGIN = {"phone": "13900000000", "password": "s3cret-pass"}


def _staff(db, phone="13900000000", password="s3cret-pass", role_bits=5, status=None):
    m = member_service.create_member(
        db,
        name="管理员",
        id_type="id_card",
        id_number=f"33010619900101{phone[-4:]}",
        phone=phone,
        membership_start=dt.date(2026, 1, 1),
        membership_end=dt.date(2027, 12, 31),
        is_coach=False,
        role_bits=role_bits,
        password=password,
    )
    m.status = status or "active"
    db.commit()
    return m


def _login(client, headers=None, **overrides):
    return client.post("/api/admin/login", json={**LOGIN, **overrides}, headers=headers)


# ---------- 登录 ----------


def test_login_returns_member_and_sets_cookie(client: TestClient, db):
    m = _staff(db)
    resp = _login(client)
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["data"]["member"] == {"id": m.id, "name": "管理员"}
    assert ADMIN_COOKIE not in json.dumps(body)

    cookie = resp.headers["set-cookie"]
    assert "HttpOnly" in cookie and "SameSite=lax" in cookie and "Max-Age=2592000" in cookie


def test_login_cookie_has_secure_when_configured(client: TestClient, db, monkeypatch):
    _staff(db)
    settings = auth_mod.get_settings()
    monkeypatch.setattr(
        auth_mod,
        "get_settings",
        lambda: settings.model_copy(update={"admin_cookie_secure": True}),
    )
    resp = _login(client)
    assert resp.status_code == 200
    assert "Secure" in resp.headers["set-cookie"]


@pytest.mark.parametrize(
    "overrides, setup",
    [
        ({"password": "nope"}, {}),  # 密码错
        ({"phone": "13900000009"}, {}),  # 手机号不存在
        ({"phone": "13800000001"}, {"phone": "13800000001", "role_bits": 1}),  # 没有管理位
    ],
)
def test_login_failure_is_401_with_same_message(client: TestClient, db, overrides, setup):
    _staff(db, **setup)
    resp = _login(client, **overrides)
    assert resp.status_code == 401
    assert resp.json()["message"] == "手机号或密码不正确，或该账号没有管理权限"
    assert ADMIN_COOKIE not in resp.cookies


def test_login_rejects_disabled_account(client: TestClient, db):
    _staff(db, status="disabled")
    resp = _login(client)
    assert resp.status_code == 401
    assert resp.json()["message"] == "该账号已被禁用，无法登录管理后台"
    assert ADMIN_COOKIE not in resp.cookies


def test_login_promotes_pending_bind_account(client: TestClient, db):
    m = _staff(db, status="pending_bind")
    resp = _login(client)
    assert resp.status_code == 200
    db.refresh(m)
    assert m.status == "active"


# ---------- 当前操作人 / 身份依赖 ----------


def test_me_returns_current_operator(client: TestClient, db):
    m = _staff(db)
    _login(client)
    resp = client.get("/api/admin/me")
    assert resp.status_code == 200
    assert resp.json()["data"] == {"id": m.id, "name": "管理员", "unread": 0}


def test_admin_api_without_credentials_is_401_json(client: TestClient, db):
    resp = client.get("/api/admin/me")
    assert resp.status_code == 401
    assert resp.json() == {"code": 40100, "message": "请先登录管理后台", "data": None}


def test_admin_api_with_expired_session_is_401(client: TestClient, db):
    client.cookies.set(ADMIN_COOKIE, "not-a-valid-token")
    resp = client.get("/api/admin/me")
    assert resp.status_code == 401
    assert resp.json()["message"] == "登录已过期，请重新登录"


def test_admin_api_without_admin_bit_is_403(client: TestClient, db):
    m = _staff(db)
    _login(client)
    m.role_bits = 1
    db.commit()
    resp = client.get("/api/admin/me")
    assert resp.status_code == 403
    assert resp.json()["message"] == "没有管理端权限"


def test_admin_api_with_disabled_account_is_403(client: TestClient, db):
    m = _staff(db)
    _login(client)
    m.status = "disabled"
    db.commit()
    resp = client.get("/api/admin/me")
    assert resp.status_code == 403
    assert resp.json()["message"] == "没有管理端权限"


def test_admin_api_accepts_bearer_token(client: TestClient, db):
    m = _staff(db)
    token = auth_mod.issue_token(m)
    resp = client.get("/api/admin/me", headers={"Authorization": f"Bearer {token}"})
    assert resp.status_code == 200


# ---------- 登出 ----------


def test_logout_clears_session(client: TestClient, db):
    _staff(db)
    _login(client)
    resp = client.post("/api/admin/logout")
    assert resp.status_code == 200
    assert client.get("/api/admin/me").status_code == 401


def test_logout_via_get_is_rejected_and_keeps_session(client: TestClient, db):
    _staff(db)
    _login(client)
    resp = client.get("/api/admin/logout")
    assert resp.status_code == 405
    assert client.get("/api/admin/me").status_code == 200


# ---------- 密码版本 ----------


def test_changing_password_invalidates_old_session(client: TestClient, db):
    m = _staff(db)
    _login(client)
    m.password_hash = hash_password("another-pass")
    db.commit()
    resp = client.get("/api/admin/me")
    assert resp.status_code == 401
    assert resp.json()["message"] == "登录已过期，请重新登录"


def test_token_without_password_version_is_rejected(client: TestClient, db):
    m = _staff(db)
    body = auth_mod._b64e(
        json.dumps({"mid": m.id, "oid": m.openid, "exp": int(time.time()) + 999}).encode()
    )
    sig = auth_mod._b64e(hmac.new(auth_mod._secret(), body.encode(), hashlib.sha256).digest())
    client.cookies.set(ADMIN_COOKIE, f"{body}.{sig}")
    resp = client.get("/api/admin/me")
    assert resp.status_code == 401
    assert resp.json()["message"] == "登录已过期，请重新登录"


# ---------- 限流 ----------


def test_login_is_rate_limited_after_ten_failures(client: TestClient, db):
    _staff(db)
    for _ in range(10):
        assert _login(client, password="nope").status_code == 401
    resp = _login(client)
    assert resp.status_code == 429
    assert resp.json()["message"] == "登录尝试次数过多，请 5 分钟后再试"
    assert ADMIN_COOKIE not in resp.cookies


def test_successful_login_resets_failure_count(client: TestClient, db):
    _staff(db)
    for _ in range(9):
        _login(client, password="nope")
    assert _login(client).status_code == 200
    client.cookies.clear()
    assert _login(client, password="nope").status_code == 401


# ---------- Origin 校验 ----------


def test_write_with_foreign_origin_is_403(client: TestClient, db):
    _staff(db)
    resp = _login(client, headers={"Origin": "https://evil.example"})
    assert resp.status_code == 403
    assert ADMIN_COOKIE not in resp.cookies


@pytest.mark.parametrize("origin", [None, "http://testserver"])
def test_write_with_same_or_no_origin_is_allowed(client: TestClient, db, origin):
    _staff(db)
    headers = {"Origin": origin} if origin else {}
    assert _login(client, headers=headers).status_code == 200


def test_password_hash_roundtrip():
    from app.security.password import verify_password

    h = hash_password("abc123")
    assert h != "abc123"
    assert verify_password("abc123", h) is True
    assert verify_password("wrong", h) is False
    assert verify_password("abc123", None) is False
    assert verify_password("abc123", "garbage") is False
