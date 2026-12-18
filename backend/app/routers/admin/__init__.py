"""管理端 JSON 接口，统一挂在 `/api/admin`。"""

from fastapi import APIRouter

from app.routers.admin.auth import router as auth_router

router = APIRouter(prefix="/admin")
router.include_router(auth_router)
