"""统一错误响应格式。

所有接口返回体固定为 {"code": int, "message": str, "data": ...}，
错误时 code 非 0，HTTP 状态码仍按语义给出。
"""

from typing import Any

from fastapi import HTTPException
from fastapi.responses import JSONResponse


class AppError(Exception):
    """业务错误：带业务错误码与 HTTP 状态码。"""

    def __init__(self, message: str, code: int = 40000, http_status: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code
        self.http_status = http_status


class NotFound(AppError):
    def __init__(self, message: str = "资源不存在"):
        super().__init__(message, code=40400, http_status=404)


class Conflict(AppError):
    def __init__(self, message: str):
        super().__init__(message, code=40900, http_status=409)


class Unauthorized(AppError):
    def __init__(self, message: str = "未登录或身份已失效"):
        super().__init__(message, code=40100, http_status=401)


class Forbidden(AppError):
    def __init__(self, message: str = "没有权限执行该操作"):
        super().__init__(message, code=40300, http_status=403)


def ok(data: Any = None, message: str = "ok") -> dict[str, Any]:
    return {"code": 0, "message": message, "data": data}


def error_body(code: int, message: str) -> dict[str, Any]:
    return {"code": code, "message": message, "data": None}


def error_response(code: int, message: str, http_status: int) -> JSONResponse:
    return JSONResponse(status_code=http_status, content=error_body(code, message))


async def app_error_handler(_request, exc: AppError) -> JSONResponse:
    return error_response(exc.code, exc.message, exc.http_status)


async def http_error_handler(_request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, str) else "请求失败"
    return error_response(40000 + exc.status_code, detail, exc.status_code)
