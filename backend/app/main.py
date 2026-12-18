"""FastAPI 应用入口。"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.config import get_settings
from app.errors import AppError, error_response, http_error_handler
from app.middleware import AccessLogMiddleware, AdminOriginMiddleware, RequestIDMiddleware
from app.routers import api_router
from app.routers.pages import admin_auth_error
from app.routers.pages import router as pages_router

settings = get_settings()

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    from app.scheduler import start_scheduler, stop_scheduler

    start_scheduler()
    try:
        yield
    finally:
        stop_scheduler()


app = FastAPI(title=settings.app_name, version="0.1.0", lifespan=lifespan)

app.add_middleware(RequestIDMiddleware)
app.add_middleware(AccessLogMiddleware)
app.add_middleware(AdminOriginMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.exception_handler(AppError)
async def app_error_handler(request: Request, exc: AppError):
    """业务错误统一返回 JSON。

    例外：浏览器直接打开的后台页面（/admin/*）鉴权失败时给一个页面——
    未登录/登录过期跳登录页，没有权限显示说明页，而不是整页 JSON。
    """
    if exc.http_status in (401, 403) and request.url.path.startswith("/admin"):
        return admin_auth_error(request, exc)
    return error_response(exc.code, exc.message, exc.http_status)


app.add_exception_handler(StarletteHTTPException, http_error_handler)


@app.exception_handler(RequestValidationError)
async def validation_error_handler(_request, exc: RequestValidationError):
    return error_response(42200, "请求参数不合法", 422)


app.include_router(api_router, prefix="/api")
app.include_router(pages_router)
app.mount("/static", StaticFiles(directory=str(Path(__file__).parent / "templates")), name="static")
MEDIA_DIR = Path(__file__).parent.parent / "media"
MEDIA_DIR.mkdir(exist_ok=True)
app.mount("/media", StaticFiles(directory=MEDIA_DIR), name="media")


@app.get("/health", tags=["运维"])
async def health() -> dict:
    """健康检查。"""
    return {"code": 0, "message": "ok", "data": {"status": "healthy"}}
