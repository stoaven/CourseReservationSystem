"""请求 ID 透传、访问日志、管理端写请求的 Origin 校验。"""

import logging
import time
import uuid
from urllib.parse import urlsplit

from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request

from app.errors import error_response

logger = logging.getLogger("rowing.access")

REQUEST_ID_HEADER = "X-Request-ID"
SAFE_METHODS = ("GET", "HEAD", "OPTIONS")


class AdminOriginMiddleware(BaseHTTPMiddleware):
    """/api/admin/* 的写请求若带了 Origin，必须与 Host 同源（Cookie 鉴权下防跨站写入）。"""

    async def dispatch(self, request: Request, call_next):
        origin = request.headers.get("Origin")
        if (
            request.method not in SAFE_METHODS
            and request.url.path.startswith("/api/admin/")
            and origin
            and urlsplit(origin).netloc != request.headers.get("Host", "")
        ):
            return error_response(40300, "请求来源不被允许", 403)
        return await call_next(request)



class RequestIDMiddleware(BaseHTTPMiddleware):
    """为每个请求分配 ID，并在响应头回传。"""

    async def dispatch(self, request: Request, call_next):
        request_id = request.headers.get(REQUEST_ID_HEADER) or uuid.uuid4().hex
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers[REQUEST_ID_HEADER] = request_id
        return response


class AccessLogMiddleware(BaseHTTPMiddleware):
    """访问日志：只记录路径、状态与耗时，不记录请求体与证件号等敏感字段。"""

    async def dispatch(self, request: Request, call_next):
        started = time.perf_counter()
        response = await call_next(request)
        elapsed_ms = (time.perf_counter() - started) * 1000
        logger.info(
            "%s %s %s %.1fms req=%s",
            request.method,
            request.url.path,
            response.status_code,
            elapsed_ms,
            getattr(request.state, "request_id", "-"),
        )
        return response
