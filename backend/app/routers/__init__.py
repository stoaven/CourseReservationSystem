"""API 路由汇总。"""

from fastapi import APIRouter

from app.routers.admin import router as admin_router
from app.routers.admin_members import router as admin_members_router
from app.routers.admin_scheduling import router as admin_scheduling_router
from app.routers.auth import router as auth_router
from app.routers.booking import router as booking_router
from app.routers.coach import router as coach_router
from app.routers.members import router as members_router
from app.routers.messages import router as messages_router
from app.routers.probe import router as probe_router
from app.routers.schedule import router as schedule_router

api_router = APIRouter()
api_router.include_router(probe_router)
api_router.include_router(auth_router)
api_router.include_router(members_router)
api_router.include_router(schedule_router)
api_router.include_router(messages_router)
api_router.include_router(booking_router)
api_router.include_router(coach_router)
api_router.include_router(admin_members_router)
api_router.include_router(admin_scheduling_router)
api_router.include_router(admin_router)
