"""小程序与后端的接口契约校验。

解析 miniprogram/utils/api.js 里声明的接口路径，逐个与后端 OpenAPI 比对，
防止两侧路径拼写漂移。
"""

import re
from pathlib import Path

MINIPROGRAM_DIR = Path(__file__).resolve().parents[2] / "miniprogram"
API_JS = MINIPROGRAM_DIR / "utils" / "api.js"
APP_JSON = MINIPROGRAM_DIR / "app.json"


def _backend_paths() -> set[str]:
    from app.main import app

    return set(app.openapi()["paths"].keys())


def _declared_paths() -> dict[str, str]:
    """从 api.js 里抽出每个接口的路径模板与调用名。"""
    text = API_JS.read_text(encoding="utf-8")
    declared: dict[str, str] = {}
    for match in re.finditer(
        r"(\w+):\s*\(([^)]*)\)\s*=>\s*(?:get|post)\(\s*([`'\"])(.+?)\3", text
    ):
        name, _args, _q, path = match.groups()
        # 把 ${var} 换成参数占位
        template = re.sub(r"\$\{[^}]+\}", "{param}", path)
        declared[name] = template
    return declared


def test_api_js_exists():
    assert API_JS.is_file()
    assert APP_JSON.is_file()


def test_every_declared_endpoint_exists_in_backend():
    backend = _backend_paths()
    missing = []
    for name, template in _declared_paths().items():
        pattern = re.escape(template).replace(re.escape("{param}"), r"\{[^}]+\}")
        if not any(re.fullmatch(pattern, p) for p in backend):
            missing.append(f"{name} -> {template}")
    assert not missing, f"小程序声明了后端不存在的接口: {missing}"


def test_no_stray_absolute_urls_in_api_js():
    """接口路径必须是相对路径，由 request.js 拼接 baseUrl。"""
    text = API_JS.read_text(encoding="utf-8")
    assert "http://" not in text
    assert "https://" not in text


def test_app_json_pages_all_exist():
    import json

    app = json.loads(APP_JSON.read_text(encoding="utf-8"))
    missing = []
    for page in app["pages"]:
        for ext in (".js", ".json", ".wxml", ".wxss"):
            path = MINIPROGRAM_DIR / f"{page}{ext}"
            if not path.is_file():
                missing.append(str(path))
    assert not missing, f"缺少页面文件: {missing}"


def test_tabbar_pages_are_declared():
    import json

    app = json.loads(APP_JSON.read_text(encoding="utf-8"))
    pages = set(app["pages"])
    for item in app["tabBar"]["list"]:
        assert item["pagePath"] in pages


def test_request_layer_does_not_leak_boat_number_field():
    """会员端不展示具体艇号：约课与我的约课接口都不返回 boat_id。"""
    from app.main import app

    schema = app.openapi()
    for path in ("/api/booking/mine", "/api/booking/slots", "/api/booking/boat-types"):
        text = str(schema["paths"][path])
        assert "boat_id" not in text
