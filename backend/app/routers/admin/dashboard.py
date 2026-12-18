"""管理端：首页今日概览。"""

import datetime as dt

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import ok
from app.models import Boat, BoatType, Booking, Member
from app.routers.admin.deps import current_staff_api
from app.schemas.admin import ApiOk, DashboardResponse
from app.services import booking as booking_service
from app.services import messages as message_service
from app.services import scheduling as scheduling_service

router = APIRouter(tags=["管理端-首页"])


def _slot_text(slot) -> dict:
    return {
        "id": slot.id,
        "date": slot.date.isoformat(),
        "start_text": slot.start_time.strftime("%H:%M"),
        "end_text": slot.end_time.strftime("%H:%M"),
    }


@router.get("/dashboard", response_model=ApiOk[DashboardResponse])
def dashboard(
    db: Session = Depends(get_db), staff: Member = Depends(current_staff_api)
):
    today = dt.date.today()
    slots = scheduling_service.list_slots(db, today)
    boat_count = db.scalar(select(func.count(Boat.id))) or 0
    groups = []
    for s in slots:
        bookings = db.scalars(
            select(Booking).where(Booking.time_slot_id == s.id)
        ).all()
        if not bookings:
            continue
        rows = []
        for b in bookings:
            bt = db.get(BoatType, b.boat_type_id)
            boat = db.get(Boat, b.boat_id or b.cancelled_boat_id)
            rows.append(
                {
                    "id": b.id,
                    "member_name": b.actual_name,
                    "course_type": "私教课" if b.coach_id else "自由训练",
                    "boat_type": bt.name if bt else "",
                    "boat_code": boat.code if boat else "",
                    "seat_no": b.seat_no,
                    "status": b.status,
                    "status_text": booking_service.status_text(b.status),
                    "create_time": (
                        b.created_at.strftime("%Y-%m-%d %H:%M:%S") if b.created_at else ""
                    ),
                }
            )
        # 已取消的预约默认不显示，所以人次只数没取消的，数字才和可见行对得上
        active = [r for r in rows if r["status"] != booking_service.STATUS_CANCELLED]
        rows.sort(key=lambda r: (r["boat_code"], r["seat_no"] or 0, r["id"]))
        groups.append(
            {
                "slot": _slot_text(s),
                "rows": rows,
                "active_count": len(active),
                "cancelled_count": len(rows) - len(active),
            }
        )
    return ok(
        {
            "stats": {
                "booking_count": sum(g["active_count"] for g in groups),
                "slot_count": len(slots),
                "boat_count": boat_count,
                "member_count": db.scalar(select(func.count(Member.id))) or 0,
                "unread": message_service.unread_count(db, staff.id),
            },
            "groups": groups,
            "slots": [_slot_text(s) for s in slots],
        }
    )
