"""管理端 JSON 接口，统一挂在 `/api/admin`（身份走 Cookie，响应 no-store）。"""

from fastapi import APIRouter

from app.routers.admin.announcements import router as announcements_router
from app.routers.admin.attendance import router as attendance_router
from app.routers.admin.auth import router as auth_router
from app.routers.admin.boats import router as boats_router
from app.routers.admin.coaches import router as coaches_router
from app.routers.admin.dashboard import router as dashboard_router
from app.routers.admin.hours import router as hours_router
from app.routers.admin.members import router as members_router
from app.routers.admin.scheduling_extra import router as policy_router

router = APIRouter(prefix="/admin")
router.include_router(auth_router)
router.include_router(announcements_router)
router.include_router(attendance_router)
router.include_router(boats_router)
router.include_router(dashboard_router)
router.include_router(members_router)
router.include_router(hours_router)
router.include_router(coaches_router)
router.include_router(policy_router)
