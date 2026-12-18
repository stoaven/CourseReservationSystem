"""管理端 OpenAPI：接口清单与 design D4 一致，每个响应的 data 都是带类型的模型。

前端用 openapi-typescript 从这份 schema 生成类型，所以不能有匿名的 dict 响应。
"""

from app.main import app

# design D4：与旧 JSON 接口重合的路径不变，新增的按资源命名
EXPECTED_OPERATIONS = {
    ("post", "/api/admin/login"),
    ("get", "/api/admin/me"),
    ("post", "/api/admin/logout"),
    ("get", "/api/admin/dashboard"),
    ("get", "/api/admin/boat-types"),
    ("put", "/api/admin/boat-types/{boat_type_id}"),
    ("get", "/api/admin/boats"),
    ("post", "/api/admin/boats"),
    ("put", "/api/admin/boats/{boat_id}"),
    ("delete", "/api/admin/boats/{boat_id}"),
    ("get", "/api/admin/boats/unavailable"),
    ("post", "/api/admin/boats/{boat_id}/unavailable"),
    ("delete", "/api/admin/boats/{boat_id}/unavailable"),
    ("get", "/api/admin/members"),
    ("post", "/api/admin/members"),
    ("get", "/api/admin/members/{member_id}"),
    ("put", "/api/admin/members/{member_id}"),
    ("post", "/api/admin/members/{member_id}/status"),
    ("get", "/api/admin/members/{member_id}/audit"),
    ("get", "/api/admin/hours"),
    ("post", "/api/admin/club-hours"),
    ("delete", "/api/admin/club-hours/{window_id}"),
    ("post", "/api/admin/club-hours/exceptions"),
    ("delete", "/api/admin/club-hours/exceptions/{exception_id}"),
    ("post", "/api/admin/slots/generate"),
    ("delete", "/api/admin/slots/{slot_id}"),
    ("get", "/api/admin/coaches"),
    ("put", "/api/admin/coaches/{coach_id}/slots"),
    ("post", "/api/admin/coaches/{coach_id}/presence"),
    ("post", "/api/admin/coaches/bulk-presence"),
    ("get", "/api/admin/announcements"),
    ("post", "/api/admin/announcements"),
    ("put", "/api/admin/announcements/{ann_id}"),
    ("delete", "/api/admin/announcements/{ann_id}"),
    ("get", "/api/admin/attendance"),
    ("post", "/api/admin/attendance/{booking_id}/checkin"),
    ("post", "/api/admin/attendance/{booking_id}/absent"),
    ("post", "/api/admin/attendance/{booking_id}/cancel"),
    ("get", "/api/admin/policy"),
    ("put", "/api/admin/policy/{scope}"),
}


def _resolve(schema: dict, spec: dict) -> tuple[str | None, dict]:
    if "$ref" in schema:
        name = schema["$ref"].rsplit("/", 1)[-1]
        return name, spec["components"]["schemas"][name]
    return None, schema


def _data_is_typed(data: dict, spec: dict) -> bool:
    """data 不能是匿名对象：要么引用具名模型，要么是带元素类型的数组 / 带字段的对象 / null。"""
    if "$ref" in data:
        return True
    if data.get("type") == "array":
        return "$ref" in data.get("items", {}) or bool(data.get("items", {}).get("properties"))
    if data.get("type") == "object":
        return bool(data.get("properties"))
    return data.get("type") in ("null", "string", "integer", "boolean")


def test_admin_operations_match_design_list():
    spec = app.openapi()
    operations = {
        (method, path)
        for path, ops in spec["paths"].items()
        if path.startswith("/api/admin")
        for method in ops
    }
    assert operations == EXPECTED_OPERATIONS


def test_every_admin_response_is_a_typed_envelope():
    spec = app.openapi()
    for method, path in sorted(EXPECTED_OPERATIONS):
        op = spec["paths"][path][method]
        schema = op["responses"]["200"]["content"]["application/json"]["schema"]
        name, envelope = _resolve(schema, spec)
        assert name, f"{method.upper()} {path} 的响应没有 response_model"
        assert set(envelope.get("properties", {})) == {"code", "message", "data"}, (path, name)
        assert _data_is_typed(envelope["properties"]["data"], spec), (path, name)


def test_no_anonymous_dict_in_components():
    spec = app.openapi()
    for name, schema in spec["components"]["schemas"].items():
        if schema.get("type") == "object":
            assert schema.get("properties"), name
