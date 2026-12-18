"""管理端 JSON 接口的通用约定：Cookie 鉴权、不缓存、参数格式错误返回 400 而不是 500。"""

import pytest
from fastapi.testclient import TestClient


def test_existing_endpoints_accept_cookie_and_are_not_cached(admin_client: TestClient):
    for path in ("/api/admin/boat-types", "/api/admin/policy", "/api/admin/members"):
        resp = admin_client.get(path)
        assert resp.status_code == 200, path
        assert resp.headers["cache-control"] == "no-store", path
        assert resp.json()["code"] == 0


def test_write_endpoint_accepts_cookie(admin_client: TestClient):
    resp = admin_client.post("/api/admin/slots/generate?days=1")
    assert resp.status_code == 200
    assert resp.headers["cache-control"] == "no-store"


def test_error_responses_are_not_cached(admin_client: TestClient):
    resp = admin_client.get("/api/admin/members/999999")
    assert resp.status_code == 404
    assert resp.headers["cache-control"] == "no-store"


@pytest.mark.parametrize("path", ["/admin", "/admin/login", "/admin/members", "/static/admin.css"])
def test_backend_no_longer_serves_admin_pages(admin_client: TestClient, path):
    """后台页面与静态资源全部由 frontend-admin 的构建产物承接，后端不再渲染。"""
    resp = admin_client.get(path, follow_redirects=False)
    assert resp.status_code == 404, path
    assert resp.headers["content-type"].startswith("application/json")


@pytest.mark.parametrize("path", ["/api/admin/attendance", "/api/admin/coaches"])
def test_malformed_date_is_400(admin_client: TestClient, path):
    resp = admin_client.get(path, params={"start": "2026-13-40"})
    assert resp.status_code == 400
    assert resp.json()["message"] == "日期格式不对，应为 YYYY-MM-DD"


@pytest.mark.parametrize("days", ["0", "61", "abc"])
def test_generate_slots_with_bad_days_is_400(admin_client: TestClient, days):
    resp = admin_client.post("/api/admin/slots/generate", params={"days": days})
    assert resp.status_code == 400
    assert "1 到 60" in resp.json()["message"]
