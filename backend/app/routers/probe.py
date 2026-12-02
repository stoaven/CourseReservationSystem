"""探针路由：用于验证统一错误响应格式，随实现推进可移除。"""

from fastapi import APIRouter

from app.errors import AppError, NotFound

router = APIRouter(tags=["探针"])


@router.get("/probe/boom")
def probe_boom():
    raise AppError("出错了", code=40000, http_status=400)


@router.get("/probe/missing")
def probe_missing():
    raise NotFound("找不到东西")
