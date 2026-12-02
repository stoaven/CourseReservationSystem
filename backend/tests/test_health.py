"""Task 1.4：统一配置、错误响应格式与请求 ID 透传。"""

from fastapi.testclient import TestClient


def test_health_returns_ok_envelope(client: TestClient):
    resp = client.get("/health")
    assert resp.status_code == 200
    body = resp.json()
    assert body["code"] == 0
    assert body["message"] == "ok"
    assert body["data"]["status"] == "healthy"


def test_request_id_is_returned_and_echoed(client: TestClient):
    resp = client.get("/health")
    assert resp.headers.get("X-Request-ID")

    resp2 = client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert resp2.headers["X-Request-ID"] == "abc-123"


def test_business_error_uses_standard_envelope(client: TestClient):
    resp = client.get("/api/probe/boom")
    assert resp.status_code == 400
    body = resp.json()
    assert body["code"] == 40000
    assert body["message"] == "出错了"
    assert body["data"] is None


def test_not_found_uses_standard_envelope(client: TestClient):
    resp = client.get("/api/probe/missing")
    assert resp.status_code == 404
    body = resp.json()
    assert body["code"] == 40400
    assert body["data"] is None
