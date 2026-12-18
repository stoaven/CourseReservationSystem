"""管理端：教练档期矩阵与在场。"""

import datetime as dt

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.db import get_db
from app.errors import AppError, ok
from app.models import ROLE_COACH, Booking, Member
from app.routers.admin.deps import current_staff_api, parse_date
from app.schemas.admin import (
    ApiOk,
    BulkPresence,
    CoachesResponse,
    CoachPresence,
    CoachSlotStateUpdate,
    CoachStateResponse,
    UpdatedResponse,
)
from app.services import scheduling as scheduling_service

router = APIRouter(tags=["管理端-教练档期"])

COACH_STATES = (
    scheduling_service.STATE_AVAILABLE,
    scheduling_service.STATE_PRESENT_ONLY,
    scheduling_service.STATE_ABSENT,
)


def _slot_view(s) -> dict:
    return {
        "id": s.id,
        "start_text": s.start_time.strftime("%H:%M"),
        "end_text": s.end_time.strftime("%H:%M"),
    }


@router.get("/coaches", response_model=ApiOk[CoachesResponse])
def read_coaches(
    start: str | None = Query(None, description="YYYY-MM-DD，默认今天"),
    end: str | None = Query(None, description="YYYY-MM-DD，默认同开始日"),
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """范围内全部教练（按 ID）× 时间片（按天分组）的档期状态；没设置的格子是「可约」。"""
    today = dt.date.today()
    day_start = parse_date(start) if start else today
    day_end = parse_date(end) if end else day_start
    if day_end < day_start:
        day_start, day_end = day_end, day_start

    slots = scheduling_service.list_slots_between(db, day_start, day_end)
    coaches = db.scalars(
        select(Member)
        .where(Member.role_bits.bitwise_and(ROLE_COACH) != 0)
        .order_by(Member.id)
    ).all()
    days = []
    for s in slots:
        if days and days[-1]["date"] == s.date.isoformat():
            days[-1]["slots"].append(_slot_view(s))
        else:
            days.append({"date": s.date.isoformat(), "slots": [_slot_view(s)]})
    states = {
        str(c.id): {
            str(s.id): scheduling_service.coach_state(db, c.id, s.id) for s in slots
        }
        for c in coaches
    }
    # 已预约的私教数（教练 × 时间片）：前端据此决定设「不在场」前是否弹确认框
    private_counts: dict[str, dict[str, int]] = {}
    for coach_id, slot_id, count in db.execute(
        select(Booking.coach_id, Booking.time_slot_id, func.count(Booking.id))
        .where(
            Booking.coach_id.in_([c.id for c in coaches] or [0]),
            Booking.time_slot_id.in_([s.id for s in slots] or [0]),
            Booking.status == "booked",
        )
        .group_by(Booking.coach_id, Booking.time_slot_id)
    ).all():
        private_counts.setdefault(str(coach_id), {})[str(slot_id)] = count
    return ok(
        {
            "start": day_start.isoformat(),
            "end": day_end.isoformat(),
            "coaches": [{"id": c.id, "name": c.name} for c in coaches],
            "days": days,
            "states": states,
            "private_counts": private_counts,
        }
    )


@router.put("/coaches/{coach_id}/slots", response_model=ApiOk[CoachStateResponse])
def set_coach_slot_state(
    coach_id: int,
    payload: CoachSlotStateUpdate,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """管理员代改某教练在某时间片的状态（不在场会级联取消私教课并通知会员改约）。"""
    if payload.state not in COACH_STATES:
        raise AppError("未知的状态")
    result = scheduling_service.admin_set_coach_state(
        db, coach_id, payload.time_slot_id, payload.state
    )
    db.commit()
    return ok({"state": payload.state, **result})


@router.post("/coaches/{coach_id}/presence", response_model=ApiOk[UpdatedResponse])
def set_presence(
    coach_id: int,
    payload: CoachPresence,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """某教练某天全部时间片设为可约 / 不在场（不在场同样级联取消）。"""
    count = scheduling_service.bulk_set_presence(
        db, parse_date(payload.date), [coach_id], payload.present
    )
    db.commit()
    return ok({"updated": count})


@router.post("/coaches/bulk-presence", response_model=ApiOk[UpdatedResponse])
def set_bulk_presence(
    payload: BulkPresence,
    db: Session = Depends(get_db),
    staff: Member = Depends(current_staff_api),
):
    """按日期批量设置多名教练的到场状态。"""
    count = scheduling_service.bulk_set_presence(
        db, parse_date(payload.date), payload.coach_ids, payload.present
    )
    db.commit()
    return ok({"updated": count})
